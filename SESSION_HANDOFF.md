# SESSION HANDOFF — GT TIRES HUNTER

Дата: 2026-12-05
Репозиторій: `C:\Users\1\GT_TIRES_HUNTER` · GitHub: https://github.com/tangar19901990/tik-tok
Гілка: `gt-tires-hunter` (працюємо лише в ній; `main` і `backup-before-gt-tires-hunter` не чіпати)
Стан: HEAD = `origin/gt-tires-hunter`, робоче дерево чисте. Точний SHA — `git log -1`.

## 1. Стан проєкту

Реалізовано: **F001–F010**. Тести: **282 / 282 OK**.
Тільки планування (код не написано, БД не змінено): **F011** (`deal_score`), **F012** (база продавців, окремий етап після F011).

| ID | Функція | Статус | Коміт |
|---|---|---|---|
| F001 | `init_db` + `schema_migrations` | implemented | `861b067` |
| F002 | `backup_db` | implemented | `697003c` |
| F003 | `get_setting` / `set_setting` | implemented | `93da02a` |
| F004 | i18n RU/UA | implemented | `243bb5d` |
| F005 | Імпорт товарів (CSV, ручне введення) | implemented | `90adad0` |
| F006 | Нормалізація розміру, бренду, моделі (міграція 3) | implemented | `37a4fb7` |
| F007 | Пошук і фільтрація пропозицій (міграція 4) | implemented | `5075dbb` |
| F008 | Ринкова статистика | implemented | `14505a4` |
| F009 | Собівартість (`landed_cost`), економія, режим без ПДВ | implemented | `9029991` |
| F010 | Прибуток, ROI, маржа, беззбитковість, режим без ПДВ | implemented | `a588921` |
| F011 | Оцінка угоди (`deal_score`) | planned: план (`TASK_PLAN.md`) за 12 підтвердженими рішеннями | — |
| F012 | База продавців | planned: план (`TASK_PLAN_F012.md`), етап після F011 | — |

## 2. Міграції

- Наявні в `app/db.py`: 1–4.
- **Міграція 5 — `deal_analyses`** (F011, історія розрахунків).
- **Міграція 6 — F012** (`sellers`, `offers.seller_id`, `price_history`, `sellers.last_seen_at`).
- `offers.last_seen_at` (поріг застарілості F008) відкладено, без міграції.

## 3. Наступна дія

**Нічого не починати без окремого дозволу користувача.** Код F011 і F012 не писати.

Для F011 відкритих бізнес-питань немає. Остаточні правила — `TASK_PLAN.md`, розділи 1–6.

Для F012 (`TASK_PLAN_F012.md`, розділ 10): S1–S5, S7–S10, S12 не підтверджено. S6 (міграції) і S11 (F011 не читає `sellers`) узгоджено.

## 4. Підтверджені рішення

**F005–F010:** див. `DECISIONS.md`. Розділи не змінювалися.

**F011 (12 рішень, `TASK_PLAN.md`, розділ 1):**
1. Відсутні компоненти: оцінка за наявними даними, `coverage_percent`, обмеження за низького покриття.
2. Вигода: F009 `saving_percent`. F010 margin не використовується.
3. `target_size_key` необов'язковий.
4. `used_uninspected` → `REQUIRES_INSPECTION`.
5. `retreaded` → `WEAK` обов'язково (0 балів за стан); `carcass_only` → `AVOID`.
6. Історія продавця — лише після F012 окремим планом; відсутність історії не є негативом.
7. Мала кількість або застарілість ринкових даних знижує довіру і обмежує оцінку.
8. Ліквідність у V1 не враховується.
9. Результат: бал 0–100, категорія, пояснення.
10. Ваги фіксовані: вигода 45, стан 25, сумісність 15, ринкові дані 15.
11. Історія розрахунків зберігається окремою функцією (дата, бал, категорія, вихідні дані).
12. `SUSPICIOUS` у V1 не реалізується.

Принципи: hard-stop має пріоритет над балом; ціна не перекриває критичні ризики; невідомий статус продавця не означає ненадійність; дані не вигадуються.

## 5. Команди

Запуск тестів (з кореня репозиторію):
```
C:\Users\1\GT_TIRES_HUNTER\.venv\Scripts\python.exe -B -m unittest discover -s tests -t .
```
Очікувано: `Ran 282 tests` / `OK`.

Перевірка Git:
```
git -C C:\Users\1\GT_TIRES_HUNTER status -sb
git -C C:\Users\1\GT_TIRES_HUNTER log --oneline -5
git -C C:\Users\1\GT_TIRES_HUNTER ls-remote origin refs/heads/gt-tires-hunter
```

Публікація (лише документація або затверджений код):
```
git -C C:\Users\1\GT_TIRES_HUNTER add <файли>
git -C C:\Users\1\GT_TIRES_HUNTER commit -m "<опис>"
git -C C:\Users\1\GT_TIRES_HUNTER push origin gt-tires-hunter
```

Заборонено: `git push --force`, `git reset`, `git stash`, переписування історії, робота з `main`.

## 6. Відомі розбіжності (виправляти окремо, з дозволу)

1. `TASK_REPORT.md`, розділ «Відкриті питання» і `ROADMAP.md`: частково застарілі формулювання. Відкриті пункти зведено до `TASK_PLAN.md` і `TASK_PLAN_F012.md`.
2. `AGENT_RULES.md` вимагає план у `TASK_PLAN.md`. План F012 лежить окремо (`TASK_PLAN_F012.md`). Вирішити: окремий файл чи об'єднання.
3. `GT_TIRES_HUNTER_V1_SPEC.md`, §8 описує `sellers` і `sources` окремо. Таблиця `sources` відкладена до F013.
4. Персональні дані в `offers.raw_json` можуть існувати з імпортів F005 (S4 F012).
5. Попередження Git про CRLF/LF при коміті не впливають на вміст.
6. Пам'ять агента може містити застарілі записи. Перед використанням перевіряти стан через Git.

## 7. Ключові файли

- `AGENT_RULES.md` — обов'язкові правила агента.
- `TASK_PLAN.md` — план F011 (12 рішень, технічні параметри).
- `TASK_PLAN_F012.md` — план F012 (етап після F011).
- `TASK_REPORT.md` — статус функцій і тестів.
- `DECISIONS.md` — журнал рішень.
- `ROADMAP.md`, `FUNCTION_REGISTER.md`, `CHANGELOG.md`.
- `GT_TIRES_HUNTER_V1_SPEC.md` — специфікація V1.
- `app/` — модулі F001–F010; `app/db.py` — міграції 1–4.
- `tests/` — 282 тести F001–F010.

## 8. Перевірка перед продовженням

- `git status` чистий; HEAD = `origin/gt-tires-hunter`.
- Тести зелені (282 OK).
- F011 і F012 не реалізовано; реалізація лише за окремим дозволом.
