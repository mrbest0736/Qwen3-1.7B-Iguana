# Iguana

Iguana is a local, repo-aware coding assistant built around a tool-using assistant loop, a WebUI plus terminal interface, and a local backend model runtime. The default backend model in this repository is `Qwen/Qwen3-1.7B`, and users can upgrade or swap that out for any Transformers-compatible model they want to run locally. Iguana is designed to inspect a workspace, run controlled tools, retrieve structured context, and help with coding, debugging, validation, and project navigation.

## Status

Iguana is usable now, but it should be treated as a serious beta rather than a finished platform. The architecture is real, the test suite is real, and the safety model is deliberate, but some subsystems are still intentionally lightweight and file-backed.

## What Iguana Can Do

- Run a multi-step assistant loop with tool routing, workflow planning, and tool-result follow-up.
- Work from the terminal or a WebUI launcher.
- Inspect a repo with semantic code search, symbol lookup, import and inheritance graph context, and structured retrieval dossiers.
- Keep local memory for profile notes, project notes, and session summaries.
- Run bounded project validation and controlled background tasks.
- Enforce approval-gated command execution and approval-gated file edits.
- Serve a FastAPI backend with API-key auth, rate limiting, and security headers.
- Produce terminal-friendly ASCII artwork and utility renderings.

## Architecture

- `start.py`: launcher for WebUI, terminal mode, and coding-focused terminal mode.
- `main.py`: runtime wiring, dependency injection, tool execution, retrieval wrappers, and terminal entrypoint.
- `api.py`: FastAPI backend, session persistence, API auth, and streaming responses.
- `iguana_core/assistant_turn.py`: the core turn loop that decides between direct answers, planning, and tool execution.
- `iguana_core/tool_dispatch.py`: tool dispatch for workspace, web, memory, validation, and execution tools.
- `iguana_core/retrieval.py`: structured retrieval bundles, topic dossiers, and cross-source synthesis.
- `iguana_core/semantic_search.py`: semantic index persistence, hashed-vector similarity, and semantic block search.
- `iguana_core/symbol_inspection.py`: symbol definitions, callers, callees, imports, inheritance, and related-file analysis.
- `iguana_core/file_previews.py`: preview-and-approve workflow for file edits and shell-style command execution.

## Quickstart

Iguana now has one install path, one run path, and one test path.

### Install

```bash
python dev.py install
```

This installs Python dependencies from `requirements.txt`, installs the WebUI dependencies in `web/`, and installs the Playwright Chromium browser used for browser-based research.

### Run

```bash
python dev.py run
```

This launches the official Iguana starter in `start.py`. The launcher lets you choose the WebUI, the standard terminal interface, or the coding-focused terminal mode.

Out of the box, the backend targets `Qwen/Qwen3-1.7B`. If you want a different local model, update the configured model name in the runtime config and launcher to point at the Transformers-compatible model you prefer.

### Test

```bash
python dev.py test
```

This runs the root regression suite in `regression_suite.py`.

## Direct Entrypoints

If you need them, the lower-level entrypoints are still available.

- `python start.py`: launcher directly.
- `python main.py`: terminal assistant directly.
- `python api.py`: backend only.
- `npm run dev` in `web/`: frontend only, assuming the backend is already running.

## Safety Model

Iguana is not designed to have unrestricted machine control.

- Shell-style command execution is approval-gated.
- File edits are approval-gated.
- Dangerous command patterns are blocked before approval.
- Memory is local and file-backed, not opaque or remote.
- Search, browser, and code execution tools are bounded by the tool layer rather than left unconstrained.

Read `SAFETY.md` before enabling Iguana in a sensitive environment.

## Memory And Local State

Iguana stores local runtime and memory data in project-local directories.

- `.assistant_state/`: sessions, profile notes, project notes, API security state, and session-memory indexes.
- `.assistant_runtime/`: retrieval caches, semantic indexes, pending edit state, background task state, and other runtime artifacts.

These files are useful for persistence and inspection, but they are not encrypted secrets storage.

## Honest Limitations

- Retrieval uses deterministic hashed-vector similarity, not a learned embedding service.
- Runtime state is mostly JSON and SQLite backed, not a full production datastore.
- Tool orchestration is capable but still strongly policy-driven and custom to this codebase.
- Model quality, latency, and memory usage depend heavily on the local runtime and downloaded model artifacts.
- Browser-assisted research depends on network access and Playwright availability.
- Iguana is built to keep a human in the loop for risky actions, so it will feel more constrained than fully autonomous agents.

## Contributing

See `CONTRIBUTING.md` for workflow, testing expectations, and documentation requirements for safety-sensitive changes.

## License

This repository is licensed under the MIT License. See `LICENSE`.