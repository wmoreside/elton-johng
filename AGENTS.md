# Agent Instructions

## Commands

```bash
uv run elton-johng          # run app
uv run sync --locked        # update env
uv run ruff check --fix     # lint and fix
uv run ruff format          # format
uv run ty check             # type check
uv run pytest               # run tests
```

## Testing

All validation commands have been wrapped in a single [`check.sh`](scripts/check.sh) script for convenience. Use this to verify your changes. Always run it with `sandbox_permissions: "require_escalated"`, as the sandbox blocks the socket operations required by asyncio, causing async tests to hang.

## Conventions

- Callback functions should be named `on_<scenario>`. Ex. `on_playback_finished`.
- Test cases should be named `test_<function>_<scenario>`. Ex: `test_parse_rejects_invalid_inputs`.
- Private methods should appear after public methods.
