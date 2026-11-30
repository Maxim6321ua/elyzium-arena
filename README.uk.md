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
Усі тексти — ключі `ely.*`: гравець з українською мовою гри бачить українську, решта — англійську. Серверні тексти беруться з `lang.json`, вшитого у wheel. Форми й перекладні повідомлення чату перекладає клієнт, тож встановіть пак ресурсів **Elyzium Texts** з [elyzium-i18n](https://github.com/Maxim6321ua/elyzium-i18n) (без нього гравці бачитимуть сирі ключі на кшталт `ely.arena.title`).

## Примітки
Кастомним босам потрібен **elyzium-leaderboards-pack** (там сутності босів). Нагороди — через elyzium-economy.

## Збірка з вихідників
```bash
pip install build
python -m build --wheel   # wheel з’явиться в dist/
```

---
Приватний репозиторій Timoxa Craft Studio (TCS). Частина набору плагінів Elyzium Network.
