<p align="center">
    <a href="https://kiln.app">
        <picture>
            <source media="(prefers-color-scheme: dark)" srcset="https://github.com/user-attachments/assets/faae475e-7ace-443b-91f3-0e3701f0c90d">
            <source media="(prefers-color-scheme: light)" srcset="https://github.com/user-attachments/assets/4ca9b69f-1c90-43a4-8d2e-13de4eb2ee9c">
            <img width="205" alt="Kiln AI Logo" src="https://github.com/user-attachments/assets/4ca9b69f-1c90-43a4-8d2e-13de4eb2ee9c">
        </picture>
    </a>
</p>

<h3 align="center">
  A free app and open-source library to build better AI products.
</h3>

<p align="center">
  <a href="https://kiln.app#demo">
    <img width="420" alt="Kiln AI Animated Preview" src="https://github.com/user-attachments/assets/56ac04ea-010b-40bf-851c-ec5e05965336">
  </a>
</p>

<p align="center">
  <a href="https://kiln.app/download"><img width="180" src="https://github.com/user-attachments/assets/a5d51b8b-b30a-4a16-a902-ab6ef1d58dc0" alt="Download Kiln"></a>
  <a href="https://docs.kiln.app"><img width="180" src="https://github.com/user-attachments/assets/aff1b35f-72c0-4286-9b28-40a415558359" alt="Read the Docs"></a>
</p>


<p align="center">
  <a href="#highlights"><strong>Highlights</strong></a> •
  <a href="https://docs.kiln.app/docs/evaluations"><strong>Evals</strong></a> •
  <a href="https://docs.kiln.app/docs/documents-and-search-rag"><strong>RAG</strong></a> •
  <a href="https://docs.kiln.app/docs/agents"><strong>Agents</strong></a> •
  <a href="https://docs.kiln.app/docs/fine-tuning-guide"><strong>Fine-Tuning</strong></a> •
  <a href="https://docs.kiln.app/docs/synthetic-data-generation"><strong>Synthetic Data</strong></a> •
  <a href="https://docs.kiln.app"><strong>All Docs</strong></a>
</p>

<p align="center">
  <a href="https://github.com/Kiln-AI/kiln/actions/workflows/build_and_test.yml"><img src="https://github.com/Kiln-AI/kiln/actions/workflows/build_and_test.yml/badge.svg" alt="Build and Test"></a>
  <a href="https://pypi.org/project/kiln-ai/"><img src="https://img.shields.io/pypi/v/kiln-ai.svg?logo=pypi&label=PyPI&logoColor=gold" alt="PyPI"></a>
  <a href="https://kiln.app/discord"><img src="https://img.shields.io/badge/Discord-Kiln_AI-blue?logo=Discord&logoColor=white" alt="Discord"></a>
  <a href="https://www.tensorblock.co/mcp/servers/github-kiln-ai-kiln-352628bb"><img src="https://mcp-index.tensorblock.co/v1/servers/github-kiln-ai-kiln-352628bb/badge.svg" alt="Indexed on TensorBlock MCP Index" /></a>
</p>

## What is Kiln?

Kiln is a workbench for the full AI development loop: evals, optimization, prompts, RAG, fine-tuning, synthetic data, agents, and tools - all working together. The desktop app lets your whole team contribute (PMs, subject-experts, and QA can rate outputs and add data without writing code). The MIT-licensed Python library ships the same tasks to production. Runs locally - bring your own API keys, or go fully offline with Ollama.

## Highlights

### Iterate, optimize, and collaborate

- 🖥️ [**Intuitive app**](https://kiln.app/download) - Easy-to-use apps for Mac, Windows, and Linux. One-click install.
- 📊 [**Eval Builder**](https://docs.kiln.app/docs/evaluations) - Auto-generate evals (judge + synthetic eval dataset), and align to your preference in ~10 minutes.
- 💬 [**AI Assistant**](https://docs.kiln.app) - Your AI data-science partner. Kiln Assistant proposes improvements, optimizes prompts, runs experiments, creates evals, and more.
- 🔌 [**Use Kiln from your own agent**](#use-kiln-from-your-own-agent) - Connect Claude Code, Codex or OpenCode to Kiln over MCP.
- 🤝 [**Git-native collaboration**](https://docs.kiln.app/docs/collaboration) - The app syncs to Git automatically — even for teammates who don't know what Git is.

### Build & ship agents

- 🔍 [**RAG**](https://docs.kiln.app/docs/documents-and-search-rag) - Drag-and-drop docs (PDF, image, video, audio) to create a RAG. Auto-generated RAG evals from your own documents.
- 🤖 [**Subagents**](https://docs.kiln.app/docs/agents) - Compose multi-agent hierarchies. Each runs in its own focused context window.
- 🪄 [**Synthetic Data Generation**](https://docs.kiln.app/docs/synthetic-data-generation) - Generate data for evals or fine-tuning in minutes.
- 🎛️ [**Fine-Tuning**](https://docs.kiln.app/docs/fine-tuning-guide) - Zero-code fine-tuning across 60+ models (Qwen, Llama, GPT, Gemini, …) on Fireworks, Together, and Vertex. Serverless deployment included.
- 🐍 [**Open Python library**](https://docs.kiln.app/developers/python-library-quickstart) - Agents built in the app can be deployed to production. MIT open-source.
- 🧰 [**…and more**](https://docs.kiln.app) - Tools & MCP, Skills, structured outputs, reasoning models, model library (190+ tested).

## App Quickstart

Get started in minutes - one-click install.

Download Kiln Desktop for macOS, Windows, or Linux, then follow the [5-minute quickstart](https://docs.kiln.app/getting-started/quickstart) to run your first task.

[![MacOS](https://img.shields.io/badge/MacOS-black?logo=apple)](https://kiln.app/download) [![Windows](https://img.shields.io/badge/Windows-0067b8.svg?logo=data:image/svg%2bxml;base64,PD94bWwgdmVyc2lvbj0iMS4wIiBlbmNvZGluZz0idXRmLTgiPz4KPHN2ZyBmaWxsPSIjZmZmIiB2aWV3Qm94PSIwIDAgMzIgMzIiIHZlcnNpb249IjEuMSIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIj4KPHBhdGggZD0iTTE2Ljc0MiAxNi43NDJ2MTQuMjUzaDE0LjI1M3YtMTQuMjUzek0xLjAwNCAxNi43NDJ2MTQuMjUzaDE0LjI1NnYtMTQuMjUzek0xNi43NDIgMS4wMDR2MTQuMjU2aDE0LjI1M3YtMTQuMjU2ek0xLjAwNCAxLjAwNHYxNC4yNTZoMTQuMjU2di0xNC4yNTZ6Ij48L3BhdGg+Cjwvc3ZnPg==)](https://kiln.app/download) [![Linux](https://img.shields.io/badge/Linux-444444?logo=linux&logoColor=ffffff)](https://kiln.app/download)

Prefer to start in code? See the [Python library quickstart](https://docs.kiln.app/developers/python-library-quickstart).

## Use Kiln from your own agent

Kiln has a built-in MCP server. Connect Claude Code, Codex, OpenCode or another agent you already use, and it can work in Kiln for you: create tasks, run evals, compare models and improve the agents you build in Kiln. It is free, and it starts with the Kiln app.

Paste this into your agent:

```
Install Kiln's app, skill, and MCP following the guide here: https://kiln.app/install.md
```

Then ask your agent to work with Kiln, or type `/kiln` (`$kiln` in Codex). The same prompt is in the app under Settings, Connect Your Agent. To set up an agent by hand, see [install.md](https://kiln.app/install.md).

## Demo

[Watch a 2-minute overview](https://kiln.app#demo), or our [end-to-end project demo (20 minutes)](https://docs.kiln.app/docs/end-to-end-project-demo).

## Why Kiln?

Most AI tooling forces a tradeoff: a code-only framework that covers one slice (orchestration *or* evals *or* RAG), or a paid SaaS that locks in your data and can't be extended. Kiln is a free, local-first workbench where a single task and dataset flow through evals, prompts, fine-tuning, RAG, agents, and synthetic data — all in one tool.

- **One dataset, every technique.** Define a task once. Eval it, optimize the prompt, fine-tune a model, generate synthetic data, add RAG — all against the same dataset, with results that compound across stages.

- **Track every axis. Move fast. Don't regress.** Keeping agents running well is hard — a prompt change quietly regresses behavior three steps downstream; a model upgrade improves five things and breaks two. Kiln tracks quality across every dimension you care about, so you iterate without breaking what already works.

  <p align="center">
    <img width="600" alt="Kiln optimization across iterations" src="https://github.com/user-attachments/assets/5517b33b-74dd-444a-9f40-6a9c6d8a1ffc">
  </p>

- **GUI for the whole team, library for engineers.** Kiln's desktop app lets PMs rate outputs, SMEs add training examples, and QA flag regressions — without a terminal. Engineers ship the same tasks via an MIT-licensed Python library. Data scientists can use the library in notebooks and experiments.

- **Local-first.** Most AI platforms are SaaS-only. Kiln runs entirely on your machine. Bring your own API keys, or go fully offline with Ollama. Your data never leaves your control. Team-sync is provided via Git infrastructure you already own.

- **190+ models tested across every provider.** Skip the guesswork — we've tested every model's capabilities across all major providers. OpenAI, Anthropic, Gemini, Bedrock, Ollama, OpenRouter, Fireworks, Groq, any OpenAI-compatible endpoint, and more. Swap models with confidence.

## Open-source Python Library

Build AI tasks in the app. Deploy with the open-source library. Same engine, same project files, no rewrite. The MIT-licensed `kiln-ai` library is the same library used in the app. Load Kiln projects, run tasks, build fine-tunes, work in notebooks, integrate Pandas/Polars dataframes, and more.

```bash
pip install kiln-ai
```

[📚 Library docs](https://docs.kiln.app/developers/python-library-quickstart) · [REST API](https://docs.kiln.app/developers/rest-api) · [PyPI](https://pypi.org/project/kiln-ai/)

## Docs

Full docs at [docs.kiln.app](https://docs.kiln.app). Common starting points:

- [Quickstart](https://docs.kiln.app/getting-started/quickstart) — run your first task in 5 minutes
- [Evals](https://docs.kiln.app/docs/evaluations)
- [RAG](https://docs.kiln.app/docs/documents-and-search-rag)
- [Agents](https://docs.kiln.app/docs/agents)
- [Fine-Tuning](https://docs.kiln.app/docs/fine-tuning-guide)
- [Python Library](https://docs.kiln.app/developers/python-library-quickstart)
- [End-to-end project demo](https://docs.kiln.app/docs/end-to-end-project-demo) (20-min video)

## Community

- Chat with the community on [Discord](https://kiln.app/discord).
- Subscribe to the [newsletter](https://kiln.app/blog) for new features.
- File issues, request features, or open a discussion on [GitHub](https://github.com/Kiln-AI/Kiln/issues).

## Contributing

See [CONTRIBUTING.md](.github/CONTRIBUTING.md) for development setup and contribution guidelines.

## License & Trademarks

Kiln's core Python library and REST server are [MIT-licensed](libs/core/LICENSE.txt). The desktop app is [source-available](app), free to use, and built on the [fair-code](https://faircode.io) model — so Kiln stays free for individuals while remaining sustainable.

Datasets are open JSON. You own and control your datasets.

[Kiln Pro](https://kiln.app/pricing) is our service that adds the AI Assistant and the Eval Builder. It's opt-in, and the core Kiln app remains fully functional without it.

The Kiln name and logos are trademarks of Chesterfield Laboratories Inc.

Copyright 2024 — Chesterfield Laboratories Inc.

