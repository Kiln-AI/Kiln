# Bundled launcher trial

The owner selected the existing Kiln executable with a `harness-tuner` subcommand. The desktop entry calls the tuner after multiprocessing startup and before loading the GUI. The public `harness-tuner` wheel has no dependencies or tuner code. Its version follows the desktop release. The development workspace continues to run the tuner directly.

## Local evidence

The local trials built the Apple silicon desktop application and the ARM64 and x86-64 Linux one-file executables. The Linux builds ran in Debian Bookworm containers on an Apple silicon host. Docker Desktop used amd64 emulation for the x86-64 build. All three builds passed the following checks.

- A fresh Python environment installed the launcher wheel. With a compatible desktop build in a standard search location, `harness-tuner --help` printed the release version on stderr and usage on stdout. An invalid argument passed through and returned exit code 2.
- With no compatible installation, the launcher selected a locally built release asset, verified its size and SHA-256, and staged it in the versioned private cache. This exercised a real DMG mount and application copy on macOS and the real ELF from a ZIP on Linux. Only GitHub's release metadata was substituted for this step. The cached command then printed tuner help.
- The frozen tuner reached a real local Kiln server on its review role. A scripted client read the canonical procedure, called the allowed ping endpoint and recorded a disallowed operation. Both the default and explicit tuner state paths passed. The fixture stopped before a paid model or eval call.

On Linux ARM64, the cached server command printed by the launcher started the desktop backend in a disposable virtual display. Its local `/ping` returned `"pong"`. The launcher leaves starting that server to the operator.

The x86-64 trial produced a 393,602,829-byte ZIP and tested its ELF in a separate clean home. The frozen executable passed both role preflight cases in 57.17 seconds. Its runtime source and build script matched commit `fde82b5e8` apart from a later CLI hint for requesting new Python tools against a remote server. These trials used a local server. The macOS and Linux ARM64 builds predated the switch to owner-opted-in Python task tools. They establish the launcher and MCP behavior of those builds. The [live Python tool trial](phase_1_trial.md) verifies the subsequent tool behavior separately.

The normal desktop build tests bundled startup on macOS Apple silicon and both Linux architectures. The release-download check verifies the actual GitHub release assets. The maintainer marks a release that promises the bundled command as described in the [launcher release instructions](../../../app/harness-tuner-launcher/README.md#release).

## Differences and release acceptance

The native Claude adapter connects directly to the selected role and uses scoped permissions. It disables local hooks. There is no per-call tuner hook executable to package. The desktop app ships a single executable on Linux. Its trailing version marker lets the launcher recognize support without starting a GUI. On macOS, the marker is bundled in the application's resources. The launcher suppresses the Linux bootloader splash when running the command.

The separate tuner wheel already has an installed native-role smoke test. It does not supply the requested tuner bundled inside Kiln. A second executable was not needed once the single-executable trial passed. The local trials used unsigned-release fixtures (macOS ad-hoc signing from PyInstaller), scripted client responses and private temporary installations. A production signature/notarization, a published PyPI install, a physical WSL 2 run, and a real release smoke remain release-owner checks. Archiving or privatizing the donor repository is a separate owner action.
