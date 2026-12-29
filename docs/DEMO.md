# Demo script (8 minutes)

The order below builds from "nice dashboard" to "it knows me". Each step is a visible or audible moment.
Rehearse with the real keys in `config.json`, a quiet room, and the camera at chest height.

| # | Say / do | What the audience sees and hears |
|---|---|---|
| 0 | Walk up to the mirror | Screen wakes from dim; **"Good morning, Hidayat!"** banner and voice, then the **morning briefing**: weather, today's events, open notes, top headline. |
| 1 | Point at the screen, move your hand | The glowing cursor follows your finger. |
| 2 | Pinch the Notes card and drag it to the centre, release | Card follows the pinch, glows while dragging, stays where you drop it (persisted per person). |
| 3 | "Hey Mirror, what's the weather?" | Spoken answer in English; weather card highlights. |
| 4 | "Hey Mirror, موسم کیسا ہے؟" | Same question in Urdu, answered **in Urdu** with a neural Urdu voice; the overlay renders right-to-left. |
| 5 | Interrupt it mid-sentence: "stop" | It stops immediately (barge-in). |
| 6 | "Hey Mirror, remind me in 2 minutes to take the chai off" | "I'll remind you to take the chai off in 2 minutes." Timer countdown appears on the Alarms card. |
| 7 | "Hey Mirror, play some music" | Music starts (local folder or Spotify); now-playing card with art and progress. Swipe left in the air → next track. "volume down" → ducks. |
| 8 | Phone: scan the QR on the mirror | Companion opens, already paired. Add a note from the phone → it appears on the mirror instantly. Switch theme to Ember from the phone → mirror changes. |
| 9 | "Hey Mirror, how do I look?" | The vision model comments on your outfit and mood (OpenAI, Gemini or Claude). |
| 10 | "Hey Mirror, let's do 10 squats" | Skeleton overlay, rep counter, it counts "one, two, three… five… ten! Done!" and saves the workout; "go a little lower" if you cheat. |
| 11 | The timer from step 6 rings | Full-screen ring card, tone, spoken reminder; pinch the **Dismiss** button in the air or say "snooze". |
| 12 | A second enrolled person steps in | Greeting by their name; **their** layout, notes and events replace yours. |
| 13 | Tell it something personal: "Hey Mirror, my sister's wedding is on the 14th" | Later: "Hey Mirror, what do I have on the 14th?" → it remembers (facts memory). |

## Setup checklist

- `config.json`: OpenWeatherMap key, NewsAPI key, AI provider key (a vision-capable model for step 9), Spotify client id/secret if using Spotify.
- Two profiles enrolled from the phone (Profiles → Enrol face, 5 samples each, good light).
- A few songs in `music/` (or Spotify app open on the phone).
- `voice.whisper_model: "small"` or better on a PC for Urdu.
- Kiosk window open in Chrome/Chromium (`scripts/run.sh` does it), speakers at a comfortable level (the barge-in detector calibrates to them).

## Talking points

- Everything local by default: wake word, speech recognition, face recognition and gestures run on the device; cloud is used only for the AI answers you configure.
- One Python engine, one web UI: ships on a PC today and on a Raspberry Pi 5 kit with `scripts/install.sh --service`.
- Phone companion with zero app-store friction (installable web app), QR pairing, per-person profiles.
- Roadmap: streaming conversation, plugin SDK (`docs/PLUGINS.md`), hardware kit.
