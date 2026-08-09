# Navigation revamp

This pass replaces the previous ad-hoc TUI navigation with a single canonical route model.

## Fixed

- Sidebar now includes every keyboard-addressable section, including TOOLS.
- Sidebar order and numeric shortcuts are identical.
- Programmatic `1`-`9` navigation updates the highlighted sidebar item.
- ListView selection routes through the same navigation function as shortcuts.
- `[` and `]` provide section back/forward history.
- `←` explicitly returns focus to the sidebar; `→` enters meaningful workspace content.
- The global action bar no longer contains nine unrelated controls on every screen; actions are contextual.
- Calendar GRID and DAY views are generated from actual calendar records and the actual current month/day instead of hard-coded dates/events.
- SYNC does not attempt a Drive catalog request when Drive is not online.
- Syncthing health works for native and Docker deployments.
- Drive repository folder selection is persisted under the user config directory.

## Canonical routes

1 TODAY
2 TASKS
3 NOTES
4 STUDY
5 SYSTEM
6 CALENDAR
7 FILES
8 SYNC
9 TOOLS

## Validation

- `python -m py_compile` passes for modified Python modules.
- `PYTHONPATH=src pytest -q --ignore=tests/test_tui.py`: 32 passed in the patch environment.
- Textual runtime tests were not executed because Textual is not installed in this patch environment. Run `uv sync --extra dev && pytest` in the local project venv to validate them.
