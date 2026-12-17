"""Find a Kiln release and hand its terminal and arguments to the bundled tuner."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Literal

RELEASES = "https://github.com/Kiln-AI/Kiln/releases/download"
RELEASE_API = "https://api.github.com/repos/Kiln-AI/Kiln/releases/tags"
LINUX_TRAILER = b"\nKiln-Harness-Tuner-Version: "
MAC_BINARY = "Contents/MacOS/Kiln"
MAC_VERSION = "Contents/Resources/harness-tuner.version"
# A release that bundles the tuner says so in its notes (see README.md).
BUNDLED_TUNER_MARKER = "<!-- kiln-bundled-harness-tuner -->"


class LauncherError(Exception):
    """A release could not be selected or installed."""


def _under_rosetta() -> bool:
    result = subprocess.run(
        ["/usr/sbin/sysctl", "-in", "sysctl.proc_translated"],
        capture_output=True,
        timeout=5,
    )
    return result.returncode == 0 and result.stdout.strip() == b"1"


def _has_arm64_slice(executable: Path) -> bool:
    """Read the Mach-O architecture table without requiring Apple's developer tools."""
    with executable.open("rb") as binary:
        magic = binary.read(4)
        arm64 = 0x0100000C
        if magic == b"\xcf\xfa\xed\xfe":
            return int.from_bytes(binary.read(4), "little") == arm64
        # Universal binaries have one fat_arch (20 bytes) or fat_arch_64 (32)
        # per slice. The magic determines the byte order of the entire table.
        formats: dict[bytes, tuple[Literal["big", "little"], int]] = {
            b"\xca\xfe\xba\xbe": ("big", 20),
            b"\xbe\xba\xfe\xca": ("little", 20),
            b"\xca\xfe\xba\xbf": ("big", 32),
            b"\xbf\xba\xfe\xca": ("little", 32),
        }
        if magic not in formats:
            return False
        byteorder, entry_size = formats[magic]
        count = int.from_bytes(binary.read(4), byteorder)
        if count > 64:
            return False
        table = binary.read(count * entry_size)
        return len(table) == count * entry_size and any(
            int.from_bytes(table[start : start + 4], byteorder) == arm64
            for start in range(0, len(table), entry_size)
        )


def _message(text: str) -> None:
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


@dataclass(frozen=True)
class Target:
    asset: str
    mac: bool

    @classmethod
    def detect(cls, system: str, machine: str) -> Target:
        if system == "Darwin" and (
            machine == "arm64" or (machine == "x86_64" and _under_rosetta())
        ):
            return cls("Kiln.MacOS.AppleSilicon.M-Processor.dmg", True)
        if system == "Linux" and machine in {"aarch64", "arm64", "x86_64"}:
            arch = "x64" if machine == "x86_64" else "ARM"
            return cls(f"Kiln.Linux.{arch}.zip", False)
        if system == "Windows":
            raise LauncherError(
                "On Windows, install and run harness-tuner inside WSL 2."
            )
        raise LauncherError(f"No Kiln tuner release for {system} {machine}.")

    def executable(self, folder: Path) -> Path:
        return folder / "Kiln.app" / MAC_BINARY if self.mac else folder / "Kiln"

    def installed(self, home: Path) -> Iterable[Path]:
        if self.mac:
            for applications in (Path("/Applications"), home / "Applications"):
                yield self.executable(applications)
        else:
            on_path = shutil.which("kiln")
            if on_path:
                yield Path(on_path)
            yield home / ".local/bin/kiln"
            yield Path("/usr/local/bin/kiln")

    def installed_version(self, executable: Path) -> str | None:
        if not executable.is_file() or not os.access(executable, os.X_OK):
            return None
        try:
            if self.mac:
                marker = executable.parents[2] / MAC_VERSION
                with marker.open("rb") as handle:
                    raw = handle.read(80).strip()
                if not _has_arm64_slice(executable):
                    return None
            else:
                # The release build appends this marker after the PyInstaller archive.
                with executable.open("rb") as handle:
                    handle.seek(max(0, os.fstat(handle.fileno()).st_size - 128))
                    _, separator, raw = handle.read().rpartition(LINUX_TRAILER)
                if not separator:
                    return None
                raw = raw.rstrip(b"\n")
            return (
                raw.decode("ascii")
                if re.fullmatch(rb"[0-9]+\.[0-9]+\.[0-9]+", raw)
                else None
            )
        except (OSError, IndexError):
            return None


@dataclass(frozen=True)
class Asset:
    url: str
    size: int
    sha256: str


def release_asset(target: Target, requested: str) -> Asset:
    request = urllib.request.Request(
        f"{RELEASE_API}/v{requested}", headers={"Accept": "application/vnd.github+json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            release = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise LauncherError(
                f"Kiln v{requested} has not been released yet."
            ) from exc
        raise
    expected = f"{RELEASES}/v{requested}/{target.asset}"
    if release.get("tag_name") != f"v{requested}":
        raise LauncherError("GitHub returned a different Kiln release.")
    # Refuse before the download: an archive without the tuner is hundreds of MB,
    # and the cache would never hold a match, so every run would fetch it again.
    if BUNDLED_TUNER_MARKER not in (release.get("body") or ""):
        raise LauncherError(
            f"Kiln v{requested} does not include Harness Tuner."
            " Install a launcher version that matches a Kiln release with the tuner."
        )
    for asset in release.get("assets", []):
        if asset.get("name") != target.asset:
            continue
        digest = asset.get("digest") or ""
        size = asset.get("size")
        if (
            asset.get("browser_download_url") != expected
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest)
            or type(size) is not int
            or size <= 0
        ):
            raise LauncherError(
                f"Missing or invalid release metadata for {target.asset}."
            )
        return Asset(expected, size, digest.removeprefix("sha256:"))
    raise LauncherError(f"{target.asset} is not yet available for Kiln v{requested}.")


def download(asset: Asset, destination: Path) -> None:
    digest = hashlib.sha256()
    received = 0
    with (
        urllib.request.urlopen(asset.url, timeout=90) as response,
        destination.open("xb") as output,
    ):
        while chunk := response.read(1024 * 1024):
            received += len(chunk)
            if received > asset.size:
                raise LauncherError("The download exceeds its published size.")
            digest.update(chunk)
            output.write(chunk)
    if received != asset.size or digest.hexdigest() != asset.sha256:
        raise LauncherError(
            "Downloaded Kiln release does not match its size and SHA-256 digest."
        )


def unpack(target: Target, archive: Path, staging: Path) -> None:
    if target.mac:
        with tempfile.TemporaryDirectory(dir=archive.parent) as mount:
            subprocess.run(
                [
                    "/usr/bin/hdiutil",
                    "attach",
                    "-readonly",
                    "-nobrowse",
                    "-mountpoint",
                    mount,
                    str(archive),
                ],
                check=True,
                timeout=120,
                stdout=subprocess.DEVNULL,
            )
            try:
                apps = list(Path(mount).glob("*.app"))
                if len(apps) != 1 or apps[0].is_symlink():
                    raise LauncherError(
                        "Expected one application in the Kiln disk image."
                    )
                subprocess.run(
                    ["/usr/bin/ditto", str(apps[0]), str(staging / "Kiln.app")],
                    check=True,
                    timeout=300,
                )
            finally:
                subprocess.run(
                    ["/usr/bin/hdiutil", "detach", mount],
                    check=True,
                    timeout=120,
                    stdout=subprocess.DEVNULL,
                )
    else:
        with zipfile.ZipFile(archive) as bundle:
            if bundle.namelist().count("Kiln") != 1:
                raise LauncherError(
                    "Expected a single Kiln executable in the release zip."
                )
            executable = target.executable(staging)
            with bundle.open("Kiln") as source, executable.open("xb") as output:
                shutil.copyfileobj(source, output)
            executable.chmod(0o755)


@contextmanager
def _install_lock(path: Path) -> Iterator[None]:
    # Keep the lock file in place so all launchers lock the same inode.
    with path.open("a+b") as handle:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def locate(target: Target, requested: str, home: Path) -> tuple[Path, str]:
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", requested):
        raise LauncherError(f"Unsupported launcher release version {requested!r}.")
    root = home / ".kiln_ai/harness-tuner-releases"
    release = root / requested / target.asset
    wanted = tuple(map(int, requested.split(".")))
    for executable in target.installed(home):
        installed = target.installed_version(executable)
        if installed and tuple(map(int, installed.split("."))) >= wanted:
            return executable, installed
    executable = target.executable(release)
    if target.installed_version(executable) == requested:
        return executable, requested
    release.parent.mkdir(parents=True, exist_ok=True)
    with _install_lock(release.parent / f"{release.name}.lock"):
        if target.installed_version(executable) == requested:
            return executable, requested
        asset = release_asset(target, requested)
        _message(f"Downloading {target.asset} ({asset.size:,} bytes) to {release}")
        with tempfile.TemporaryDirectory(dir=release.parent) as temp:
            archive = Path(temp) / target.asset
            staging = Path(temp) / "install"
            staging.mkdir()
            download(asset, archive)
            unpack(target, archive, staging)
            if target.installed_version(target.executable(staging)) != requested:
                raise LauncherError(
                    f"The asset does not contain Kiln v{requested} with a bundled tuner."
                )
            if os.path.lexists(release):
                release.rename(Path(temp) / "invalid")
            staging.rename(release)
    return executable, requested


def main() -> int:
    try:
        target = Target.detect(platform.system(), platform.machine())
        home = Path.home()
        executable, installed = locate(target, version("harness-tuner"), home)
        _message(f"Starting harness tuner from Kiln {installed}")
        if executable.is_relative_to(home / ".kiln_ai/harness-tuner-releases"):
            app_command = (
                ["open", str(executable.parents[2])]
                if target.mac
                else [str(executable)]
            )
            _message(
                f"To start this Kiln server in another terminal: {shlex.join(app_command)}"
            )
        # The Linux one-file bootloader checks this before starting the splash.
        os.environ["PYINSTALLER_SUPPRESS_SPLASH_SCREEN"] = "1"
        os.execv(executable, [str(executable), "harness-tuner", *sys.argv[1:]])
    except (
        LauncherError,
        OSError,
        ValueError,
        zipfile.BadZipFile,
        subprocess.SubprocessError,
    ) as exc:
        _message(f"harness-tuner: {exc}")
        return 1
