# Adding a widget (plugin guide)

A widget is two small pieces: a **Python data provider** that publishes a retained topic on the
event bus, and a **React component** that renders that topic on the kiosk. The engine, the
WebSocket hub, layout persistence, dragging, theming and the companion toggles all come for free.

## 1. Python: publish data

Create `mirror/services/quotes.py`:

```python
import asyncio, time
from mirror.core.bus import EventBus
from mirror.core.config import Settings

class QuotesService:
    TOPIC = "data.quotes"            # convention: data.<widget>

    def __init__(self, settings: Settings, bus: EventBus) -> None:
        self.bus = bus
        self._task = None

    async def start(self) -> None:   # called once by the engine on its asyncio loop
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _loop(self) -> None:
        while True:
            # fetch / compute, then publish; retained=True means late clients get it in their snapshot
            self.bus.publish(self.TOPIC, {"text": "Do one thing well.", "updated_at": time.time()}, retain=True)
            await asyncio.sleep(3600)
```

Register it in `mirror/app.py` (`Engine.__init__`: create it; `Engine._services()`: add it to the list)
and add `"quotes"` to `WIDGETS` and `DEFAULT_LAYOUT` in `mirror/server/app.py` and to
`UIConfig.widgets` in `mirror/core/config.py`.

Rules of thumb:
- Never block the event loop: use `httpx.AsyncClient`, `asyncio.to_thread`, or a background thread.
- Publish from any thread with `bus.publish(...)`; handlers run on the engine loop.
- Keep payloads JSON-serialisable and small; the kiosk may receive them 30 times a second for cursor data, so keep your own topic event-driven.

## 2. React: render it

Create `web/src/kiosk/widgets/QuotesWidget.tsx`:

```tsx
import { useMirror } from '@/store'

export function QuotesWidget() {
  const quote = useMirror((s) => s.topics['data.quotes'] as { text: string } | undefined)
  return (
    <div className="widget-body">
      <div className="widget-title">QUOTE</div>
      <p className="text-[clamp(1rem,2.2vh,2rem)] leading-snug">{quote?.text ?? '…'}</p>
    </div>
  )
}
```

Then map the widget name to the component where the kiosk builds its widget list
(`web/src/kiosk/Kiosk.tsx`), add a default rectangle in `web/src/lib/utils.ts`, and a label in the
companion's Mirror tab. Use viewport-relative sizes (`vh`, `clamp()`) so the widget scales from
720p to 4K, and theme variables (`var(--accent)`, `var(--muted)`) instead of fixed colours.

## 3. Voice (optional)

Add an intent in `mirror/ai/intents.py` (word-boundary matching, English and Urdu keywords) and a
handler in `mirror/ai/assistant.py` that returns a `Reply(text_spoken, text_shown, lang,
actions=[{"action": "focus_widget", "widget": "quotes"}])`. Anything the intent router does not
recognise still falls through to the LLM.

## 4. Phone (optional)

Expose REST under `/api/quotes` in `mirror/server/app.py` (use the `auth` dependency) and add a
tab or card in `web/src/companion/`. The companion sends `Authorization: Bearer <token>`
automatically through `web/src/lib/api.ts`.

## Testing

- Engine: `pytest tests/` — add a test that constructs your service with an `EventBus()` and asserts
  the published payload.
- UI: `cd web && npm run mock` serves the kiosk with fake data; extend `scripts/mock-server.mjs` with your
  topic, then `npm run shots` for Playwright screenshots.
