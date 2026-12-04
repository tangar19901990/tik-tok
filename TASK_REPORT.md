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
| F010 | Прибуток, ROI, маржа і ціна беззбитковості, режим без ПДВ | implemented | коміт реалізації вказано у фінальному звіті |
| F011 | Оцінка вигідності угоди (`deal_score`) | план оновлено рішеннями Q1–Q11 (Q8 потребує уточнення); код не реалізовано | — |

## Тести

- Повний набір F001–F010: 282 / 282 OK (запуск через `.venv`).
- F010: `tests/test_profit.py` — 47 / 47 OK.
- Команда: `python -B -m unittest discover -s tests -t .`

## Автоматичний workflow

- Правила записані в `AGENT_RULES.md`: тести → TASK_REPORT → diff/status → commit → push у `origin gt-tires-hunter` без force → перевірка remote.
- Це порядок дій агента, а не фоновий процес. Він виконується після кожної команди користувача.
- Заборонено: робота з `main` і `backup-before-gt-tires-hunter`, force-push, публікація секретів і резервних копій, commit при провалених тестах.

## Відкриті питання

- F009 реалізовано в режимі без ПДВ. Режим з ПДВ не реалізовано; податкові правила потрібно уточнити окремо (`DECISIONS.md`).
- Відкладені рішення: таблиця `sources` (до F013), веб-рівень stdlib чи FastAPI (до F012), поріг `last_seen_at` (міграція 5).
- Припущення для підтвердження: можливі дублікати виключаються зі статистики F008 за замовчуванням.

## Документи

- Додано `DECISIONS.md` (журнал рішень) і `ROADMAP.md` (фази і наступна функція).
- Відсутні документи з §17 специфікації: `README.md`, `PROJECT_MASTER.md`, `ARCHITECTURE.md`, `DATABASE.md`, `SOURCE_REGISTRY.md`, `TEST_STATUS.md`, `.env.example`.
