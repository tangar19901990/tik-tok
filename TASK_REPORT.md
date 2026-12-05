# TASK REPORT — GT TIRES HUNTER V1

## Публікація на GitHub

- Репозиторій: https://github.com/tangar19901990/tik-tok
- Гілка GT TIRES HUNTER: `gt-tires-hunter` (створена як нова, без force-push)
- Гілка `main`: не змінювалась (SHA `b00dc77`). Вона належить іншому проєкту (відеопайплайн) і містить відкриті PR #1–#4.
- Резервна гілка `backup-before-gt-tires-hunter`: не змінювалась (SHA `b00dc77`).
- Автентифікація: Git Credential Manager у Windows. Токени і паролі в репозиторії та в чаті не зберігаються.

## Стан функцій

| ID | Функція | Статус | Коміт |
|----|---------|--------|-------|
| F001 | `init_db` + `schema_migrations` | implemented | `861b067` |
| F002 | `backup_db` | implemented | `697003c` |
| F003 | `get_setting` / `set_setting` | implemented | `93da02a` |
| F004 | i18n RU/UA | implemented | `243bb5d` |
| F005 | Імпорт товарів (CSV, ручне введення) | implemented | `90adad0` |
| F006 | Нормалізація розміру, бренду, моделі | implemented | `37a4fb7` |
| F007 | Пошук і фільтрація пропозицій | implemented | `5075dbb` |
| F008 | Ринкова статистика (медіана, квартилі, правила довіри, застарілість) | implemented | `14505a4` |
| F009 | Собівартість (`landed_cost`) і економія відносно медіани F008, режим без ПДВ | implemented | `9029991` |
| F010 | Прибуток, ROI, маржа і ціна беззбитковості, режим без ПДВ | implemented | `a588921` |
| F011 | Оцінка вигідності угоди (`deal_score`) | implemented: `app/deal_score.py`, міграція 5 (`deal_analyses`); реалізація `264eead`; виправлення `price_is_per="set"` — `c667d32`; hard-stop для `set`-цін і канонічний розмір у тестах — `93241c5` | `264eead`, `c667d32`, `93241c5` |
| F012 | База продавців (картка, зв'язок із пропозиціями, історія цін, дублікати за телефоном) | план підготовлено (`TASK_PLAN_F012.md`); код і БД не змінено; реалізація лише за окремим дозволом | — |

## Тести

- Повний набір F001–F011 + UI: 378 / 378 OK (запуск через `.venv`; 332 старі + 46 нових у `tests/test_web.py`).
- F011: `tests/test_deal_score.py` — 50 / 50 OK (у т.ч. 9 тестів для `price_is_per="set"`: hard-stop `AVOID` / `REQUIRES_INSPECTION` / `WEAK`, пріоритет `AVOID`, `INSUFFICIENT_DATA` без hard-stop, збереження в БД: `not_scored` + `INSUFFICIENT_DATA`, `not_scored` + `AVOID`).
- Попереднє виправлення F011: `c667d32` (`set`-ціна → `not_scored`, без урахування hard-stop).
- F010: `tests/test_profit.py` — 47 / 47 OK.
- Команда: `python -B -m unittest discover -s tests -t .`

## Автоматичний workflow

- Правила записані в `AGENT_RULES.md`: тести → TASK_REPORT → diff/status → commit → push у `origin gt-tires-hunter` без force → перевірка remote.
- Це порядок дій агента, а не фоновий процес. Він виконується після кожної команди користувача.
- Заборонено: робота з `main` і `backup-before-gt-tires-hunter`, force-push, публікація секретів і резервних копій, commit при провалених тестах.

## Відкриті питання

- F009 реалізовано в режимі без ПДВ. Режим з ПДВ не реалізовано; податкові правила потрібно уточнити окремо (`DECISIONS.md`).
- Відкладені рішення: таблиця `sources` (до F013), веб-рівень stdlib чи FastAPI (до F012), поріг застарілості через `offers.last_seen_at` (без міграції).
- Припущення для підтвердження: можливі дублікати виключаються зі статистики F008 за замовчуванням.
- F011: відкритих бізнес-питань немає; остаточні правила і ваги затверджено (`TASK_PLAN.md`, `DECISIONS.md`). Міграція 5 — `deal_analyses`.
- F012: окремий етап після F011; міграція 6. Відкриті рішення F012: S1–S5, S7–S10, S12 (`TASK_PLAN_F012.md`). Узгоджено: S6 (міграції) і S11 (F011 не читає `sellers`).

## Локальний інтерфейс (UI)

- План: `TASK_PLAN_UI.md` (коміт `d6fbf8a`).
- Реалізація: `app/web.py` (стандартна бібліотека: `http.server`, `sqlite3`), `app/static/app.css`, `app/static/app.js`, `app/locales/ru.json` і `uk.json` (розширено; набори ключів однакові).
- Екрани: головна (лічильники, останні пропозиції, стан БД, джерела «не підключено»), каталог, пошук, ручне введення, імпорт CSV (перегляд → підтвердження з контрольною сумою), ринкова аналітика, налаштування (мова, валюта, резервна копія).
- Запуск з кореня проєкту: `C:\Users\1\GT_TIRES_HUNTER\.venv\Scripts\python.exe -m app.web` → `http://127.0.0.1:8765/`. Параметри: `--port`, `--db`.
- Безпека: лише `127.0.0.1`; перевірка `Host` і `Origin` (403 для чужих); екранування всіх значень; статика з білого списку; ліміти тіла 64 КБ (форми) і 5 МБ (CSV); CSP і `nosniff`; шлях до файлу з HTTP не приймається.
- Дані: `data/gt_tires_hunter.db`, `data/backups/`, `data/uploads/` — у `.gitignore`, не публікуються.
- Бізнес-логіка F001–F011 не змінювалась; міграції 1–5 без змін; F012 не реалізовано.

## Документи

- Додано `DECISIONS.md` (журнал рішень) і `ROADMAP.md` (фази і наступна функція).
- Відсутні документи з §17 специфікації: `README.md`, `PROJECT_MASTER.md`, `ARCHITECTURE.md`, `DATABASE.md`, `SOURCE_REGISTRY.md`, `TEST_STATUS.md`, `.env.example`.
