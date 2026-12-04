# TASK PLAN — F011: оцінка вигідності угоди (`deal_score`)

Статус: **план оновлено рішеннями Q1–Q11 (Q8 потребує уточнення); код не реалізовано; реалізація лише після окремої команди (розділ 12). Код не написано, файли застосунку не змінені, F001–F010 не змінюються.**

Позначення: **ПРОПОЗИЦІЯ** — варіант, який не підтверджено користувачем; вага, поріг чи правило не є рішенням. Усі ваги і пороги нижче — стартові орієнтири зі специфікації §10.5 (`GT_TIRES_HUNTER_V1_SPEC.md`), які специфікація сама називає евристиками.

Режим: **тільки без ПДВ**, як у F009/F010. Конвертації валют немає.

Попередній план F010 збережено в історії git (коміт `a588921` та попередні).

## 1. Призначення і межі

**Призначення:** для одного кандидата (пропозиції з `offers`) з розрахунками F009/F010 і ринковою статистикою F008 повернути прозору, детерміновану оцінку 0–100, мітку, причини і рівень покриття даними.

**Входить у F011:**
- чиста функція `compute_deal_score`, без БД і без мережі;
- компоненти оцінки з поясненнями та статусом кожного компонента (`available` / `missing`);
- hard-stop правила, які мають пріоритет над балом;
- `formula_version`, `coverage`, `confidence`.

**Не входить у F011:**
- збереження в таблицю `deal_analyses` (специфікація §8 її описує) — окремо, пізніше (Q9=A);
- UI, веб-рівень, експорт;
- адаптери джерел, перевірка надійності продавця через зовнішні сервіси;
- виявлення шахрайства (`SUSPICIOUS`) — для цього немає даних у V1;
- автоматичне рішення про купівлю;
- нова логіка F008–F010: F011 лише споживає їхні результати.

## 2. Наявні дані (аудит F005–F010)

| Потреба | Джерело | Стан |
|---|---|---|
| Собівартість за одиницю і статус повноти | F009 `per_unit_minor`, `is_complete`, `unknown_costs` | ✅ є |
| Економія відносно ринку | F009 `calculate_savings`: `saving_percent`, `status`, `reason`, `confidence` | ✅ є (оцінка, медіана пропозицій) |
| Прибуток, ROI, маржа | F010 `profit_minor`, `roi_percent`, `margin_percent`, `sale_price_source` | ✅ є, але ціна за замовчуванням — медіана F008 (ризик циклічності, Q2) |
| Ринкова медіана, статус, довіра, розмір вибірки | F008 `median`, `status`, `confidence`, `sample_size` | ✅ є |
| Стан шини | `offers.condition` (`new`, `used_inspected`, `used_uninspected`, `retreaded`, `carcass_only`, `unknown`) | ✅ є |
| Відповідність розміру | `offers.size_key` | ✅ є; цільовий розмір користувача не зберігається |
| Індекси навантаження і швидкості | `offers.load_index`, `offers.speed_index` (F006) | ⚠️ зберігаються, але немає цільових вимог |
| Бренд, модель | `offers.brand_key`, `offers.model_key` | ✅ є |
| Кількість і одиниця ціни | `offers.quantity`, `offers.price_is_per` | ✅ є |
| Свіжість пропозиції | `offers.created_at` | ✅ є; `last_seen_at` відкладено (міграція 5) |
| Можливі дублікати | `offers.duplicate_status` | ✅ є |
| Надійність джерела | тільки `source_name` (текст) | ❌ немає рейтингу |
| Доставка і наявність (дні, статус) | тільки `delivery` як вартість у F009 | ❌ немає |
| Ліквідність і попит на перепродаж | немає історії продажів | ❌ немає |
| Результат перевірки б/в шин | тільки `condition` | ❌ немає звіту про огляд |
| Вимоги до шини (цільовий розмір, мінімальні індекси) | немає | ❌ потрібне рішення (Q3) |

Висновок: у V1 доступні компоненти «вигода за ціною», «стан і відповідність розміру» і «повнота й свіжість даних». Надійність продавця, доставка, ліквідність і перевірка потребують нових даних або явного рішення виключити їх.

## 3. Вхід і вихід

**ПРОПОЗИЦІЯ — сигнатура:**

`compute_deal_score(*, landed, savings, profit=None, market, offer, as_of, config=DEFAULT_CONFIG)`

- `landed` — словник результату `calculate_landed_cost` (F009). Використовуються ключі `per_unit_minor`, `is_complete`, `unknown_costs`, `currency` (розділ 3.1);
- `savings` — словник результату `calculate_savings` (F009) або `None`. Джерело компонента «вигода» (розділ 3.2);
- `profit` — словник результату `calculate_profit` (F010) або `None`. За замовчуванням не впливає на оцінку; використовується лише, якщо Q2 вибрано варіант Б;
- `market` — словник результату `compute_market_stats` (F008);
- `offer` — словник полів пропозиції: `condition`, `size_key`, `source_name`, `created_at`, `duplicate_status`, `quantity`, `price_is_per`, `target_size_key` (необов'язково, Q3);
- `as_of` — дата-час розрахунку (для свіжості; передається явно, без `now()`);
- `config` — ваги, пороги і `formula_version` (словник, за замовчуванням — константи модуля).

### 3.1 Контракти входів (перевірено за кодом)

- `calculate_landed_cost` (F009) повертає: `total_landed_minor`, `per_unit_minor`, `is_complete`, `unknown_costs` (список полів, або `[]`), `currency`, `formula_version`. Якщо `is_complete` = `False`, то `total_landed_minor` і `per_unit_minor` = `None`.
- `compute_market_stats` (F008) повертає: `status` (`insufficient_data` / `low_confidence` / `normal`), `confidence`, `sample_size`, `source_count`, `min`, `p25`, `median`, `p75`, `max`, `excluded`, `comparability`, `formula_version`. Поля діапазону (`min`, `p25`, `median`, `p75`, `max`) мають `None` за замовчуванням у `market_stats.py`.
- `calculate_profit` (F010) повертає: `status`, `profit_minor`, `roi_percent`, `margin_percent`, `sale_price_source`, `reason`, `formula_version`.

### 3.2 Контракт `savings` і його поведінка

`calculate_savings` (F009) повертає: `status` (`calculated` / `not_enough_data`), `saving_per_unit_minor`, `saving_percent` (число або `None`), `basis`, `market_status`, `confidence` (`low` / `normal` / `None`), `reason` (`None` / `incomplete_landed_cost` / `no_market_median` / `insufficient_market_data`).

Поведінка `compute_deal_score` (ПРОПОЗИЦІЯ):

- **`savings=None`** (не передано): компонент «вигода» має статус `missing` з причиною `savings_not_provided`, 0 балів у сумі. Це дозволений вхід: не `ValueError` і не hard-stop сам по собі.
- **`savings["status"] == "not_enough_data"`**: компонент «вигода» має статус `missing`, причина = `savings["reason"]`. Якщо причина `incomplete_landed_cost`, спрацьовує hard-stop `INSUFFICIENT_DATA` (через `landed`). Причини `no_market_median` і `insufficient_market_data` автоматично не блокують оцінку: компонент `missing`, а поведінка залежить від Q1 і Q2 (розділ 5.1). Це не `ValueError`.
- **`savings["status"] == "calculated"`**: компонент статус `available`, бал рахується з `saving_percent` (розділ 4). Якщо `savings["confidence"] == "low"`, діє обмеження довіри (Q7).
- **Узгодженість входів:** якщо `savings` задано, а `savings["market_status"] != market["status"]`, це `ValueError` (некоректна комбінація входів).
- **Некоректні значення:** лише тип `savings`, відмінний від `dict` і `None`, → `ValueError`; `status="calculated"` з `saving_percent` не числом → `ValueError`.
- `landed["is_complete"] == False` → hard-stop `INSUFFICIENT_DATA` незалежно від `savings`.

### 3.3 Вхід `profit` (використовується лише при Q2 = Б)

- `profit=None` (не передано) — дозволений вхід: компонент «вигода» `missing`, причина `profit_not_provided`. Не `ValueError`.
- Тип, відмінний від `dict` і `None`, → `ValueError`.
- Використовуються `status`, `reason`, `sale_price_source`, `profit_minor`, `margin_percent` (розділ 3.1).
- При Q2 = А `profit` ігнорується, навіть якщо передано.

**Вихід** (однакові ключі в усіх випадках):

| Ключ | Опис |
|---|---|
| `status` | `"scored"` або `"not_scored"` |
| `score` | ціле 0–100 або `None` |
| `label` | `EXCELLENT_DEAL`, `GOOD_DEAL`, `FAIR`, `WEAK`, `REQUIRES_INSPECTION`, `AVOID`, `INSUFFICIENT_DATA` |
| `hard_stop` | рядок-причина або `None` |
| `components` | список `{name, max_points, points, status, reason}` |
| `coverage_percent` | число 0–100, 2 знаки: частка максимальних балів, за якими є дані |
| `confidence` | `"high"`, `"low"` або `None` |
| `reasons` | список рядків українською для пояснення |
| `formula_version` | `"deal-score-v1"` |

## 4. Компоненти оцінки (ПРОПОЗИЦІЇ)

Спецификація §10.5 пропонує ваги 30 / 25 / 15 / 10 / 10 / 10. Нижче — що можна порахувати в V1. Усі ваги, бали, пороги і коефіцієнти в цьому розділі — технічні параметри: Q8 не визначено, тому вони потребують окремого обґрунтування і не є затвердженими рішеннями.

| Компонент | Макс. балів | Дані V1 | Статус V1 | Пропозиція |
|---|---|---|---|---|
| Вигода за ціною | 30 | `savings["saving_percent"]` (F009) | доступний, якщо `savings` має `status="calculated"` (Q2 = А) або `profit` валідний (Q2 = Б, розділ 5.1) | лінійно (технічний параметр): 0 балів при ≤ 0 %, 30 балів при ≥ 15 %, між ними пропорційно; округлення HALF_UP до цілого |
| Стан і відповідність | 25 | `condition`, `size_key` = цільовий | частково | технічні бали: `new` 25; `used_inspected` 15; `used_uninspected` 5; `retreaded`, `carcass_only`, `unknown` 0; якщо задано `target_size_key` і не збігається — hard-stop (розділ 5) |
| Надійність продавця | 15 | тільки назва | відсутній | Q6=A: у V1 не використовується |
| Доставка і наявність | 10 | немає | відсутній | Q6=A: у V1 не використовується |
| Ліквідність / попит | 10 | немає (proxy `sample_size` не використовується, Q6=A) | відсутній | Q6=A: у V1 не використовується |
| Повнота і свіжість даних | 10 | `is_complete`, `market.status`, `created_at` | доступний | 10 — усі ключові входи повні і `created_at` не старший за 30 днів від `as_of`; 5 — повні, але старші; 0 — є відсутні ключові входи |

**Обробка відсутніх компонентів (Q1=A, підтверджено):** для довідки варіанти:
- **А (підтверджено, Q1=A):** бал рахується з доступних компонентів і нормалізується до 100; `coverage_percent` показує частку покриття; мітка знижується (див. Q1).
- **Б:** відсутні компоненти = 0 балів. Просто, але занижує оцінку через брак даних, а не через погані умови.
- **В:** будь-яка відсутність ключового входу дає `INSUFFICIENT_DATA`, без бала.

## 5. Hard-stop правила (ПРОПОЗИЦІЇ; мають пріоритет над балом)

| Умова | Мітка | Джерело умови | Статус |
|---|---|---|---|
| Відомий технічний конфлікт (`size_key` ≠ `target_size_key`) | `AVOID` | `target_size_key` (необов'язковий вхід) | Q3=A: активний лише якщо `target_size_key` передано |
| Б/в без огляду (`used_uninspected`) | `REQUIRES_INSPECTION` | `condition` | Q4=A |
| `retreaded` або `carcass_only` | `carcass_only` → `AVOID`; `retreaded` → `WEAK` (без hard-stop) | `condition` | Q5=A |
| Відсутня ідентичність: `size_key` є `NULL` | `INSUFFICIENT_DATA` | `offers.size_key` | пропозиція |
| `price_is_per != "unit"` | `INSUFFICIENT_DATA` | `offers.price_is_per` | пропозиція (узгоджено з F009) |
| `landed["is_complete"]` = `False` | `INSUFFICIENT_DATA` | `landed` | пропозиція |
| `savings["reason"]` = `incomplete_landed_cost` | `INSUFFICIENT_DATA` (через `landed`) | `savings` | пропозиція (розділ 3.2) |
| `savings["reason"]` ∈ {`no_market_median`, `insufficient_market_data`} | компонент `missing`; `INSUFFICIENT_DATA` лише при Q1 = В (розділ 5.1) | `savings` | пропозиція (розділ 3.2) |
| F008 `status="insufficient_data"` або немає медіани | не блокує автоматично; див. розділ 5.1 | `market` | пропозиція (специфікація §10.2) |
| `duplicate_status="possible"` | без hard-stop; лише попередження в `reasons` | `offers.duplicate_status` | пропозиція |
| `SUSPICIOUS` (підозра на шахрайство) | не реалізується в V1 | — | немає даних |

Hard-stop завжди має пріоритет: якщо спрацював, `score` все одно обчислюється для прозорості, але `label` — hard-stop мітка. Якщо спрацювали кілька умов, порядок пріоритету: `AVOID` > `REQUIRES_INSPECTION` > `INSUFFICIENT_DATA`.

### 5.1 Відсутня медіана F008: різниця між варіантами Q2 (ПРОПОЗИЦІЇ)

Медіана F008 використовується по-різному залежно від джерела «вигоди», тому її відсутність не можна трактувати однаково.

| | Q2 = А (F009 `savings`) | Q2 = Б (F010 `profit`) |
|---|---|---|
| Де медіана є еталоном | у `calculate_savings`, як база економії | у `calculate_profit`, лише якщо ціна не задана вручну (`sale_price_source="market_median"`) |
| Що означає відсутня медіана | економії немає, бо немає еталона | немає, якщо ціна задана вручну: розрахунок прибутку валідний |
| Автоматичний `INSUFFICIENT_DATA` | ні; Q1 визначає (А або Б — `missing`, В — `INSUFFICIENT_DATA`) | ні, якщо `profit["status"]="calculated"` з `sale_price_source="manual"` |

**Правила Q2 = А (ПРОПОЗИЦІЯ):**
- `savings["reason"]` ∈ {`no_market_median`, `insufficient_market_data`} → компонент «вигода» `missing`. `INSUFFICIENT_DATA` лише при Q1 = В.
- Окремого hard-stop за статусом F008 немає: усе, що потрібно, передається через `savings`.
- Обмеження довіри (Q7) діють, бо оцінка використовує F008 через `savings`.
- `profit` ігнорується, навіть якщо передано.

**Правила Q2 = Б (ПРОПОЗИЦІЯ):**
- `profit["status"]="calculated"` і `sale_price_source="manual"` → вигода береться з `profit`. Ринкова медіана не потрібна, hard-stop через F008 не застосовується, обмеження Q7 за F008 не застосовуються.
- `profit["status"]="calculated"` і `sale_price_source="market_median"` → медіана була використана в `profit`; оцінка рахується, а обмеження Q7 застосовуються за `market`.
- `profit["reason"]="no_sale_price"` → компонент «вигода» `missing`, причина `no_sale_price`. Ціни немає ні вручну, ні з медіани, тому `INSUFFICIENT_DATA` (ПРОПОЗИЦІЯ, істотний вхід відсутній).
- `profit["reason"]="unknown_sale_costs"` → компонент `missing`, причина `unknown_sale_costs`; hard-stop немає.
- `profit["reason"]="incomplete_landed_cost"` → `INSUFFICIENT_DATA` через `landed`.
- `profit=None` → компонент `missing`, причина `profit_not_provided`; не `ValueError`.

**Різниця, яку не можна губити:** при Q2 = А відсутність медіани знімає єдине джерело вигоди, тому оцінка без неї неповна. При Q2 = Б ручна ціна продажу дає валідний прибуток без медіани, тож автоматично блокувати оцінку через відсутність медіани було б помилкою.

## 6. Пороги міток і довіра (ПРОПОЗИЦІЇ зі специфікації)

- Пороги (Q8=B; варіант потребує уточнення, значення — технічні параметри): `EXCELLENT_DEAL`: 85–100; `GOOD_DEAL`: 70–84; `FAIR`: 50–69; `WEAK`: 0–49.
- Межі включно: 84 → `GOOD_DEAL`, 85 → `EXCELLENT_DEAL`; 49 → `WEAK`, 50 → `FAIR`.
- **Обмеження довіри (Q7=A; числа 70 % і межі — технічні параметри, потребують обґрунтування):**
  - F008 `confidence="low"` (3–4 пропозиції): мітка не вище `FAIR`, `confidence="low"`.
  - F008 `normal` і `coverage_percent` ≥ 70: `confidence="high"`.
  - `coverage_percent` < 70: мітка не вище `GOOD_DEAL`, `confidence="low"`.
- Специфікація вимагає не видавати високу впевненість при слабкій вибірці або джерелі. Це покривають обмеження вище.

## 7. Формули і приклад (ПРОПОЗИЦІЇ)

Приклад (продовження F009/F010): собівартість за одиницю `142500`, медіана F008 `150000`, статус `normal`, `condition="used_inspected"`, `created_at` 5 днів тому, `target_size_key` не задано (Q3 — варіант «без вимог»), немає даних про продавця, доставку, ліквідність.

- Вигода: `savings = calculate_savings(per_unit_minor=142500, market_median_minor=150000, market_status="normal", offer_currency="UAH", market_currency="UAH")` дає `saving_percent` = 5.0 (F009: 7500 / 150000 × 100). Бал: 30 × 5 / 15 = 10.
- Стан: `used_inspected` → 15 з 25.
- Повнота і свіжість: повні дані, свіжість у межах 30 днів → 10 з 10.
- Доступні максимуми: 30 + 25 + 10 = 65. Відсутні: 15 + 10 + 10 = 35.

Варіант А (нормалізація до доступного): 35 / 65 × 100 = 53.85 → **54**; `coverage_percent` = 65.00; `FAIR`; через покриття < 70 мітка не вище `GOOD_DEAL` — тут `FAIR`, `confidence="low"`.

Варіант Б (відсутні = 0): 35 / 100 → **35**; `WEAK`.

Розбіжність між варіантами A і Б змінює мітку з `FAIR` на `WEAK`. Це головне рішення Q1.

**Округлення:** бали компонентів — HALF_UP до цілого; сума — ціле; нормалізація A: `ROUND_HALF_UP(points * 100 / available_max)` до цілого. `coverage_percent` — HALF_UP до 2 знаків. Без `float` у балах. Відсоток економії береться з F009 як є.

## 8. Валідація і граничні випадки

- `landed`, `profit`, `market`, `offer` — `dict` або `None` там, де дозволено; інші типи → `ValueError`.
- `as_of` — `datetime`; `created_at` — ISO-рядок або `datetime`; некоректний формат → `ValueError`.
- `condition` поза допустимим переліком → `ValueError`.
- `size_key`, `target_size_key` — рядок або `None`; інші типи → `ValueError`.
- `savings=None` — компонент «вигода» має статус `missing` (розділ 3.2); розрахунок не падає.
- `savings` — `dict` з ключами розділу 3.2 або `None` (дозволений вхід). `ValueError` — лише для типу, відмінного від `dict` і `None`.
- `profit=None` — не впливає на оцінку за замовчуванням.
- `market_status` / `status` поза відомими значеннями → `ValueError`.
- Відсутність даних (`None`, `not_enough_data`) **не є** `ValueError`; вона дає відповідний статус компонента або hard-stop (узгоджено з F010, рішення від 2026-12-04).
- `created_at` у майбутньому відносно `as_of` → `ValueError`.

## 9. Критерії приймання

1. Детермінованість: однакові входи → однаковий `score`, `label`, `components`.
2. Кожен компонент має `points`, `max_points`, `status`, `reason`; сума балів ≤ максимуму компонента.
3. `score` завжди в діапазоні 0–100 або `None`.
4. Hard-stop має пріоритет над балом у `label`; `score` при hard-stop все одно видно.
5. Відсутні дані не дають високих балів: компонент зі статусом `missing` має 0 балів у сумі та не має бути показаний як «добре».
6. Пороги: 84/85, 69/70, 49/50 дають правильні мітки.
7. Обмеження довіри: `low` при F008 `low_confidence`; мітка не вище `FAIR`.
8. `savings["saving_percent"]` береться як є з `calculate_savings`; F011 його не перераховує.
9. Функція не відкриває БД і не змінює `landed`, `profit`, `market`, `offer`.
10. `formula_version = "deal-score-v1"` у кожному результаті.
11. Усі існуючі тести F001–F010 проходять без змін.
12. Відсутня медіана F008 сама по собі не дає `INSUFFICIENT_DATA`, якщо вигода береться з валідного `profit` з ручною ціною (Q2 = Б).
13. Відсутня медіана при Q2 = А не блокує оцінку автоматично; поведінка повністю визначається Q1 і описана в розділі 5.1.

## 10. Перелік тестів (ПРОПОЗИЦІЯ, `tests/test_deal_score.py`)

Формули і компоненти:
1. Приклад із розділу 7, варіант А: `score=54`, `coverage_percent=65.00`, `FAIR`, `confidence="low"`.
2. Не застосовується при Q1=A (відсутні = 0 не використовується); замість нього тест 1 (нормалізація).
3. Вигода через `savings["saving_percent"]`: 0, 15, 20, −5 → бали 0, 30, 30, 0 (лінійна межа).
4. Стан: кожне значення `condition` → очікувані бали; `retreaded` → 0.
5. Округлення компонента вигоди: `saving_percent` 7.5 → 15 балів (HALF_UP).
6. Повнота і свіжість: 10, 5 (старше 30 днів), 0 (відсутній ключ).

Межі міток:
7. 84 → `GOOD_DEAL`; 85 → `EXCELLENT_DEAL`; 69 → `FAIR`; 70 → `GOOD_DEAL`; 49 → `WEAK`; 50 → `FAIR`.

Hard-stop:
8. `size_key` ≠ `target_size_key` → `AVOID`, `score` видно.
9. `used_uninspected` → `REQUIRES_INSPECTION`, не автоматична купівля.
10. `size_key=None` → `INSUFFICIENT_DATA`.
11. `price_is_per="set"` → `INSUFFICIENT_DATA`.
12. `savings["reason"]="incomplete_landed_cost"` → `INSUFFICIENT_DATA` (через `landed`).
13. Q2 = А: `savings["reason"]` ∈ {`no_market_median`, `insufficient_market_data`} → компонент «вигода» `missing`; `INSUFFICIENT_DATA` лише при Q1 = В.
14. Кілька hard-stop одночасно → пріоритет `AVOID` > `REQUIRES_INSPECTION` > `INSUFFICIENT_DATA`.
15. `possible` дубль → не hard-stop, є попередження в `reasons`.

Довіра і покриття:
16. F008 `low_confidence` → мітка не вище `FAIR`, `confidence="low"`.
17. `coverage_percent` < 70 → мітка не вище `GOOD_DEAL`.
18. F008 `normal`, покриття ≥ 70 → `confidence="high"`.

Валідація і контракт:
19. Неправильний тип `condition`, `size_key`, `as_of`, `created_at` → `ValueError`.
20. `created_at` у майбутньому → `ValueError`.
21. `savings=None` → компонент «вигода» `missing` з причиною `savings_not_provided`; розрахунок не падає.
22. Однакові входи → однаковий результат.
23. Однаковий набір ключів у `scored` і `not_scored`.
24. Функція не змінює вхідні словники (перевірка через копії).
25. Модуль не імпортує `sqlite3` і не відкриває БД.

Інтеграція:
26. Інтеграція: `calculate_landed_cost` (570000 total, 4 шт, `per_unit_minor` 142500) → `calculate_savings(per_unit_minor=142500, market_median_minor=150000, market_status="normal", offer_currency="UAH", market_currency="UAH")` → `compute_deal_score(landed=..., savings=..., market=..., ...)`; `saving_percent` = 5.0 береться з `savings`; мітка відповідає очікуваній. `market` — словник з `status="normal"` і `confidence`, що узгоджується з `savings["market_status"]`.
27. Q2 = А, `savings` = `not_enough_data` з `reason="insufficient_market_data"` → компонент `missing`; мітка `INSUFFICIENT_DATA` лише при Q1 = В.
28. Q2 = А, `savings` = `not_enough_data` з `reason="no_market_median"` → компонент «вигода» `missing`; мітка `INSUFFICIENT_DATA` лише при Q1 = В.
29. `savings` = `not_enough_data` з `reason="incomplete_landed_cost"` → мітка `INSUFFICIENT_DATA`.
30. `savings` = `calculated` з `confidence="low"` → мітка не вище `FAIR`, `confidence="low"`.
31. `savings["market_status"]` ≠ `market["status"]` → `ValueError`.
32. `savings` = `calculated` з `saving_percent=None` → `ValueError`.
33. `landed["is_complete"]` = `False` при `savings` = `calculated` → мітка `INSUFFICIENT_DATA` (hard-stop з `landed`).
34. Q2 = Б: `profit` = `calculated` з `sale_price_source="manual"`, `market` = `insufficient_data` без медіани → оцінка рахується; мітка НЕ `INSUFFICIENT_DATA` через медіану; обмеження Q7 за `market` не застосовуються.
35. Q2 = Б: `profit["reason"]="no_sale_price"` → компонент «вигода» `missing` з причиною `no_sale_price`; мітка `INSUFFICIENT_DATA` (ПРОПОЗИЦІЯ).
36. Q2 = Б: `profit["reason"]="unknown_sale_costs"` → компонент `missing`; hard-stop немає.
37. Q2 = Б: `profit=None` → компонент `missing` з причиною `profit_not_provided`; не `ValueError`.
38. Q2 = Б: `profit` типу, відмінного від `dict` і `None` (наприклад, рядок) → `ValueError`.
39. Q2 = А: `profit` передано з валідними значеннями → результат ідентичний `profit=None` (ігнорується).
40. Q2 = А: `savings["reason"]="no_market_median"` → компонент `missing`; при Q1 = В → `INSUFFICIENT_DATA`; при Q1 = А → нормалізація за доступними компонентами.
41. `savings` типу, відмінного від `dict` і `None` (наприклад, рядок) → `ValueError`; `savings=None` → компонент `missing`, `savings_not_provided`, не `ValueError`.

## 11. Ризики

- **Циклічність ціни.** F010 і F009 використовують медіану F008 як базову ціну або еталон. Оцінка «вигідності» може бути завищеною, бо і кандидат, і еталон рахуються з пропозицій. Обмеження: `confidence` і F009 `basis` завжди показуються.
- **Ваги без валідації.** Специфікація сама їх не підтверджує. Слід зберігати `formula_version` і робити ваги конфігом, не константами в логіці.
- **Хибна впевненість через нормалізацію.** Варіант А може піднімати мітку при великій частці відсутніх даних. Потрібні обмеження через `coverage_percent` (Q1).
- **Відсутні дані про продавця і доставку.** Ризик фальшивих «хороших» оцінок для пропозицій з невідомою надійністю. Тому такі компоненти у V1 лише позначаються відсутніми.
- **Розбіжність із специфікацією §10.3.** F009 порівнює ціну пропозиції, а не собівартість ринку (рішення затверджено раніше, `DECISIONS.md`). F011 успадковує це обмеження.

## 12. Питання, що потребують рішення користувача

Рішення користувача зафіксовано в заголовках Q1–Q11. Q8=B неоднозначне: у плані не було варіанта B, лише рекомендація. Тому Q8 потребує уточнення, а ваги і пороги не затверджені.

**Q1. Обробка відсутніх компонентів. Рішення: A (підтверджено).**
- А (рекомендовано): нормалізувати до доступних компонентів, показувати `coverage_percent`, обмежувати мітку при покритті < 70 %.
- Б: відсутні = 0 балів. Просто, але занижує оцінку через брак даних.
- В: будь-яка відсутність ключового входу = `INSUFFICIENT_DATA`.

**Q2. Джерело компонента «вигода». Рішення: A (підтверджено).**
- А (рекомендовано): F009 `saving_percent` (економія відносно медіани пропозицій, вже позначена як оцінка).
- Б: F010 `margin_percent`. Має циклічність, бо ціна продажу за замовчуванням — медіана F008. Якщо ціна задана вручну, відсутність медіани не блокує оцінку (розділ 5.1).
- Чи потрібне окреме «коефіцієнт знижки переговорів» з специфікації §10.4? Зараз його немає ні в F010, ні в F011.

**Q3. Цільові вимоги до шини. Рішення: A (підтверджено).**
- А (рекомендовано для V1): без цільових вимог; hard-stop на технічний конфлікт не працює, доки користувач не задасть `target_size_key`. Функція приймає `target_size_key` як необов'язковий вхід.
- Б: користувач задає цільовий розмір (`size_key`) для всіх розрахунків.
- В: повні вимоги (індекси навантаження і швидкості). Потребує нової структури даних.

**Q4. Б/в без огляду (`used_uninspected`). Рішення: A (підтверджено).**
- А (рекомендовано): `REQUIRES_INSPECTION` — не автоматична купівля, але й не відхилення.
- Б: `AVOID`.

**Q5. `retreaded` і `carcass_only`. Рішення: A (підтверджено).**
- А (рекомендовано): `retreaded` — `WEAK` з 0 балами за стан; `carcass_only` — `AVOID` (каркас без протектора).
- Б: обидва — `AVOID`.
- В: обидва — `WEAK`, без hard-stop.

**Q6. Компоненти без даних (надійність продавця, доставка, ліквідність). Рішення: A (підтверджено).** Пропозиція «proxy `sample_size`» не використовується; це рекомендація пункту Q6, яку варто підтвердити окремо.
- А (рекомендовано для V1): виключити з розрахунку, позначити `missing`, не давати балів; коли з'являться дані — окремий план.
- Б: ручне введення рейтингу джерела у `settings` (без міграції) — потрібне окреме рішення, бо це нові дані.
- Чи використовувати `sample_size` F008 як proxy ліквідності? (Рекомендовано ні: це ліквідність пропозицій, а не попит.)

**Q7. Обмеження довіри. Рішення: A (підтверджено: обмеження увімкнено).**
- Чи обмежувати мітку при `low_confidence` до `FAIR` і при покритті < 70 % до `GOOD_DEAL` (рекомендовано так)?

**Q8. Ваги і пороги. Рішення: B — ПОТРЕБУЄ УТОЧНЕННЯ.** У плані не визначено варіант B. Ваги і пороги не затверджено; вони є технічними параметрами.
- Чи прийняти стартові ваги і пороги зі специфікації §10.5 (рекомендовано для першої версії, з `formula_version`)?

**Q9. Збереження результатів. Рішення: A (підтверджено).**
- А (рекомендовано): F011 лише повертає результат; `deal_analyses` — окрема функція пізніше.
- Б: зберігати в `deal_analyses` уже в F011 — потрібна міграція 5, і це окреме рішення.

**Q10. Пропозиції без SUSPICIOUS. Рішення: A (підтверджено).**
- Підтвердити, що `SUSPICIOUS` не реалізується у V1, бо немає даних про шахрайство.

**Q11. Розбіжність F009 із специфікацією §10.3. Рішення: A (підтверджено).**
- Підтвердити, що F011 успадковує економію відносно медіани пропозицій, а не собівартості ринку (вже прийнято в F009).

## 13. Не змінюється

- Код F001–F010, включно з `app/profit.py` і `app/landed_cost.py`.
- Схема БД і міграції: немає.
- Залежності: немає нових.
