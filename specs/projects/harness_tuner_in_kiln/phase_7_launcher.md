# Bundled launcher trial

The owner selected the existing Kiln executable with a `harness-tuner` subcommand. The desktop entry calls the tuner after multiprocessing startup and before loading the GUI. The public `harness-tuner` wheel has no dependencies or tuner code. Its version follows the desktop release. The development workspace continues to run the tuner directly.

## Local evidence

The macOS trial built the Apple silicon desktop application. The Linux trial built the ARM64 one-file executable in a clean Debian Bookworm container. Each build passed all of the following checks.

- A fresh Python environment installed the launcher wheel. With a compatible desktop build in a standard search location, `harness-tuner --help` printed the release version on stderr and usage on stdout. An invalid argument passed through and returned exit code 2.
- With no compatible installation, the launcher selected a locally built release asset, verified its size and SHA-256, and staged it in the versioned private cache. This exercised a real DMG mount and application copy on macOS and the real ELF from a ZIP on Linux. Only GitHub's release metadata was substituted for this step. The cached command then printed tuner help.
- The frozen tuner reached a real local Kiln server on its review role. A scripted client read the canonical procedure, called the allowed ping endpoint and recorded a disallowed operation. Both the default and explicit tuner state paths passed. The fixture stopped before a paid model or eval call.
- On Linux, running the cached server command printed by the launcher started the desktop backend in a disposable virtual display and its local `/ping` returned `"pong"`. The launcher never starts a second server automatically.

The normal desktop build tests bundled startup on macOS Apple silicon and both Linux architectures. The release-download check verifies the actual GitHub release assets. The maintainer marks a release that promises the bundled command as described in the [launcher release instructions](../../../app/harness-tuner-launcher/README.md#release).

## Differences and release acceptance

The native Claude adapter connects directly to the selected role and uses scoped permissions. It disables local hooks. There is no per-call tuner hook executable to package. The desktop app ships a single executable on Linux. Its trailing version marker lets the launcher recognize support without starting a GUI. On macOS, the marker is bundled in the application's resources. The launcher suppresses the Linux bootloader splash when running the command.

The separate tuner wheel already has an installed native-role smoke test. It does not supply the requested tuner bundled inside Kiln. A second executable was not needed once the single-executable trial passed. The local trials used unsigned-release fixtures (macOS ad-hoc signing from PyInstaller), scripted client responses and private temporary installations. A production signature/notarization, a published PyPI install, a physical WSL 2 run, and a real release smoke remain release-owner checks. Archiving or privatizing the donor repository is a separate owner action.
