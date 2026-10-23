# Архитектура MVP

Документ описывает код общей версии. Клиент и сотрудник работают в одном React-приложении;
после входа сервер возвращает роль, по которой открывается нужный кабинет.
Сервер самостоятельно проверяет роль и владельца заявки на каждом защищённом маршруте.

## Компоненты и поток данных

```mermaid
flowchart LR
    Client[Клиент] --> UI[React: клиентский кабинет]
    Staff[Сотрудник] --> BankUI[React: очередь и карточка]
    UI --> Gateway[nginx: /api]
    BankUI --> Gateway
    Gateway --> API[FastAPI]
    API --> Auth[Bearer-токен и проверка роли]
    API --> Loan[Заявки и переходы статусов]
    API --> Review[Ручное решение сотрудника]
    Loan --> Adapter[ScorecardAdapter]
    Adapter --> Features[build_features]
    Features --> Score[Scorecard.score]
    Score --> Policy[DecisionEngine]
    Policy --> Loan
    Review --> Adapter
    CSV[Синтетические CSV по ИНН] --> Features
    CSV --> Cards[Карточка и обогащение]
    Cards --> API
    Catalog[products.csv] --> API
    Catalog --> Adapter
    Catalog --> Policy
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

FastAPI читает синтетические данные и каталог из `ml/data/synthetic`. Заявка содержит
текущие сумму и срок; адаптер строит признаки заново и вызывает сохранённую скоркарту.
Решение принимает отдельная политика с версиями автоматических и ручных правил.
Новые условия сотрудника пересчитываются с фактической ставкой предложения.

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
```

`applications` хранит исходные параметры, а окончательные условия находятся в
`application_evaluations.decision`. Пересчёт и ручное решение создают новую оценку.
`scoring_results` хранит последний скоринг, `application_info` — накопленные ответы
на дозапрос, `application_events` — историю статусов. `bank_reviews` содержит
сотрудника и внутренний комментарий со ссылкой на соответствующую оценку.

`owner_id` соответствует синтетическому логину. Пользователи и роли определены
в `backend/app/auth.py`, отдельной таблицы пользователей нет. `product_id` ссылается
на CSV-каталог, компания находится в CSV по строковому ИНН; это не внешние ключи БД.
Суммы в БД имеют точность `Numeric(16, 2)`, в JSON передаются десятичными строками.

## Границы прототипа

Внешние БКИ, ЕГРЮЛ и ФНС воспроизводятся чтением CSV. Документы подтверждаются
флагами включения подготовленных сведений; загрузки и проверки файлов нет.
Подписание и выдача имитируются, проверочный код показывается внутри интерфейса.
Реальные договоры и движения денег отсутствуют.

Демо-аккаунты используют общий пароль из окружения. Владение заявкой проверяется
по логину, при этом API допускает выбор любой компании из синтетики.
Запрет редактирования журналов через API не делает таблицы неизменяемыми на уровне СУБД.
SQLite предназначен для последовательной локальной демонстрации; конкуренция
решений проверяется PostgreSQL-сценарием в `scripts/smoke_docker.sh`.

Исходники: `backend/app/models.py`, `main.py`, `bank.py`, `scoring.py`, `decisions.py`,
`assistant.py`, `compose.yaml`, `frontend/nginx.conf`.
