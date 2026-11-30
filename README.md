# Mob Arena — Elyzium

Wave-based mob arena with several halls, upgrades between waves and currency rewards.

> 🇺🇦 Моб-арена: кілька залів, хвилі нечисті, очки і виплата на баланс

Part of the **Elyzium Network** plugin set by Timoxa Craft Studio (Minecraft Bedrock, [Endstone](https://github.com/EndstoneMC/endstone)).

## Features
- 17 waves: 12 classic waves + 5 custom bosses with abilities and helpers
- Points for upgrades and a separate reward paid to the balance
- Upgrades such as Bountiful Loot, healing, strength, speed
- Admin wand to build halls, arena restyle tool

## Install
1. Download `endstone_arena-1.0.0-py3-none-any.whl` from the latest **Release** of this repo.
2. Put the `.whl` file into the `plugins/` folder of your Endstone server.
3. Restart the server. The config appears in `plugins/arena/config.toml` (the plugin data folder) on first start.

Requirements: Endstone 0.11+, Bedrock Dedicated Server 1.26.60+, Python 3.10+.

### Works with
- elyzium-economy (optional, extra features)
- elyzium-combat-cooldown (optional, extra features)

## Commands
- `/arena`
- `/arena leave`
- `/arena wand`
- `/arena create <name>`
- `/arena exit <name>`
- `/arena delete <name>`
- `/arenastyle [action] [arena]`

## Permissions
| Permission | Description | Default |
|---|---|---|
| — | — | — |

## Languages
Texts are lang keys `ely.*`: Ukrainian for players whose game is in Ukrainian, English for everyone else. Server-side texts come from the bundled `lang.json`; forms and chat texts sent as translatable keys need the **Elyzium Texts** resource pack (repo `elyzium-i18n`, or the `elyzium-leaderboards-pack` RP).
## Notes
Custom bosses need the **elyzium-leaderboards-pack** (it holds the boss entities). Rewards need elyzium-economy.

## Build from source
```bash
pip install build
python -m build --wheel
```
The wheel is written to `dist/`.

---
Private repository of Timoxa Craft Studio. Version 1.0.0.
