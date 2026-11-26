# Working rules

- Local-only procedures (full catalog, Qwen surveys) are in `AGENTS.local.md` when it exists.
- Docs for people are in Japanese. The private itinerary lives in `private/`.
- Sessions follow the official catalog: keep `id`, `year`, `url`, `checked_on` and the official English `title`. `title_ja` is an optional short label. Missing values are null; never guess.
- Abstracts, captions and machine summaries go only in `local-data/`. `data/catalog.json` holds metadata for the picked sessions.
- `notes/` and `planning/*.md` are hand-written; catalog updates never overwrite them. Polishing notes: `docs/qwen-notes.md`.
- Times are America/Los_Angeles with an offset. Never copy the 2025 schedule into 2026. Keep `why_ja` short.
- Commits go straight to master, so run the checks in `.github/workflows/check.yml` before committing. Set `reserved` only after a real booking.
- `data/events.json` cites only official or organizer sources; unconfirmed values are null; never copy their descriptions.
