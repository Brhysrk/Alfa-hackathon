# Архитектура MVP

Документ описывает код общей версии. Клиент и сотрудник работают в одном React-приложении;
после входа сервер возвращает роль, по которой открывается нужный кабинет.
Сервер самостоятельно проверяет роль и владельца заявки на каждом защищённом маршруте.

Решение построено как модульный монолит: один бэкенд, внутри которого этапы кредитного конвейера
разделены на модули. Для хакатона так проще запускать и проверять, а границы модулей совпадают с границами
будущих сервисов: источники данных стоят за портами, скоринг вызывается через тот же контракт.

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

В Docker браузер открывает один адрес frontend, а nginx передаёт `/api/...` в backend
без префикса. СУБД доступна только во внутренней сети Compose. При локальной разработке
Vite обращается прямо к API на порту 8000, а вместо PostgreSQL используется SQLite.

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

Сбой источника или модели возвращает заявку в `submitted` с `next_action: retry_check`; повтор берёт
уже полученные данные из снимка. Подробнее: [integrations.md](integrations.md), состояния: [application-states.md](application-states.md).
Скоринг и решение разделены: скоркарта оценивает риск, правила превращают его в исход и условия.
Новые условия сотрудника пересчитываются на том же снимке с фактической ставкой предложения.

Режим конвейера задаёт `PIPELINE_MODE`: `sync` выполняет этапы внутри запроса (тесты), `background`
отвечает сразу, а этапы идут в потоке сервера (Compose).

**Владение запуском** хранится в таблице `pipeline_runs` (заявка, `run_id`, экземпляр-владелец, время последнего признака
жизни, флаг повторного прохода), а не в памяти процесса. Запуск захватывается атомарно вместе с переводом заявки в
`submitted`; перед каждой записью он сверяет, что всё ещё владелец и что статус заявки в БД остаётся статусом обработки,
поэтому потерявший владение запуск ничего не пишет и уже выданная заявка не откатывается. Живой запуск другого
экземпляра перехватить нельзя, упавший (аренда `PIPELINE_LEASE_SECONDS` истекла) можно. Блокировки берутся в одном порядке:
сначала строка заявки, потом строка запуска (маршруты, `claim`, `_fence`, `recover`), поэтому писатели не блокируют друг друга
взаимно; `recover()` блокирует заявку и запуск и перечитывает статус и аренду под блокировкой, так что устаревший список
кандидатов не может откатить заявку, которую другой экземпляр уже довёл до выдачи. Если во время запуска пришли новые
данные (ответ на дозапрос), запуск делает ещё один проход. При старте приложения заявки без живого запуска помечаются
прерванными и ждут повтора. Общий бюджет этапа запроса источников — `PIPELINE_STAGE_TIMEOUT`: зависший источник
записывается как `timeout`, а попытки сохраняются по мере прихода ответов, поэтому ответ БКИ не теряется при сбое.

Ответ источника проверяется до того, как на него опирается решение (`integrations/validation.py`): ответ относится к
этой компании и этому согласию, числа конечны и неотрицательны, 12 месяцев оборотов — календарные месяцы перед датой
оценки, сводки сходятся с детализацией, статус ЕГРЮЛ не противоречит судам. Непригодный ответ получает статус `invalid`
и в снимок не попадает; уже сохранённый непригодный ответ отзывается (`invalidated`) и запрашивается заново.

Ассистент получает разрешённые факты одной заявки после проверки владельца.
Приватные комментарии сотрудника в эти факты не включаются. При пустой конфигурации
LLM, ошибке запроса или отклонённом ответе возвращается готовое пояснение.
Ассистент не изменяет заявку и не принимает кредитное решение.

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

`applications` хранит исходные параметры, а окончательные условия находятся в
`application_evaluations.decision`. Пересчёт и ручное решение создают новую оценку.
`scoring_results` хранит последний скоринг, `application_info` — накопленные ответы
на дозапрос, `application_events` — историю статусов. `bank_reviews` содержит
сотрудника и внутренний комментарий со ссылкой на соответствующую оценку.
`source_responses` хранит каждую попытку запроса к источнику; последний успешный ответ источника
образует снимок заявки. `pipeline_steps` — журнал этапов (`summary` видит клиент, `details` банк),
`consents` — согласия на запрос в БКИ с версией, текстом и его sha256 (по ним видно, на что согласился клиент),
`pipeline_runs` — кто сейчас ведёт заявку (строка живёт, пока идёт запуск).

`owner_id` соответствует синтетическому логину. Пользователи и роли определены
в `backend/app/auth.py`, отдельной таблицы пользователей нет. `product_id` ссылается
на CSV-каталог; это не внешний ключ БД. Суммы в БД имеют точность `Numeric(16, 2)`,
в JSON передаются десятичными строками. При старте `migrations.py` создаёт недостающие таблицы
и применяет шаги обновления существующих: сейчас добавляет текст и хеш согласия.
Версии шагов сохраняются в `schema_migrations`; отсутствие колонки, для которой нет
миграции, останавливает запуск. Перед обновлением стенда сохраняют резервную копию БД.

## Границы прототипа

Внешние БКИ, ЕГРЮЛ, ФНС и суды воспроизводятся моками на синтетических CSV с реальной формой
контрактов; интеграции с настоящими системами нет. Документы подтверждаются
флагами включения подготовленных сведений; загрузки и проверки файлов нет.
Подписание и выдача имитируются, проверочный код показывается внутри интерфейса.
Реальные договоры и движения денег отсутствуют.

Демо-аккаунты используют общий пароль из окружения. Компания клиента определяется логином
(досье банка), выбрать чужую компанию нельзя. Токен хранится в `sessionStorage` вкладки, в банке
вместо него использовался бы httpOnly-cookie. Запрет редактирования журналов через API не делает таблицы
неизменяемыми на уровне СУБД. Конвейер выполняется потоком внутри процесса сервера, а не очередью
сообщений (владение запуском при этом хранится в БД). SQLite предназначен для последовательной локальной демонстрации; конкуренция
решений проверяется PostgreSQL-сценарием в `scripts/smoke_docker.sh`.

Исходники: `backend/app/models.py`, `main.py`, `bank.py`, `integrations/`, `pipeline/`, `scoring.py`,
`decisions.py`, `offers.py`, `assistant.py`, `compose.yaml`, `frontend/nginx.conf`.
