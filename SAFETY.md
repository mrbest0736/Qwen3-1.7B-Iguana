# Safety Model

Iguana is designed to help with coding and repo navigation without silently turning into an unrestricted shell agent. This document explains the current safety model and the limits you should assume when operating it.

## Core Principle

Iguana is allowed to inspect, retrieve, reason, and propose changes freely inside the workspace, but risky state-changing operations are intentionally constrained.

## Command Approval

Command execution is not meant to be open-ended shell access.

- High-level command execution goes through a preview-and-approval flow.
- Only one high-level command is approved at a time.
- Command chaining, pipes, redirects, and shell separators are blocked.
- Nested shell escape patterns such as launching another `cmd` or `powershell` process are blocked.
- Clearly destructive commands such as delete, remove-directory, format, shutdown, registry deletion, and service deletion patterns are blocked before execution.

The current enforcement lives in the command preview and validation logic in `iguana_core/file_previews.py`.

## File Edit Approval

File edits are also approval-gated.

- Iguana can build file or directory change previews.
- A pending edit is stored locally until it is explicitly applied or discarded.
- The preview includes a diff so the operator can inspect what would change.

This is meant to keep repo modifications reviewable instead of silently mutating files.

## Memory Behavior

Iguana stores memory locally in project files. It does not hide that state behind a remote service.

### What Is Stored

- Session transcripts and session files under `.assistant_state/sessions/`.
- Profile notes in `.assistant_state/profile.json`.
- Project notes in `.assistant_state/project_memory.json`.
- Session summary indexes in `.assistant_state/session_memory.json`.
- Retrieval indexes, dossier caches, pending previews, and background-task metadata under `.assistant_runtime/`.

### What This Means Operationally

- Memory is persistent until you clear it.
- Memory is local to the machine and workspace state.
- Memory is inspectable because it is file-backed.
- Memory should be treated as sensitive local data if prompts or notes contain secrets.
- Memory is not encrypted secrets storage.

If you need stricter handling, do not feed Iguana secrets you would not want written to local state files.

## Code Execution And Validation

Iguana includes bounded execution surfaces.

- Python snippet execution is routed through a constrained sandbox helper.
- Project validation runs explicit validation commands and captures bounded output.
- Background tasks are tracked locally with task records and logs.

These capabilities are useful, but they still execute local code. Use them with the same care you would use for any developer automation on your machine.

## Web And Browser Access

Iguana can use web search, public-page fetches, and browser-based page inspection.

- These tools are intended for public URLs and research tasks.
- Browser-assisted page rendering depends on Playwright and a local Chromium install.
- External content is still untrusted input and should be treated accordingly.

## Known Limits Of The Safety Model

- The model can still produce bad suggestions.
- Approval gating reduces risk but does not replace operator review.
- Local state files make behavior auditable, but they also mean sensitive prompts can persist on disk.
- The current system is designed for a developer workstation, not a hardened multi-tenant environment.

## Recommended Operator Practices

- Review pending commands and file diffs before approval.
- Keep `.assistant_state/` and `.assistant_runtime/` out of shared commits unless you explicitly need them.
- Do not treat Iguana as a secrets manager.
- Run Iguana with the minimum network and filesystem exposure appropriate for your environment.
- Re-run `python dev.py test` after changing tool routing, approval logic, retrieval, or memory behavior.