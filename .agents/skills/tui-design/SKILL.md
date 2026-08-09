# Textual TUI design

- Test at 80×24, a common laptop terminal, and a wide terminal.
- Use responsive containers and hide/collapse secondary information.
- Keep navigation and bindings visible.
- Background refreshes use Textual workers and cancellation.
- Use semantic Rich renderables inside widgets where helpful.
- Animation must be bounded, state-driven, and disableable.
- Write pilot tests for navigation, commands, and changed widgets.
- Preserve the green-glass tokens in `docs/DESIGN_LANGUAGE.md`.
