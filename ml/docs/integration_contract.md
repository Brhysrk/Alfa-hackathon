# Контракт ML: от данных заявки до скора

Этот документ описывает исходный контракт функций ML. Интеграция API v0.5 уже выполнена через снимки ответов источников; её текущее устройство описано в [architecture.md](../../docs/architecture.md) и [integrations.md](../../docs/integrations.md). Раздел о временном адаптере ниже исторический.

Для Тима (бэкенд). Описывает, что подаётся на вход скоринга, как считаются признаки для **текущей** заявки,
что делать с пропусками и что получается на выходе. Всё проверено на текущем коде ветки `ml` (`features.build_features`,
`scorer.Scorecard`), код не менялся.

## 1. Как это устроено

```
заявка (ИНН, продукт, сумма, срок)
   + данные компании по ИНН: карточка · отчётность · БКИ · внешние проверки · обороты за 12 мес
   + статус документов: есть ли выписка, есть ли отчётность, заявленная выручка
        │
        ▼  features.build_features(tables)      ← один и тот же код для обучения и для заявки
10 признаков + флаги проверок
        │
        ▼  Scorecard.score(features)
{score, pd, grade, reasons[], points{}, model_version}
```

Общий расчёт признаков для обучения и для заявки важен: тогда не возникает расхождения между тем, на чём учили,
и тем, что считается в бою. Поэтому второй реализации без pandas **не делаем** (pandas нужно добавить в образ бэкенда).

## 2. Входные данные

`build_features(tables)` принимает словарь `pandas.DataFrame` с теми же колонками, что в `ml/data/synthetic/*.csv`
(ИНН читать как **строку**: бывают ведущие нули, например `0299900083`).

| Таблица | Ключевые поля | Откуда в продукте |
|---|---|---|
| `companies` | `inn, reg_date, legal_form, okved_section, employees, status` | мок ЕГРЮЛ/ЕГРИП |
| `financials` | `declared_revenue, net_margin, equity_ratio, current_ratio` | бухотчётность (только ООО) и анкета |
| `account_turnover_monthly` | `inn, month, credit_turnover, debit_turnover` (12 строк) | выписка по счёту |
| `bki_summary` | `thin_file, dpd30_count, dpd90_count, max_dpd, current_overdue, inquiries_30d, bki_monthly_payment, bki_total_balance` | мок БКИ |
| `external_checks` | `tax_debt_amount, has_tax_offence, arbitration_cases, in_liquidation, bankruptcy_case, director_disqualified, mass_address, account_suspended` | мок ФНС «Прозрачный бизнес» |
| `applications` (одна строка) | `application_id, inn, app_date, product_id, amount, term_m, requested_rate, new_payment, has_bank_statement, has_financial_statements` | текущая заявка |

Поля, которые **зависят от заявки** и должны пересчитываться при каждом изменении суммы или срока:

| Поле | Как считать |
|---|---|
| `new_payment` | аннуитет: `amount · r / (1 − (1+r)^−n)`, где `r = requested_rate / 12`, `n = term_m` |
| `requested_rate` | для скоринга: середина диапазона ставок продукта (`products.csv`). Итоговая ставка по грейду определяется после скоринга |
| `app_date` | дата заявки; от неё считается возраст бизнеса |
| `has_bank_statement`, `has_financial_statements` | по факту загруженных документов. Сейчас в мок-данных заданы заранее |
| `declared_revenue` | выручка, которую клиент указал в анкете (есть в `financials`) |

## 3. Десять признаков модели

| Признак | Формула | Когда пропуск (`None`) |
|---|---|---|
| `account_margin` | `1 − Σ debit / Σ credit` за 12 мес | нет выписки |
| `turnover_cv` | `std(credit) / mean(credit)` по 12 месяцам | нет выписки |
| `log_revenue_12m` | `ln(Σ credit за 12 мес)` | нет выписки |
| `tax_debt_amount` | недоимка по ФНС, руб | - |
| `dpd30_count` | число просрочек 30+ в БКИ | - (у тонкого файла 0) |
| `inquiries_30d` | запросов КИ за 30 дней | - |
| `business_age_years` | `(app_date − reg_date) / 365.25` | - |
| `arbitration_cases` | число арбитражных дел, где компания ответчик | - |
| `pti` | `(платежи по БКИ + new_payment) / (оборот за 12 мес / 12)`; если нет выписки, вместо оборота берётся `declared_revenue` | - |
| `equity_ratio` | `equity / total_assets` | в `financials` значение пустое (ИП или нет отчётности). Флаг `has_financial_statements` на этот признак **не влияет**: он маскирует только `net_margin`, а в модель этот признак не входит. Пустым должно быть само значение |

**Пропуски.** `None` или отсутствующий ключ скорер переводит в бин «нет данных», у которого свои баллы.
Эти баллы близки к средним по портфелю: например, отсутствие выписки даёт 32 из 60 баллов по `account_margin`.
**Значит, скоркарта сама не наказывает за отсутствие документов**, это должно ловиться правилами (запрос документов).
Передавать нужно все 10 ключей (так требует и адаптер Тима).

**Выход** (`Scorecard.score(features)`): `score` (целое), `pd` (доля 0–1, не проценты), `grade` (A–G), `grade_name`,
`reasons[]` (до 3, каждый: `feature, text, detail, points_below_avg`), `points{}` (баллы по каждому признаку, для экрана
объяснения), `model_version`.

## 4. Пример: признаки и скор для текущей заявки

Работает на существующем коде (проверено), код в репозиторий не добавлялся. Нужна папка `ml/scoring` в `sys.path`.

```python
import sys; sys.path.insert(0, "ml/scoring")
import pandas as pd
from features import load_tables, build_features
from scorer import Scorecard

T = load_tables()                       # один раз при старте; в сервисе вместо CSV будут запросы к базе/мокам
sc = Scorecard.load()
NAMES = [f["name"] for f in sc.features]

def annuity(amount, rate, n):
    r = rate / 12
    return amount * r / (1 - (1 + r) ** (-n))

def features_for_application(inn, product_id, amount, term_m, rate, app_date,
                             has_bank_statement=True, has_financial_statements=True):
    # берём только строки этой компании, иначе обороты считаются по всей таблице
    sub = {k: v[v.inn == inn] for k, v in T.items() if k != "applications"}
    sub["applications"] = pd.DataFrame([{
        "application_id": "NEW", "inn": inn, "applicant_inn_input": inn, "app_date": app_date,
        "product_id": product_id, "amount": amount, "term_m": term_m, "purpose": "-",
        "requested_rate": rate, "new_payment": round(annuity(amount, rate, term_m), -2),
        "has_bank_statement": has_bank_statement, "has_financial_statements": has_financial_statements,
        "greedy_request": False, "is_demo": False}])
    return build_features(sub).iloc[0]       # 10 признаков + флаги стоп-факторов

row = features_for_application("1699900019", "OBOR", 10_000_000, 24, 0.225, "2026-10-19")
result = sc.score({n: (None if pd.isna(row[n]) else float(row[n])) for n in NAMES})
# -> score 648, grade A, pd 0.0038
```

## 5. Что проверено

**Одинаковый результат при обучении и для заявки.** 212 заявок (12 демо-персонажей + 200 случайных), 10 признаков у каждой:
расхождений нет, кроме `pti` в 6 случаях на 4-м знаке (разница 1e-5…5e-5). Причина в данных, а не в функции: генератор
сохранил `requested_rate` округлённым до 4 знаков, а `new_payment` посчитал по неокруглённой ставке. Скор от этого не меняется.

**Реакция на сумму и срок** (проверено пересчётом признаков):

| Персонаж | Сумма / срок | `pti` | `loan_to_revenue` | Скор / грейд |
|---|---|---|---|---|
| ideal (выручка 180 млн) | 5 млн / 24 | 0.043 | 0.026 | 652 A |
| | 10 млн / 24 (исходно) | 0.060 | 0.053 | 648 A |
| | 20 млн / 24 | 0.093 | 0.106 | 648 A |
| | 10 млн / 48 | 0.047 | 0.053 | 652 A |
| greedy (оборот ~12 млн) | 7.5 млн / 12 | 0.713 | 0.595 | 610 C |
| | 15 млн / 12 (исходно) | 1.383 | 1.190 | 605 C |
| | 30 млн / 12 | 2.724 | 2.381 | 605 C |
| | 15 млн / 24 | 0.788 | 1.190 | 610 C |

**Важный вывод: скоркарта почти не реагирует на сумму и срок.** `loan_to_revenue` в модель не вошёл, а `pti` быстро
упирается в верхний бин (> 1.3). Клиент, просящий вдвое больше, получает тот же скор. Поэтому ограничение суммы
(«просит слишком много → контрпредложение») должно задаваться **отдельным слоем лимита**, а не скором.
Подробнее: [decision-policy.md](../../docs/decision-policy.md).

## 6. Временный снимок признаков (`feature_snapshots.json`)

Для первого сквозного сценария можно подключить фиксированные демо-заявки через снимок, как описано в [architecture.md](../../docs/architecture.md). Это делается теми же вызовами, что в п. 4, для 12 персонажей, но отдельный скрипт `make_snapshots.py` в репозиторий
не добавлен. Если нужен, его можно получить из функции выше за 15 строк (запись `{inn, product_id, amount, term_months, features}`).

**Ограничения снимка:**
- работает только для **точно** тех же ИНН, продукта, суммы и срока; любая правка заявки в интерфейсе даёт 503;
- не отражает изменение суммы и срока, то есть «контрпредложение» через снимок не проверить;
- признаки зафиксированы на дату данных, не обновляются;
- ID продуктов нужно сопоставить: `OBOR→working_capital`, `INV→investment`, `OVD→overdraft`, `EXP→express` (предложение,
  нужно согласовать, в `products.csv` другие ID, ставок и лимитов у бэкенда пока нет).

Для всего остального нужен динамический расчёт из п. 4.

## 7. Открытые вопросы к бэкенду

1. Какие таблицы бэкенд готов хранить (карточка, отчётность, БКИ-итоги, внешние проверки, обороты по месяцам), чтобы собирать вход для `build_features`.
2. Откуда берутся `has_bank_statement` и `has_financial_statements` (из загрузки документов или из мок-данных).
3. Сопоставление ID продуктов и источник ставок и лимитов (`products.csv`).
4. Какую дату считать `app_date` для демо: дату данных в моках (стабильный результат) или текущую (возраст бизнеса дрейфует).
5. Хранить ли `points{}` и `reasons[]` целиком (аудит) и версию модели при каждом решении.
