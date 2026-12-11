# Моб-арена — Elyzium

[English](README.md) · **Українська**

Арена з хвилями мобів, кількома залами, прокачкою між хвилями і нагородою у валюті.

## Можливості
- 17 хвиль: 12 звичайних + 5 кастомних босів з уміннями й помічниками
- Очки на прокачку і окрема нагорода на баланс
- Прокачки: «Щедра здобич», лікування, сила, швидкість тощо
- Ванд адміна для будівництва залів, інструмент перебудови арен

## Встановлення
1. Відкрийте **Releases** праворуч і завантажте **`endstone_arena-1.0.0-py3-none-any.whl`** з останнього релізу.
2. Скопіюйте файл `.whl` у папку `plugins/` вашого сервера [Endstone](https://github.com/EndstoneMC/endstone).
3. Перезапустіть сервер. У консолі має з’явитися `Enabling arena`.

**Вимоги:** Endstone 0.11 або новіший, Bedrock Dedicated Server 1.26.60+, Python 3.10+.

### Інші плагіни Elyzium
- **elyzium-economy** — необов’язково, дає додаткові можливості
- **elyzium-combat-cooldown** — необов’язково, дає додаткові можливості

## Команди
| Команда | Що робить | Використання |
|---|---|---|
| `/arena` | Моб-арена | `/arena`<br>`/arena leave`<br>`/arena wand`<br>`/arena create <name: str>`<br>`/arena exit <name: str>`<br>`/arena delete <name: str>` |
| `/arenastyle` | Оформлення будівель арен (адмін) | `/arenastyle [action: str] [arena: message]` |

## Дозволи
| Дозвіл | Що дає | За замовчуванням |
|---|---|---|
| `arena.use` | Грати на моб-арені | усі |
| `arena.admin` | Ставити і зносити моб-арени | ніхто (видати окремо) |

Дозволи видаються будь-яким плагіном дозволів (на Elyzium — [elyzium-ranks](https://github.com/Maxim6321ua/elyzium-ranks), `/rank`).

## Налаштування
Стандартний конфіг — `src/endstone_arena/config.toml`; під час першого запуску він копіюється в `plugins/arena/config.toml` у папці сервера (правити там, потім перезапуск). Розділи/опції верхнього рівня: `max_players`, `countdown_seconds`, `shop_seconds`, `max_alive`, `spawn_per_tick`, `spawn_budget`, `min_width`, `min_height`, `max_span`, `payout`, `points`, `shop`, `waves`, `themes`.

## Мови
Усі тексти — ключі `ely.*`: гравець з українською мовою гри бачить українську, решта — англійську. Серверні тексти беруться з `lang.json`, вшитого у wheel. Форми й перекладні повідомлення чату перекладає клієнт, тож встановіть пак ресурсів **Elyzium Texts** — файл **`elyzium-texts.mcpack`** додано до кожного релізу цього плагіна (розпакуйте в `resource_packs/`, додайте у `world_resource_packs.json` і поставте `texturepack-required=true`; без нього гравці бачитимуть сирі ключі на кшталт `ely.arena.title`).

## Примітки
Кастомним босам потрібен **elyzium-leaderboards-pack** (`elyzium-leaderboards-pack.mcaddon` додано до релізу цього плагіна; там сутності босів). Нагороди — через elyzium-economy.

## Збірка з вихідників
```bash
pip install build
python -m build --wheel   # wheel з’явиться в dist/
```

## Автор і ліцензія
Автор — **[Maxim6321ua](https://github.com/Maxim6321ua)**, **[Timoxa Craft Studio (TCS)](https://timoxacraft.com)**.

Ліцензія [MIT](LICENSE): плагін можна використовувати, змінювати й поширювати, зокрема на серверах з донатом, якщо зберігати повідомлення про авторські права з іменем автора. Якщо робите форк чи свій плагін на основі цього — вкажіть Timoxa Craft Studio і дайте посилання на цей репозиторій.

---

## 💬 Спільнота

Бета-збірки, баг-репорти та голосування за нові функції:

[![Discord](https://discord.com/api/guilds/1461404933600444530/widget.png?style=banner2)](https://discord.gg/xTBa3JYG8n) [![Telegram](https://timoxacraft.com/live/telegram.png)](https://t.me/addonsmaxim)

[![YouTube](https://timoxacraft.com/live/youtube.png)](https://www.youtube.com/@TimoxaCraftStudio) [![TikTok](https://timoxacraft.com/live/tiktok.png)](https://www.tiktok.com/@timoxacraftstudio)

[![Website](https://timoxacraft.com/live/site.png)](https://timoxacraft.com)

Знайшли баг або маєте ідею? Напишіть нам — оновлення виходять завдяки вашим відгукам.

Створено **Timoxa Craft Studio (TCS)** · частина набору плагінів Elyzium Network.
