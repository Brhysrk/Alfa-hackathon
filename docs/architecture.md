# Архитектура MVP

Клиент и сотрудник работают в одном React-приложении: после входа сервер возвращает роль, по ней открывается нужный
кабинет. Роль и владельца заявки сервер проверяет на каждом защищённом маршруте.

Backend собран как модульный монолит. Источники данных, расчёт признаков, скоринг и правила решения разделены по модулям.
Приложение запускается одним процессом; при необходимости отдельные части можно вынести в сервисы, сохранив их контракты.

## Компоненты и поток данных

```mermaid
flowchart LR
    Client[Клиент] --> UI[React: клиентский кабинет]
    Staff[Сотрудник] --> BankUI[React: очередь и карточка]
    UI --> Gateway[nginx: /api]
    BankUI --> Gateway
    Gateway --> API[FastAPI: маршруты и роли]
    API --> Loan[Заявки и переходы статусов]
    API --> Review[Ручное решение сотрудника]
    Loan --> Pipe[Конвейер: проверка, данные, скоринг, решение]
    Pipe --> Ports[Порты источников]
    Ports --> CRM[crm]
    Ports --> EGRUL[egrul]
    Ports --> FNS[fns]
    Ports --> Courts[courts]
    Ports --> ABS[abs_turnover]
    Ports --> BKI[bki, по согласию]
    CRM & EGRUL & FNS & Courts & ABS & BKI --> Mock[(Моки: синтетические CSV)]
    Pipe --> Snap[(Снимок: source_responses)]
    Snap --> Feat[feature_input: ответы в таблицы признаков]
    Feat --> Score[build_features и Scorecard.score]
    Score --> Policy[DecisionEngine]
    Policy --> Loan
    Review --> Snap
    Snap --> Card[Карточка сотрудника]
    Loan --> DB[(PostgreSQL)]
    Review --> DB
    Loan --> Assistant[Факты текущей заявки]
    Assistant --> Guard[Проверки вопроса и ответа]
    Guard --> LLM[Опциональный LLM API]
    Guard --> Template[Готовое пояснение при недоступной модели]
```

В Docker браузер открывает один адрес, nginx передаёт `/api/...` в backend без префикса, PostgreSQL доступен только во
внутренней сети Compose. Без Docker Vite обращается к API на порту 8000, база - SQLite.

### Модули бэкенда

| Модуль | Назначение |
|---|---|
| `main.py` | Маршруты клиента, `GET /me`, `GET /me/offers`, права, представление заявки |
| `bank.py` | Очередь, карточка (из снимка, журнала и согласий), ручное решение |
| `migrations.py` | Схемные миграции при старте (недостающие колонки существующих таблиц), проверка схемы, таблица `schema_migrations` |
| `statuses.py` | Единый перечень статусов, `next_action`, статусы обработки и продолжения; по нему сверяются API, очередь, конвейер и ассистент |
| `integrations/` | Контракты ответов, порты и моки шести источников, сценарии сбоев |
| `integrations/validation.py` | Проверка смысла ответов: тот же ИНН и согласие, календарное окно, согласованность полей и источников |
| `pipeline/runner.py` | Этапы `checking → enrichment → scoring → decision`, повторы, владение запуском в БД, восстановление после перезапуска |
| `pipeline/snapshot.py` | Снимок данных заявки и история попыток запросов |
| `pipeline/feature_input.py` | Ответы источников → таблицы для `ml/scoring/features.build_features` |
| `scoring.py` | Адаптер скоркарты: признаки заявки по снимку, вызов обученной модели |
| `decisions.py`, `policies/demo.json` | Правила решения поверх скоринга: стоп-факторы, грейды, применимость модели, контрпредложение ([decision-policy.md](decision-policy.md)) |
| `capacity.py` | Допустимый платёж: доля оборота и покрытие денежным потоком, обязательства |
| `portfolio.py` | Собственные принятые и выданные кредиты заёмщика, блокировка заёмщика при принятии |
| `offers.py` | Предварительный лимит по оборотам и потоку |
| `assistant.py` | Ассистент по фактам одной заявки с защитой от утечек |

## Поток заявки

Компания клиента определяется входом: при создании заявки досье банка (`crm`) даёт ИНН, название, анкету и
документы, ответ сохраняется в снимок. При отправке клиент соглашается на запрос в бюро кредитных историй
(`consents`), после чего конвейер идёт по этапам; каждый этап пишет статус заявки и запись журнала
(`pipeline_steps`):

1. `checking`: условия заявки соответствуют продукту, согласие есть.
2. `enrichment`: недостающие источники опрашиваются параллельно с повторами, каждая попытка пишется в `source_responses`.
3. `scoring`: признаки собираются по снимку, скоркарта считает балл, PD и грейд.
4. `decision`: политика выбирает исход и условия, оценка и решение сохраняются одной транзакцией.

Сбой источника или модели возвращает заявку в `submitted` с `next_action: retry_check`; повтор берёт уже полученные данные
из снимка. Подробнее: [integrations.md](integrations.md), [application-states.md](application-states.md). Скоркарта оценивает
риск, правила превращают его в исход и условия. Новые условия сотрудника пересчитываются на том же снимке.

`PIPELINE_MODE=sync` выполняет этапы внутри запроса (тесты), `background` отвечает сразу, этапы идут в потоке сервера (Compose).

Таблица `pipeline_runs` хранит текущий запуск: заявку, `run_id`, владельца, время последнего обновления аренды и флаг
повторного прохода. Это позволяет согласовать работу нескольких экземпляров backend:

- запуск захватывается атомарно вместе с переводом заявки в `submitted`; перед каждой записью он сверяет, что всё ещё
  владелец и что заявка в статусе обработки, поэтому потерявший владение запуск ничего не пишет, а выданная заявка не откатывается;
- запуск с действующей арендой другого экземпляра перехватить нельзя; после истечения `PIPELINE_LEASE_SECONDS` его можно восстановить;
- блокировки берутся в одном порядке: строка заявки, затем строка запуска; `recover()` перечитывает статус и аренду под блокировкой;
- ответ на дозапрос, пришедший во время запуска, даёт ещё один проход; при старте незавершённые заявки без действующего запуска помечаются
  прерванными и ждут повтора;
- бюджет этапа запроса источников - `PIPELINE_STAGE_TIMEOUT`: зависший источник пишется как `timeout`, полученные ответы
  (в том числе БКИ) сохраняются по мере прихода.

Ответ источника проверяется до того, как на него опирается решение (`integrations/validation.py`): та же компания и согласие,
конечные неотрицательные числа, 12 календарных месяцев оборотов перед датой оценки, сводки сходятся с детализацией, статус
ЕГРЮЛ не противоречит судам. Непригодный ответ получает статус `invalid` и в снимок не попадает; сохранённый ранее
отзывается (`invalidated`) и запрашивается заново.

Ассистент получает разрешённые факты одной заявки после проверки владельца, без приватных комментариев сотрудника. Без
настроенной LLM, при ошибке запроса или отклонённом ответе возвращается готовое пояснение. Заявку он не изменяет и решение не принимает.

## Модель данных

```mermaid
erDiagram
    applications ||--o{ application_events : events
    applications ||--o| scoring_results : latest_score
    applications ||--o| application_info : answers
    applications ||--o{ application_evaluations : evaluations
    applications ||--o{ bank_reviews : reviews
    applications ||--o{ source_responses : source_attempts
    applications ||--o{ pipeline_steps : pipeline_log
    applications ||--o{ consents : consents
    applications ||--o| pipeline_runs : active_run
    schema_migrations {
        string version PK
        datetime applied_at
    }
    application_evaluations ||--o| bank_reviews : reviewed_evaluation

    applications {
        string id PK
        string owner_id
        string inn
        string product_id
        decimal amount
        int term_months
        string purpose
        string status
        datetime created_at
    }
    application_events {
        string id PK
        string application_id FK
        string status
        datetime created_at
    }
    scoring_results {
        string application_id PK, FK
        json features
        json result
        datetime created_at
    }
    application_info {
        string application_id PK, FK
        json data
    }
    application_evaluations {
        int id PK
        string application_id FK
        json features
        json result
        json decision
        json provided_info
        datetime created_at
    }
    bank_reviews {
        int id PK
        string application_id FK
        int evaluation_id FK, UK
        string employee_id
        string comment
        string outcome
        datetime created_at
    }
    source_responses {
        int id PK
        string application_id FK
        string source
        int attempt
        string status
        json request
        json response
        string error
        int duration_ms
        datetime requested_at
    }
    pipeline_steps {
        int id PK
        string application_id FK
        string run_id
        string step
        string status
        json summary
        json details
        datetime started_at
        datetime finished_at
    }
    consents {
        string id PK
        string application_id FK
        string owner_id
        string kind
        string text_version
        string text
        string text_sha256
        datetime given_at
    }
    pipeline_runs {
        string application_id PK, FK
        string run_id
        string owner
        datetime heartbeat_at
        bool rerun
    }
```

- `applications` - исходные параметры; окончательные условия лежат в `application_evaluations.decision`, пересчёт и ручное решение создают новую оценку.
- `scoring_results` - последний скоринг, `application_info` - накопленные ответы на дозапрос, `application_events` - история статусов.
- `bank_reviews` - сотрудник и внутренний комментарий со ссылкой на оценку.
- `source_responses` - каждая попытка запроса к источнику; последний успешный ответ источника образует снимок заявки.
- `pipeline_steps` - журнал этапов (`summary` видит клиент, `details` банк).
- `consents` - согласия на запрос в БКИ: версия, текст и его sha256.
- `pipeline_runs` - кто сейчас ведёт заявку (строка живёт, пока идёт запуск).

`owner_id` - синтетический логин; пользователи и роли заданы в `backend/app/auth.py`, таблицы пользователей нет. `product_id`
ссылается на CSV-каталог, не на внешний ключ. Сумма заявки в БД имеет тип `Numeric(16, 2)`; в ответе API `amount` передаётся десятичной строкой.
Условия предложения хранятся в JSON решения, где денежные суммы также записаны строками. При старте `migrations.py`
создаёт недостающие таблицы и применяет шаги обновления существующих (сейчас добавляет текст и хеш согласия); версии шагов
лежат в `schema_migrations`, колонка без миграции останавливает запуск. Перед обновлением стенда нужна копия БД.

## Границы прототипа

- БКИ, ЕГРЮЛ, ФНС и суды - моки на синтетических CSV. Их внутренние контракты моделируют нужные поля источников, но не заявлены как совместимые с конкретным внешним API.
- Документы подтверждаются флагами, файлы не загружаются и не проверяются.
- Подписание и выдача имитируются, проверочный код показан в интерфейсе, договоров и денег нет.
- Учётные записи синтетические, пароль общий и задан в окружении, компания закреплена за логином. Токен хранится в `sessionStorage`. Для реального применения потребуется отдельная схема аутентификации и управления сессиями.
- API не позволяет редактировать журнал. Администратор БД может изменить записи: отдельной защиты от таких изменений нет.
- Конвейер работает потоком внутри процесса, не очередью сообщений (владение запуском хранится в БД).
- SQLite подходит для последовательной демонстрации; конкуренция решений проверяется на PostgreSQL в `scripts/smoke_docker.sh`.

Исходники: `backend/app/models.py`, `main.py`, `bank.py`, `integrations/`, `pipeline/`, `scoring.py`,
`decisions.py`, `offers.py`, `assistant.py`, `compose.yaml`, `frontend/nginx.conf`.
