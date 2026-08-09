# Design language — Green Glass Operations

## Intent
The interface should feel like a precise operational instrument from an optimistic alternate future: austere, luminous, fast, and alive. It must not become a generic cyberpunk dashboard.

## Tokens

```text
void          #050907
surface       #0a140c
surface-raised#102016
phosphor      #5dff86
phosphor-soft #35bf61
muted         #5f8d68
amber         #ffd166
critical      #ff5d73
```

Exact values may be adjusted for contrast, but their roles remain stable.

## Geometry and hierarchy
- Square or minimally rounded corners.
- Single-cell/thin-line borders.
- Dense panels with strong alignment.
- Uppercase labels and short operational phrases.
- User-authored content remains comfortably readable.
- Selection uses inverse video or a clearly filled phosphor bar.
- Empty states provide the next useful command.

## Terminal behavior
- Minimum supported viewport: 80×24; below that, collapse secondary panes.
- Never assume fixed dimensions.
- Use Textual layouts and reactive breakpoints rather than manually painting the entire terminal.
- Animation refresh rates are bounded and pause when hidden.
- Provide reduced-motion/static mode.
- ASCII graphics are semantic: activity, sync flow, focus timer, or system health—not decoration alone.

## Android behavior
Translate the same hierarchy into Compose without imitating a terminal character-by-character. Keep phosphor, grid, labels, and square instrumentation while preserving touch targets, accessibility, dynamic type, and platform navigation.

## Voice
Use terse system language:

- `VAULT INDEXED`
- `3 TASKS DUE`
- `SYNC IDLE`
- `CONFLICT REQUIRES REVIEW`

Avoid fake military language, gratuitous glitch text, and excessive neon.
