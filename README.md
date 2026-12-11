# Mob Arena — Elyzium

**English** · [Українська](README.uk.md)

Wave-based mob arena with several halls, upgrades between waves and currency rewards.

## Features
- 17 waves: 12 classic waves + 5 custom bosses with abilities and helpers
- Points for upgrades and a separate reward paid to the balance
- Upgrades such as Bountiful Loot, healing, strength, speed
- Admin wand to build halls, arena restyle tool

## Installation
1. Open **Releases** on the right and download **`endstone_arena-1.0.0-py3-none-any.whl`** from the latest release.
2. Copy the `.whl` file into the `plugins/` folder of your [Endstone](https://github.com/EndstoneMC/endstone) server.
3. Restart the server. In the console you should see `Enabling arena`.

**Requirements:** Endstone 0.11 or newer, Bedrock Dedicated Server 1.26.60+, Python 3.10+.

### Other Elyzium plugins
- **elyzium-economy** — optional, enables extra features
- **elyzium-combat-cooldown** — optional, enables extra features

## Commands
| Command | What it does | Usage |
|---|---|---|
| `/arena` | Mob arena | `/arena`<br>`/arena leave`<br>`/arena wand`<br>`/arena create <name: str>`<br>`/arena exit <name: str>`<br>`/arena delete <name: str>` |
| `/arenastyle` | Arena building design (admin) | `/arenastyle [action: str] [arena: message]` |

## Permissions
| Permission | Gives | Default |
|---|---|---|
| `arena.use` | Play the mob arena | everyone |
| `arena.admin` | Build and remove arenas | nobody (grant it) |

Grant permissions with any permission plugin (on Elyzium: [elyzium-ranks](https://github.com/Maxim6321ua/elyzium-ranks), `/rank`).

## Configuration
The default config is `src/endstone_arena/config.toml`; on first start it is copied to `plugins/arena/config.toml` in the server folder (edit it there, then restart). Comments in the file are in Ukrainian. Top-level sections/options: `max_players`, `countdown_seconds`, `shop_seconds`, `max_alive`, `spawn_per_tick`, `spawn_budget`, `min_width`, `min_height`, `max_span`, `payout`, `points`, `shop`, `waves`, `themes`.

## Languages
Every text is a lang key `ely.*`: players whose game is in Ukrainian see Ukrainian, everyone else sees English. Server-side texts use the `lang.json` bundled in the wheel. Forms and translatable chat messages are translated by the client, so install the **Elyzium Texts** resource pack — **`elyzium-texts.mcpack`** is attached to every release of this plugin (unzip it into `resource_packs/`, add it to `world_resource_packs.json` and set `texturepack-required=true`; without it players see raw keys like `ely.arena.title`).

## Notes
Custom bosses need the **elyzium-leaderboards-pack** (`elyzium-leaderboards-pack.mcaddon` is attached to this plugin's release; it holds the boss entities). Rewards need elyzium-economy.

## Building from source
```bash
pip install build
python -m build --wheel   # the wheel appears in dist/
```

## Author & license
Made by **[Maxim6321ua](https://github.com/Maxim6321ua)** — **[Timoxa Craft Studio (TCS)](https://timoxacraft.com)**.

Released under the [MIT License](LICENSE): you may use, change and share this plugin, also on servers with donations, as long as you keep the copyright notice with the author's name. If you fork it or build on it, please credit Timoxa Craft Studio and link back to this repository.

---

## 💬 Community

Beta builds, bug reports and voting on new features:

[![Discord](https://discord.com/api/guilds/1461404933600444530/widget.png?style=banner2)](https://discord.gg/xTBa3JYG8n) [![Telegram](https://timoxacraft.com/live/telegram.png)](https://t.me/addonsmaxim)

[![YouTube](https://timoxacraft.com/live/youtube.png)](https://www.youtube.com/@TimoxaCraftStudio) [![TikTok](https://timoxacraft.com/live/tiktok.png)](https://www.tiktok.com/@timoxacraftstudio)

[![Website](https://timoxacraft.com/live/site.png)](https://timoxacraft.com)

Found a bug or have an idea? Leave a comment — updates are driven by your feedback.

Made by **Timoxa Craft Studio (TCS)** · part of the Elyzium Network plugin set.
