"""Install the launcher wheel into a fresh environment and start the actual frozen tuner."""

import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path


def main(executable: Path, wheel: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="kiln-tuner-launcher-") as tmp:
        root = Path(tmp)
        home = root / "home"
        home.mkdir()
        venv = root / "venv"
        subprocess.run(
            [sys.executable, "-m", "venv", "--without-pip", venv], check=True
        )
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--offline",
                "--no-deps",
                "--python",
                venv / "bin/python",
                wheel,
            ],
            check=True,
        )
        if platform.system() == "Darwin":
            apps = home / "Applications"
            apps.mkdir()
            (apps / "Kiln.app").symlink_to(
                executable.resolve().parents[2], target_is_directory=True
            )
        else:
            binaries = home / ".local/bin"
            binaries.mkdir(parents=True)
            (binaries / "kiln").symlink_to(executable.resolve())
        env = {**os.environ, "HOME": str(home), "PATH": os.defpath}
        env.pop("PYTHONPATH", None)
        command = str(venv / "bin/harness-tuner")
        result = subprocess.run(
            [command, "--help"],
            cwd=home,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        release_version = wheel.name.split("-")[1]
        if (
            result.returncode
            or f"Starting harness tuner from Kiln {release_version}"
            not in result.stderr
            or "usage: harness-tuner" not in result.stdout
        ):
            raise SystemExit(
                f"Bundled launcher failed: {result.returncode}\n{result.stderr}\n{result.stdout}"
            )
        invalid = subprocess.run(
            [command, "--invalid-launcher-smoke-argument"],
            cwd=home,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        if (
            invalid.returncode != 2
            or "--invalid-launcher-smoke-argument" not in invalid.stderr
        ):
            raise SystemExit(
                f"Arguments or exit status lost: {invalid.returncode}\n{invalid.stderr}"
            )
        sys.stdout.write(
            f"Bundled Kiln {release_version} passed installed-launcher checks.\n"
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]).resolve())
