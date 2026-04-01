# Contributing To Iguana

## Development Workflow

Use the root helper so everyone follows the same path.

### Install

```bash
python dev.py install
```

### Run

```bash
python dev.py run
```

### Test

```bash
python dev.py test
```

## Expectations For Changes

- Keep changes focused and avoid unrelated refactors.
- Add or update regression coverage for behavior changes.
- Preserve approval-gated behavior for risky actions unless the change is explicitly about that policy.
- Update `README.md` and `SAFETY.md` when the user-facing workflow or safety model changes.
- Prefer root-cause fixes over output-only patches.

## Pull Request Guidance

Include the following in a PR description:

- what changed
- why it changed
- how it was validated
- whether safety, retrieval, memory, or command-approval behavior changed

## Areas That Need Extra Care

- `iguana_core/file_previews.py`: approval model for commands and file edits
- `iguana_core/assistant_turn.py`: main orchestration loop
- `iguana_core/retrieval.py` and `iguana_core/semantic_search.py`: retrieval quality and persistence
- `iguana_core/memory_store.py`: on-disk memory behavior
- `api.py`: auth, rate limiting, and exposed backend behavior

## Reporting Bugs

Use the issue templates and include reproduction steps, expected behavior, actual behavior, and the exact command or prompt that triggered the problem when possible.