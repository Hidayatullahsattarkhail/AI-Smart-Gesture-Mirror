# Smart Mirror web UI

One Vite + React + TypeScript app with two surfaces:

| Path | Surface |
|---|---|
| `/` (`/?kiosk=1` hides the mouse cursor) | Full-screen mirror UI: widgets, virtual cursor, gesture drag, assistant overlay, greeting, pairing card |
| `/app` | Phone companion PWA: pair by QR / code, notes, events, widget toggles, themes, language, profiles |

Both talk to the Python engine over `/ws` (WebSocket) and `/api/*` (REST). The protocol is
specified in `docs/ROADMAP.md`; the TypeScript types live in `src/lib/types.ts`.

## Scripts

```bash
npm install
npm run dev        # Vite dev server on :5173, proxies /api and /ws to the engine on :8765
npm run build      # typecheck + build into ../mirror/server/static (served by the engine)
npm run mock       # fake engine on :8899 serving the built UI with simulated data
npm run shots      # Playwright: screenshots + behaviour checks against the mock
```

## Layout

- `src/store.ts` – zustand store; applies every server message and exposes actions
- `src/lib/ws.ts` – WebSocket client with reconnect/backoff and raw event listeners
- `src/lib/api.ts` – REST client with bearer token (companion)
- `src/kiosk/` – mirror UI (`Kiosk.tsx`, `WidgetFrame.tsx`, `GestureController.tsx`, `VirtualCursor.tsx`, `AssistantOverlay.tsx`, `widgets/*`)
- `src/companion/` – phone UI (`Companion.tsx`, `PairScreen.tsx`, `tabs/*`)
- `scripts/mock-server.mjs`, `scripts/screenshot.cjs` – development harness

## Conventions

- Widget positions are fractions of the viewport (`x, y, w, h` in 0–1), so a layout works on any screen.
- Widget content sizes itself with container-query units (`cqh`/`cqw`) inside `.widget-body`, so text scales with the card and the screen (1080p → 4K).
- Themes are CSS variables switched with `data-theme` on `<html>`: `aurora`, `midnight`, `ember`, `mono`.
- Urdu text gets `dir="auto"` and the `.urdu` font stack (Noto Nastaliq Urdu → Noto Naskh Arabic fallbacks).
