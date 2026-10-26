# Умный кредитный кабинет предпринимателя

**Демонстрационный стенд:** https://quick-plover-7453.a.tuna.free. Пароль всех демо-учёток на стенде: `3a7cc727ac426458fa3b0c8d`. При первом открытии Tuna может показать предупреждение - нажмите «Продолжить». Устройство стенда описано в [инструкции развёртывания](docs/deploy.md).

Это прототип для хакатона. Предприниматель выбирает кредит, подаёт заявку и получает решение с пояснением и следующим действием. Сотрудник банка видит очередь и разбирает заявки, требующие ручной проверки.

Все компании и данные синтетические. Ответы внешних систем, получение документов, подписание и выдача имитируются: сервис не оформляет договор и не переводит деньги.

## Запуск через Docker

Нужны Git, Python 3.12+ (для `init_env.py`) и Docker с Compose v2. Зависимости приложения устанавливаются в контейнерах, для трёх контейнеров достаточно нескольких сотен МБ памяти. Модель ассистента необязательна, ей нужно около 7 ГБ.

```sh
git clone https://github.com/Brhysrk/Alfa-hackathon.git
cd Alfa-hackathon
python3 scripts/init_env.py
docker compose up --build --wait
```

На Windows используйте `python` или `py` вместо `python3`. Скрипт `init_env.py` создаёт `.env` со случайными секретами. Если файл уже есть, пропустите этот шаг: повторный запуск завершится с `FileExistsError`, но не изменит файл.

Сайт откроется на http://localhost:5173, Swagger - на http://localhost:8000/docs. Запрос `http://localhost:5173/api/health` должен вернуть `{"status":"ok","database":"ok"}`. Для остановки выполните `docker compose down`. Флаг `-v` удаляет базу, поэтому используйте его только для намеренного сброса демо.

Пароль всех учётных записей - `DEMO_PASSWORD` из корневого `.env` (на публичном стенде - `3a7cc727ac426458fa3b0c8d`). Логины есть на экране входа.

| Сценарий | Логин |
|---|---|
| Встречное предложение при 10 млн ₽; одобрение при 8 млн ₽ | `demo01@alfa-demo.test` |
| Отказ по денежному потоку | `demo02@alfa-demo.test` |
| Дозапрос документов | `demo03@alfa-demo.test` |
| Отказ из-за просрочки | `demo04@alfa-demo.test` |
| Ручное рассмотрение | `demo06@alfa-demo.test`, `demo11@alfa-demo.test` |
| Сбой ФНС и повтор проверки | `demo08@alfa-demo.test` |
| Кабинет сотрудника | `manager01@alfa-demo.test`, `manager02@alfa-demo.test` |

Пошаговые сценарии обоих кабинетов собраны в [demo-guide](docs/demo-guide.md). Выдача кредита расходует лимит клиента, поэтому повтор на той же базе может дать другой результат.

## Проверка за пять минут

1. Войдите как `demo01@alfa-demo.test`, откройте «Новый кредит», оформите кредит на оборотные средства на 8 000 000 ₽, дайте согласие и отправьте. Этапы пройдут сами, итог: «одобрено», платёж 417 003,20 ₽.
2. Нажмите «Принять и перейти к подписанию», введите код `1234`: статус «Кредит выдан». Обновите страницу, заявка сохранится.
3. Войдите как `demo06@alfa-demo.test` и отправьте типовую заявку: она уйдёт на ручное рассмотрение. Во второй вкладке откройте `manager01@alfa-demo.test`, вкладку «Ждут решения» и вынесите встречное предложение 100 000 ₽ на 12 месяцев под 26%. Клиент увидит новые условия без внутреннего комментария.
4. Проверьте остальные исходы: `demo03` (дозапрос данных), `demo08` (сбой ФНС и «Повторить проверку»), `demo02` и `demo04` (отказы).
5. Задайте ассистенту на экране заявки вопрос «Какой у меня платёж?».

Подробные шаги и ожидаемые суммы: [demo-guide](docs/demo-guide.md).

## Как принимается решение

Заявка проходит проверку условий, сбор данных, скоринг и применение кредитной политики. Шесть источников - досье клиента, ЕГРЮЛ/ЕГРИП, ФНС, суды, обороты по счёту и БКИ - реализованы моками на CSV из `ml/data/synthetic`.

Скоркарта оценивает риск, а правила из `backend/app/policies/demo.json` определяют исход и условия. Допустимый новый платёж равен меньшей из двух величин: 40% среднемесячных поступлений или чистый месячный поток по счёту, делённый на 1,2. Из обеих величин вычитаются платежи по БКИ и по уже принятым и выданным кредитам этого банка. Пороги выбраны для демо.

Расчёт и ограничения описаны в [политике решений](docs/decision-policy.md), работа с источниками - в [интеграциях](docs/integrations.md), модули и хранение данных - в [архитектуре](docs/architecture.md).

## Архитектура

```mermaid
flowchart LR
    Client[Клиент] --> Web[nginx и React]
    Staff[Сотрудник банка] --> Web
    Web -->|/api| API[FastAPI]
    API --> Pipe[Конвейер: проверка, данные, скоринг, решение]
    Pipe --> Src[Источники: досье, ЕГРЮЛ, ФНС, суды, АБС, БКИ]
    Pipe --> Score[Скоркарта и политика решений]
    API --> DB[(PostgreSQL)]
    API -.-> LLM[LM Studio, Qwen3.5-9B]
```

| Компонент | Где | Назначение |
|---|---|---|
| Интерфейс | `frontend/` | React 19, Vite, Tailwind; кабинет клиента и очередь сотрудника, маршруты через `#` |
| Шлюз | `frontend/nginx.conf` | Отдаёт сайт и передаёт `/api` в backend, один адрес для всего |
| API | `backend/app/main.py`, `bank.py` | FastAPI: клиентские и банковские маршруты, роли, права на заявку |
| Конвейер | `backend/app/pipeline/` | Этапы `checking`, `enrichment`, `scoring`, `decision`, повторы, снимок данных заявки |
| Источники | `backend/app/integrations/` | Шесть моков на синтетических CSV с контрактами и проверкой смысла ответов |
| Скоркарта | `ml/scoring/` | Балльная модель, PD, грейд, причины; не зависит от внешних библиотек |
| Политика | `backend/app/policies/demo.json`, `decisions.py` | Правила решения, допустимый платёж, лимит заёмщика |
| Ассистент | `backend/app/assistant.py` | Пояснения по фактам заявки, проверка вопроса и ответа, шаблон без модели |
| База | PostgreSQL 16 (SQLite без Docker) | Заявки, оценки, снимки источников, согласия, журнал этапов, миграции при старте |

Подробнее: [architecture](docs/architecture.md), модель данных и диаграммы состояний: [application-states](docs/application-states.md).

## Настройки

Значения хранятся в `.env` (шаблон: [.env.example](.env.example), `scripts/init_env.py` создаёт файл со случайными секретами).

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `DEMO_PASSWORD` | Пароль всех демо-учёток, от 12 символов | генерируется |
| `SECRET_KEY` | Ключ подписи токенов, от 32 символов | генерируется |
| `POSTGRES_PASSWORD` | Пароль базы в Compose | генерируется |
| `CORS_ORIGIN` | Адрес сайта для CORS | `http://localhost:5173` |
| `FRONTEND_PORT`, `API_PORT` | Порты на хосте | `5173`, `8000` |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | OpenAI-совместимый сервер модели ассистента; пусто - шаблонные ответы | пусто |
| `LLM_TIMEOUT`, `LLM_REASONING_EFFORT` | Таймаут запроса к модели и отключение рассуждений у моделей типа Qwen3.5 | `60`, `none` |
| `PIPELINE_MODE` | `background` - этапы идут в фоне, `sync` - внутри запроса (тесты) | `background` |
| `PIPELINE_ATTEMPTS`, `PIPELINE_BACKOFF_MS` | Попытки опроса источника за запуск и пауза между ними | `2`, `300` |
| `PIPELINE_LEASE_SECONDS`, `PIPELINE_STAGE_TIMEOUT` | Срок аренды запуска и бюджет этапа запроса источников | `120`, `30` |
| `MOCK_LATENCY_MS`, `MOCK_SCENARIOS_PATH` | Задержка ответа моков и файл со сбоями источников | `400`, пусто |

## Ассистент

На стенде ассистент работает на открытой модели **Qwen3.5-9B** (веса `lmstudio-community/Qwen3.5-9B-GGUF`, квантизация Q4_K_M, лицензия Apache-2.0). Модель запущена в LM Studio на компьютере команды, backend обращается к ней по OpenAI-совместимому API (`LLM_BASE_URL=http://host.docker.internal:1234/v1`, `LLM_MODEL=qwen3.5-9b`). Ключ `LLM_API_KEY` для LM Studio не нужен; для другого сервера задайте его в `.env`. Подробности о модели и лицензии: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md#языковая-модель), настройка стенда: [docs/deploy.md](docs/deploy.md#модель-ассистента).

Если модель недоступна или в `.env` не заданы `LLM_BASE_URL` и `LLM_MODEL` (так по умолчанию у нового клона), ассистент отвечает готовыми пояснениями по фактам заявки. Ассистент поясняет решение, но не меняет заявку. Режим показывает `GET /assistant/status`.

## Запуск без Docker

Нужны Python 3.12+ и Node.js 22.13+. Все команды выполняются из корня репозитория, если не указано иное.

Linux и macOS: в первом терминале запустите API:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt -c backend/requirements-tested.txt
.venv/bin/python scripts/run_local.py
```

Во втором терминале запустите интерфейс:

```sh
cd frontend
npx --yes pnpm@11.25.0 install --frozen-lockfile
VITE_USE_MOCKS=false VITE_API_URL=http://localhost:8000 npx --yes pnpm@11.25.0 dev --port 5173 --strictPort
```

Windows PowerShell: первый терминал:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt -c backend/requirements-tested.txt
.\.venv\Scripts\python.exe scripts/run_local.py
```

Второй терминал:

```powershell
cd frontend
npx --yes pnpm@11.25.0 install --frozen-lockfile
$env:VITE_USE_MOCKS = "false"
$env:VITE_API_URL = "http://localhost:8000"
npx --yes pnpm@11.25.0 dev --port 5173 --strictPort
```

API работает на порту 8000, локальная база - SQLite. `run_local.py` создаёт корневой `.env`, если его ещё нет, и читает настройки из него. Без `VITE_USE_MOCKS=false` режим разработки frontend использует локальные заглушки с паролем `demo`. Их можно узнать по плашке «Режим заглушек».

## Проверки

Команды ниже даны для Linux и macOS. На Windows замените `.venv/bin/python` на `.\.venv\Scripts\python.exe`; `smoke_docker.sh` запускайте в Bash с доступом к Docker.

```sh
.venv/bin/python -m pytest -q
.venv/bin/python scripts/export_openapi.py --check
.venv/bin/python scripts/export_postman.py --check
```

В каталоге `frontend`:

```sh
npx --yes pnpm@11.25.0 build
npx --yes pnpm@11.25.0 lint
```

Из корня репозитория, при запущенном API:

```sh
API_URL=http://localhost:8000 DEMO_PASSWORD='<из .env>' .venv/bin/python scripts/smoke.py
./scripts/smoke_docker.sh
```

`smoke.py` проходит основной сценарий по HTTP и создаёт демо-заявки. `smoke_docker.sh` проверяет чистую PostgreSQL, перезапуск и конкурентные запросы. Эти проверки также входят в CI. Состав тестов и проверок: [testing](docs/testing.md).

## Документация

| Документ | О чём |
|---|---|
| [demo-guide](docs/demo-guide.md) | Порядок демонстрации для жюри |
| [architecture](docs/architecture.md) | Компоненты, таблицы и поток заявки |
| [application-states](docs/application-states.md) | Статусы, переходы и повторные действия |
| [decision-policy](docs/decision-policy.md) | Правила решения и лимит клиента |
| [integrations](docs/integrations.md) | Источники данных, проверки ответов и обработка сбоев |
| [api-contract](docs/api-contract.md), [bank-api](docs/bank-api.md) | Клиентский и банковский API; [OpenAPI](docs/openapi.json), [Postman](docs/alfa-credit-cabinet.postman_collection.json) |
| [frontend](docs/frontend.md) | Экраны и режимы интерфейса |
| [testing](docs/testing.md) | Автоматические проверки и состав тестов |
| [product-rationale](docs/product-rationale.md) | Зачем нужна каждая функция и как проверить пользу |
| [model-limitations](docs/model-limitations.md) | Ограничения модели и синтетики |
| [deploy](docs/deploy.md) | Запуск стенда с туннелем Tuna и модель ассистента |
| [ml/scoring](ml/scoring/README.md), [ml/reports](ml/reports) | Скоркарта и отчёты по модели |
| [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES.md) | Зависимости и смоделированные интеграции |
| [docs/submission](docs/submission/README.md) | Материалы сдачи, закреплённые на отдельном коммите |

## Ограничения прототипа

У каждого логина одна компания; ролей директора и бухгалтера внутри компании нет. Пароль общий для демо-учёток. Конвейер выполняется в потоке backend без очереди сообщений. Согласие на запрос в БКИ хранится одной записью на заявку, без срока и отзыва.

Миграции при старте добавляют недостающие колонки (`backend/app/migrations.py`), сохраняя существующие данные. Перед обновлением стенда сделайте резервную копию базы. Остальные ограничения описаны в [model-limitations](docs/model-limitations.md) и [decision-policy](docs/decision-policy.md).
