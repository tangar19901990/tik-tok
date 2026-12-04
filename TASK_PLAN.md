# TASK PLAN — F011: оцінка вигідності угоди (`deal_score`)

Статус: **затверджено користувачем 2026-12-05 як остаточні бізнес-рішення V1.** Етап A — документація (цей файл). Етап B — реалізація лише після коміту плану і без зміни F001–F010, крім одного рядка в `tests/test_offers.py` (розділ 9).

Позначення: **ЗАТВЕРДЖЕНО** — правило з повідомлення користувача. **ТЕХНІЧНА ДЕТАЛЬ** — опис реалізації, який не змінює затверджених бізнес-правил; його буде зазначено у звіті.

## 1. Модель оцінки

Загальна оцінка 0–100 балів. **ЗАТВЕРДЖЕНО** фіксовані ваги:

| Компонент | Максимум | Джерело |
|---|---|---|
| Вигода від ціни | 45 | F009 `saving_percent` |
| Стан шини | 25 | `offers.condition` |
| Технічна сумісність | 15 | `target_size_key` і `offers.size_key` |
| Якість ринкових даних | 15 | F008 `sample_size` і `confidence` після фільтрації |
| **Разом** | **100** | |

Не входять у V1:
- надійність продавця (після F012 окремим планом);
- ліквідність і швидкість перепродажу;
- окремі бали за доставку (витрати доставки вже враховані у F009).

Не використовуються: F010 `margin_percent` і `profit_minor`.

## 2. Правила нарахування

### 2.1 Вигода від ціни (максимум 45)
- Джерело: лише `savings["saving_percent"]` з F009.
- `saving_percent <= 0` → 0 балів.
- `saving_percent >= 15` → 45 балів.
- Від 0 до 15 % — лінійна шкала: `points = round_half_up(45 * saving_percent / 15)`.
- Розрахунок детермінований, округлення HALF_UP, `Decimal`, без `float` у балах.
- Якщо `savings["status"] != "calculated"` — компонент `missing` з причиною `savings.reason`.

### 2.2 Стан шини (максимум 25)
- `new` → 25 балів.
- `used_inspected` → 18 балів. Це лише наявність статусу перевірки. Глибина протектора, DOT, пошкодження та інші результати огляду не вигадуються.
- `unknown` → компонент `missing`, не нуль.
- `used_uninspected` → мітка `REQUIRES_INSPECTION` (розділ 4). Компонент стану: `missing`, причина `requires_inspection`. **ТЕХНІЧНА ДЕТАЛЬ:** бали для цього стану не визначені повідомленням, тому не нараховуються.
- `retreaded` → 0 балів за стан і обов'язкова мітка `WEAK` (розділ 4).
- `carcass_only` → мітка `AVOID` (розділ 4). Компонент стану: 0 балів.

### 2.3 Технічна сумісність (максимум 15)
- `target_size_key` не задано → компонент `missing`; сумісність не оцінюється.
- Розмір збігається → 15 балів.
- Розмір не збігається → мітка `AVOID` (розділ 4). Компонент: 0 балів. **ТЕХНІЧНА ДЕТАЛЬ:** компонент рахується як доступний з 0 балами.

### 2.4 Якість ринкових даних (максимум 15)
Використовуються результати F008 після його фільтрації застарілих і непридатних пропозицій.
- 5 або більше якісних пропозицій → 15 балів, довіра `high`.
- 3–4 пропозиції → 8 балів із 15, довіра `low`.
- Менше 3 → компонент `missing`, недостатньо даних.
- Кількість пропозицій і якість ринку не вигадуються.

## 3. Покриття та нормалізація

**ЗАТВЕРДЖЕНО:**
- відсутній компонент не вважається нульовим, не дає балів і виключається з доступного максимуму;
- відсутній компонент зменшує `coverage_percent`.

Формули:
- `score = round_half_up(sum(points) * 100 / sum(available_max_points))`;
- `coverage_percent` — частка доступної ваги від 100 балів (тобто сума максимумів доступних компонентів).

**ЗАТВЕРДЖЕНО — обмеження:**
- покриття нижче 70 % → максимальний результат 69;
- низька довіра до ринкових даних (F008 `low`) → максимальний результат 69;
- якщо діють обидва обмеження, застосовується найсуворіше (69);
- недостатні дані не підвищують категорію.

**ТЕХНІЧНА ДЕТАЛЬ:** якщо доступних компонентів немає (`available_max = 0`), `score = None`, мітка `INSUFFICIENT_DATA`.

**ТЕХНІЧНА ДЕТАЛЬ, довіра:** `confidence = "high"`, якщо F008 довіра `normal` і покриття ≥ 70 %; в інших випадках, коли бал обчислено, `confidence = "low"`; якщо бал не обчислено, `confidence = None`.

## 4. Категорії і hard-stop

**ЗАТВЕРДЖЕНО — числові категорії:**
- 85–100 → `EXCELLENT_DEAL`;
- 70–84 → `GOOD_DEAL`;
- 50–69 → `FAIR`;
- 0–49 → `WEAK`.

**ЗАТВЕРДЖЕНО — пріоритет hard-stop над числовою категорією:**
1. `AVOID` — `carcass_only` або невідповідність розміру (`target_size_key` задано і не збігається);
2. `REQUIRES_INSPECTION` — `used_uninspected`;
3. `WEAK` — `retreaded`, без можливості підвищення і без `GOOD_DEAL` / `EXCELLENT_DEAL` незалежно від балу.

Якщо спрацював hard-stop, `score` все одно обчислюється і показується для прозорості, але `label` визначається hard-stop.

**ЗАТВЕРДЖЕНО:** `SUSPICIOUS` не реалізується. Невідомий статус продавця не вважається негативним. Попередження — лише з об'єктивних підстав: наприклад, `duplicate_status = possible`.

## 5. Історія розрахунків

**ЗАТВЕРДЖЕНО:**
- `compute_deal_score` — чиста детермінована функція без запису в БД;
- окрема функція зберігає результат у таблицю `deal_analyses`;
- зберігаються: дата/час, бал, категорія, hard-stop, компоненти, покриття, довіра, пояснення, версія формули, знімок вихідних даних;
- персональні дані продавців і телефони не записуються;
- F011 не читає таблицю `sellers`.

Таблиця `deal_analyses` — **міграція 5**. Міграції 1–4 не змінюються.

**ТЕХНІЧНА ДЕТАЛЬ — структура:**
- `id`, `offer_id` (FK на `offers`), `created_at`, `as_of`, `status`, `score`, `label`, `hard_stop`, `coverage_percent`, `confidence`, `components_json`, `reasons_json`, `formula_version`, `inputs_json`.
- Знімок `inputs_json` містить: `savings`, `market`, `condition`, `size_key`, `price_is_per`, `created_at` пропозиції, `duplicate_status`, `target_size_key`. Поля `raw_json`, `source_name`, `title_raw`, `source_url` не записуються.

## 6. Інтерфейс

**ТЕХНІЧНА ДЕТАЛЬ:**

`compute_deal_score(*, savings, market, offer, as_of, target_size_key=None) -> dict`
- `savings` — результат `calculate_savings` (F009) або `None`. `None` дозволено: компонент вигоди `missing`, причина `savings_not_provided`. `ValueError` лише для типу, відмінного від `dict` і `None`.
- `market` — результат `compute_market_stats` (F008), обов'язковий dict.
- `offer` — dict з полями `condition`, `size_key`, `price_is_per`, `created_at`, `duplicate_status`.
- `as_of` — `datetime` з часовою зоною.
- Якщо `savings` задано, а `savings["market_status"] != market["status"]` → `ValueError`.
- Некоректний тип або значення → `ValueError`. Відсутність даних `ValueError` не спричиняє.

Вихід:
- `status`: `scored` або `not_scored`;
- `score`: ціле 0–100 або `None`;
- `label`: `EXCELLENT_DEAL`, `GOOD_DEAL`, `FAIR`, `WEAK`, `REQUIRES_INSPECTION`, `AVOID`, `INSUFFICIENT_DATA`;
- `hard_stop`: `AVOID`, `REQUIRES_INSPECTION`, `WEAK` (retreaded) або `None`;
- `components`: список `{name, max_points, points, status, reason}`;
- `coverage_percent`: число 0–100, два знаки;
- `confidence`: `high`, `low` або `None`;
- `reasons`: список пояснень українською;
- `as_of`: ISO-рядок;
- `inputs`: знімок вхідних даних;
- `formula_version`: `deal-score-v1`.

`save_deal_analysis(conn, *, offer_id, result, created_at) -> int` — окрема функція, що записує результат і повертає `id`.

## 7. Тестування (Етап B)

`tests/test_deal_score.py` має покривати:
1. Вигода: `saving_percent` 0 → 0, 15 → 45, 20 → 45, −5 → 0, 7.5 → округлення HALF_UP.
2. Стан: `new` 25, `used_inspected` 18, `unknown` — компонент `missing`.
3. `retreaded` → `WEAK` при будь-якому балі, включно з високим; заборона `GOOD_DEAL` і `EXCELLENT_DEAL`.
4. `carcass_only` → `AVOID`.
5. `used_uninspected` → `REQUIRES_INSPECTION`.
6. Сумісність: `target_size_key` відсутній → `missing`; збіг → 15; не збіг → `AVOID`.
7. Ринок: 5+ → 15, `high`; 3–4 → 8, `low`; менше 3 → `missing`.
8. Пороги категорій: 84/85, 69/70, 49/50.
9. Покриття <70 → максимум 69; низька довіра → максимум 69; обидва → 69.
10. Hard-stop має пріоритет над числовим балом; `score` показується.
11. Відсутні компоненти нормалізуються, не нуль.
12. Немає компонентів → `INSUFFICIENT_DATA`, `score = None`.
13. `savings=None` → `savings_not_provided`, без `ValueError`; тип не `dict`/`None` → `ValueError`.
14. Невідповідність `market_status` → `ValueError`.
15. Детермінованість; вхідні словники не змінюються; `compute_deal_score` не звертається до БД.
16. `SUSPICIOUS` не з'являється.
17. Збереження: `save_deal_analysis` записує всі поля; `inputs_json` не містить `raw_json`, `source_name`, `title_raw`, `source_url`; FK на неіснуючий `offer_id` відхиляється.
18. Міграція 5 створює `deal_analyses`; повторний `init_db` її не застосовує повторно.
19. Усі тести F001–F010 проходять.

## 8. Файли (Етап B)

- `app/deal_score.py` — `compute_deal_score`, `save_deal_analysis`, константи.
- `app/db.py` — міграція 5 `create_deal_analyses` додається в кінець `MIGRATIONS`. Міграції 1–4 без змін.
- `tests/test_deal_score.py` — нові тести.
- `tests/test_offers.py` — один рядок: очікуваний результат `init_db` стає `[1, 2, 3, 4, 5]`. Поведінка не змінюється.
- Документація: `FUNCTION_REGISTER.md`, `TASK_REPORT.md`, `CHANGELOG.md`, `ROADMAP.md`, `DECISIONS.md`.

Не змінюються: `app/landed_cost.py`, `app/profit.py`, `app/market_stats.py`, `app/offers.py`, `app/search.py`, `app/settings.py`.

## 9. Поза межами F011

- F012 (база продавців) — окремий етап після F011.
- Компонент продавця — окремий план після F012.
- Ліквідність, швидкість продажу, SUSPICIOUS, UI, експорт, автоматичне рішення про купівлю.
- Режим з ПДВ.
- Залежності: жодних нових.
