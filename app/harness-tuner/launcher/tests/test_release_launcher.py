import hashlib
import io
import json
import runpy
import struct
import subprocess
import sys
import tomllib
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import harness_tuner_launcher as launcher
import pytest


def test_versions_match_desktop():
    app = Path(__file__).resolve().parents[3]
    manifests = {
        package: tomllib.loads((app / package / "pyproject.toml").read_text())
        for package in ("desktop", "harness-tuner", "harness-tuner/launcher")
    }
    tuner = manifests["harness-tuner"]
    assert "version" in tuner["project"]["dynamic"]
    source = app / "harness-tuner" / tuner["tool"]["hatch"]["version"]["path"]
    assert (
        runpy.run_path(str(source))["__version__"]
        == (manifests["desktop"]["project"]["version"])
        == manifests["harness-tuner/launcher"]["project"]["version"]
    )


SYNC_README = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "sync_readme.py")
)


@pytest.mark.windows_ci
def test_pypi_readme_is_the_tuner_readme():
    source = SYNC_README["SOURCE"].read_text(encoding="utf-8")
    assert SYNC_README["TARGET"].read_text(encoding="utf-8") == SYNC_README["render"](
        source
    ), (
        "launcher/README.md differs from app/harness-tuner/README.md. Run: "
        "uv run python app/harness-tuner/launcher/sync_readme.py"
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("[Install](docs/install.md)", "[Install](BASE/docs/install.md)"),
        ("[Run](docs/how-it-works.md#run)", "[Run](BASE/docs/how-it-works.md#run)"),
        (
            "[Skill](../mcp/skill/)",
            "[Skill](https://github.com/Kiln-AI/Kiln/blob/main/app/mcp/skill/)",
        ),
        ('<img src="docs/graph.png">', '<img src="BASE/docs/graph.png">'),
        ("[Kiln](https://kiln.app)", "[Kiln](https://kiln.app)"),
        ('<a href="#install">', '<a href="#install">'),
        ("[Mail](mailto:someone@example.com)", "[Mail](mailto:someone@example.com)"),
    ],
)
def test_render_makes_relative_links_absolute(text, expected):
    base = SYNC_README["BASE"].rstrip("/")
    assert SYNC_README["render"](text) == expected.replace("BASE", base)


@pytest.mark.parametrize(
    ("system", "machine", "asset"),
    [
        ("Linux", "aarch64", "Kiln.Linux.ARM.zip"),
        ("Linux", "x86_64", "Kiln.Linux.x64.zip"),
        ("Darwin", "arm64", "Kiln.MacOS.AppleSilicon.M-Processor.dmg"),
    ],
)
def test_support(system, machine, asset):
    assert launcher.Target.detect(system, machine).asset == asset


@pytest.mark.parametrize("translated", [True, False])
def test_x86_macos_detects_rosetta(monkeypatch, translated):
    result = subprocess.CompletedProcess([], 0, stdout=b"1\n" if translated else b"")
    sysctl = Mock(return_value=result)
    monkeypatch.setattr(subprocess, "run", sysctl)
    if translated:
        assert launcher.Target.detect("Darwin", "x86_64") == launcher.Target.detect(
            "Darwin", "arm64"
        )
    else:
        with pytest.raises(launcher.LauncherError, match="Darwin x86_64"):
            launcher.Target.detect("Darwin", "x86_64")
    sysctl.assert_called_once_with(
        ["/usr/sbin/sysctl", "-in", "sysctl.proc_translated"],
        capture_output=True,
        timeout=5,
    )


def test_native_windows_requires_wsl():
    with pytest.raises(launcher.LauncherError, match="WSL 2"):
        launcher.Target.detect("Windows", "AMD64")


def installed_linux(path, version):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"ELF fixture" + launcher.LINUX_TRAILER + version.encode() + b"\n")
    path.chmod(0o755)


def test_newer_installed_build_reused_offline(tmp_path, monkeypatch):
    target = launcher.Target.detect("Linux", "x86_64")
    path = tmp_path / ".local/bin/kiln"
    installed_linux(path, "1.11.0")
    monkeypatch.setattr(launcher.shutil, "which", lambda _: None)
    assert launcher.locate(target, "1.2.1", tmp_path) == (path, "1.11.0")


def test_mac_requires_marker_from_inside_bundle(tmp_path):
    target = launcher.Target.detect("Darwin", "arm64")
    path = target.executable(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(struct.pack("<II", 0xFEEDFACF, 0x0100000C))
    path.chmod(0o755)
    assert target.installed_version(path) is None
    marker = tmp_path / "Kiln.app" / launcher.MAC_VERSION
    marker.parent.mkdir(parents=True)
    marker.write_text("1.2.1\n")
    assert target.installed_version(path) == "1.2.1"


@pytest.mark.parametrize("universal", [False, True])
def test_mac_skips_matching_intel_app_for_native_cache(
    tmp_path, monkeypatch, universal
):
    target = launcher.Target.detect("Darwin", "arm64")
    intel = target.executable(tmp_path / "Applications")
    cached = target.executable(
        tmp_path / ".kiln_ai/harness-tuner-releases/1.2.1" / target.asset
    )
    for executable in (intel, cached):
        executable.parent.mkdir(parents=True)
        marker = executable.parents[2] / launcher.MAC_VERSION
        marker.parent.mkdir()
        marker.write_text("1.2.1")
    intel.write_bytes(struct.pack("<II", 0xFEEDFACF, 0x01000007))
    intel.chmod(0o755)
    cached.write_bytes(
        struct.pack(">II", 0xCAFEBABE, 2)
        + struct.pack(">I16xI16x", 0x01000007, 0x0100000C)
        if universal
        else struct.pack("<II", 0xFEEDFACF, 0x0100000C)
    )
    cached.chmod(0o755)
    monkeypatch.setattr(launcher.Target, "installed", lambda self, home: [intel])
    assert launcher.locate(target, "1.2.1", tmp_path) == (cached, "1.2.1")


@pytest.fixture
def linux_release(tmp_path, monkeypatch):
    target = launcher.Target.detect("Linux", "x86_64")
    version = "1.2.1"
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as z:
        z.writestr(
            "Kiln", b"ELF fixture" + launcher.LINUX_TRAILER + version.encode() + b"\n"
        )
        z.writestr("extra-documentation", b"unused")
    raw = body.getvalue()
    asset = {
        "name": target.asset,
        "browser_download_url": f"{launcher.RELEASES}/v{version}/{target.asset}",
        "size": len(raw),
        "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
    }
    metadata = {
        "tag_name": "v1.2.1",
        "body": f"Notes.\n{launcher.BUNDLED_TUNER_MARKER}\n",
        "assets": [asset],
    }

    def get(url, timeout):
        if isinstance(url, launcher.urllib.request.Request):
            assert url.full_url == f"{launcher.RELEASE_API}/v{version}" and timeout > 0
            return io.BytesIO(json.dumps(metadata).encode())
        assert url == asset["browser_download_url"] and timeout > 0
        return io.BytesIO(raw)

    monkeypatch.setattr(launcher.urllib.request, "urlopen", get)
    monkeypatch.setattr(launcher.shutil, "which", lambda _: None)
    return target, version, asset, metadata


@pytest.mark.parametrize("body", [None, "", "Notes without the marker."])
def test_a_release_without_the_tuner_is_refused_before_download(
    tmp_path, linux_release, monkeypatch, body
):
    target, version, _, metadata = linux_release
    metadata["body"] = body
    download = Mock(wraps=launcher.download)
    monkeypatch.setattr(launcher, "download", download)
    with pytest.raises(launcher.LauncherError, match="does not include Harness Tuner"):
        launcher.locate(target, version, tmp_path)
    download.assert_not_called()


@pytest.mark.parametrize("cache_state", ["missing", "invalid", "wrong_version"])
def test_concurrent_install_preserves_old_kiln(
    tmp_path, linux_release, monkeypatch, cache_state
):
    target, version, _, _ = linux_release
    old = tmp_path / ".local/bin/kiln"
    installed_linux(old, "1.0.0")
    cache = tmp_path / ".kiln_ai/harness-tuner-releases" / version / target.asset
    if cache_state != "missing":
        installed_linux(target.executable(cache), "9.9.9")
        if cache_state == "invalid":
            target.executable(cache).write_bytes(b"bad marker")
        (cache / "obsolete").touch()
    download = Mock(wraps=launcher.download)
    monkeypatch.setattr(launcher, "download", download)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(
            pool.map(lambda _: launcher.locate(target, version, tmp_path), range(3))
        )
    download.assert_called_once()
    assert len(set(results)) == 1
    installed, actual = results[0]
    assert actual == version and installed != old
    assert target.installed_version(old) == "1.0.0"
    assert list(installed.parent.iterdir()) == [installed]
    monkeypatch.setattr(
        launcher, "release_asset", lambda *_: pytest.fail("downloaded cached release")
    )
    assert launcher.locate(target, version, tmp_path) == results[0]


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("size", 3, "published size"),
        ("digest", "sha256:" + "1" * 64, "does not match"),
        ("digest", None, "invalid release metadata"),
    ],
)
def test_download_failure_leaves_no_partial_install(
    tmp_path, linux_release, field, value, message
):
    target, version, asset, _ = linux_release
    asset[field] = value
    with pytest.raises(launcher.LauncherError, match=message):
        launcher.locate(target, version, tmp_path)
    assert not list(tmp_path.rglob("Kiln"))


def test_unpublished_asset(tmp_path, linux_release):
    target, version, _, metadata = linux_release
    metadata["assets"] = []
    with pytest.raises(launcher.LauncherError, match="not yet available"):
        launcher.locate(target, version, tmp_path)


def test_exec_preserves_args_and_streams(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(launcher.platform, "system", lambda: "Linux")
    monkeypatch.setattr(launcher.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(launcher, "locate", lambda *args: (tmp_path / "Kiln", "1.2.1"))
    monkeypatch.setattr(launcher, "version", lambda _: "1.2.1")
    monkeypatch.setattr(sys, "argv", ["harness-tuner", "--guidance", "two words"])
    monkeypatch.setenv("PYINSTALLER_SUPPRESS_SPLASH_SCREEN", "0")

    def execv(file, argv):
        assert file == tmp_path / "Kiln"
        assert argv == [str(file), "harness-tuner", "--guidance", "two words"]
        raise SystemExit(9)

    monkeypatch.setattr(launcher.os, "execv", execv)
    with pytest.raises(SystemExit) as exited:
        launcher.main()
    assert exited.value.code == 9
    assert capsys.readouterr().err.strip() == "Starting harness tuner from Kiln 1.2.1"


@pytest.mark.parametrize(
    ("system", "machine", "app_command"),
    [("Darwin", "arm64", "open "), ("Linux", "aarch64", None)],
)
def test_cached_install_explains_how_to_start_matching_server(
    tmp_path, monkeypatch, capsys, system, machine, app_command
):
    home = tmp_path / "home with spaces"
    target = launcher.Target.detect(system, machine)
    release = home / ".kiln_ai/harness-tuner-releases/1.2.1" / target.asset
    binary = target.executable(release)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(launcher.platform, "system", lambda: system)
    monkeypatch.setattr(launcher.platform, "machine", lambda: machine)
    monkeypatch.setattr(launcher, "locate", lambda *_: (binary, "1.2.1"))
    monkeypatch.setattr(launcher, "version", lambda _: "1.2.1")
    monkeypatch.setenv("PYINSTALLER_SUPPRESS_SPLASH_SCREEN", "0")

    def execv(_, __):
        raise SystemExit(0)

    monkeypatch.setattr(launcher.os, "execv", execv)
    with pytest.raises(SystemExit):
        launcher.main()
    err = capsys.readouterr().err
    expected = f"{app_command}'{binary.parents[2]}'" if app_command else f"'{binary}'"
    assert f"To start this Kiln server in another terminal: {expected}\n" in err
