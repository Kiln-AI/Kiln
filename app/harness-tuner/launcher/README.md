# Kiln Harness Tuner

Tune a Kiln task's prompt, model, tools and settings using its existing evals.

```sh
uvx harness-tuner --demo-project
```

The launcher runs the tuner bundled with Kiln. It supports Apple silicon Macs and Linux x86_64 and ARM64, including Linux inside WSL 2. Start Kiln before starting a tuning run. The launcher prints the version it uses on stderr and forwards your arguments and terminal to Kiln.

If a supported Kiln is installed in a standard location, the launcher uses it. On Mac, the installed executable must include an Apple silicon slice. Otherwise it downloads the matching official release, verifies its published size and SHA-256, and installs a private copy under `~/.kiln_ai/harness-tuner-releases/`. An older Kiln installation stays in place. Subsequent launches use the local copy. If the local Kiln server is not running, run the exact start command printed by the launcher in another terminal. This starts the matching app from your cache.

[Installation and CLI guide](https://github.com/Kiln-AI/Kiln/blob/main/app/harness-tuner/docs/install.md) · [Command reference](https://github.com/Kiln-AI/Kiln/blob/main/app/harness-tuner/docs/cli.md)

## Release

Set the launcher’s `pyproject.toml` version and the tuner’s `src/kiln_harness_tuner/__init__.py` version to the desktop release version. Hatch reads the tuner’s wheel version from that module. Match the tuner’s exact `kiln-server` and `kiln-mcp-server` dependency pins to the versions in their respective package manifests, then run `uv lock`. The installed-wheel smoke checks that these packages install together.

Build the desktop artifacts and run the bundled-launcher smoke in the desktop build workflow. Include the `<!-- kiln-bundled-harness-tuner -->` capability marker in the GitHub release notes. For a release that advertises the tuner, the release-download check verifies each supported asset’s URL, downloaded byte count, SHA-256 digest and bundled version. After the signed Kiln release assets are available on GitHub with SHA-256 digests, build the launcher from the repository root with `uv build --package harness-tuner --out-dir dist/launcher`. A PyPI maintainer publishes that wheel and source archive with `uv publish dist/launcher/*`. Verify `uvx harness-tuner --help` and a demo from a clean Apple silicon Mac, Linux x86_64, Linux ARM64 and WSL 2 before retiring the old distribution repository.
