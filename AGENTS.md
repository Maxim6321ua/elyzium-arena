# AGENTS.md — elyzium-arena

## Purpose
Wave-based mob arena with several halls, upgrades between waves and currency rewards. Endstone plugin `arena` (package `endstone_arena`), entry point in `pyproject.toml`.
Live copy runs on Elysium (`/opt/endstone/endstone-arena`, editable install) — this repo is the source of truth after 2026-11-30.

## Structure
- `src/endstone_arena/__init__.py` — plugin class, commands, events
- `src/endstone_arena/config.toml` — default config (copied to the data folder on first start)
- `src/endstone_arena/i18n.py` — `T()` client-side lang keys, `tr(player, …)` server-side by `player.locale` (bundled `lang.json`, Elyzium uses `/opt/endstone/i18n/lang.json`)

## Rules
- All player texts are lang keys `ely.*` (source: repo `elyzium-i18n`, `strings/*.toml`). No hard-coded Ukrainian strings.
- No emoji / Unicode icons in game strings; form buttons: main text `§2`, subtitle `§6`, Back/Close `§8`.
- Endstone `usages`: never repeat a literal word in several lines (duplicate enum → "Syntax error").
- Never commit server data (db, player files, tokens).

## Build and release
`python -m build --wheel` → `dist/*.whl` → GitHub Release asset. Server deploy: backup to `/opt/backup/`, copy sources, restart `endstone.service`, check the log.
