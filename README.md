# Умный кредитный кабинет предпринимателя

**Публичный стенд: https://quick-plover-7453.a.tuna.free** (пароль демо-учёток выдаётся жюри отдельно; стенд работает, пока включён
компьютер команды; при первом заходе Tuna один раз показывает предупреждение, нажмите «продолжить»). Как он развёрнут: [docs/deploy.md](docs/deploy.md).

Прототип хакатона: клиентский кабинет и очередь сотрудника банка. Клиент выбирает продукт, подаёт заявку и видит решение
и следующее действие, сотрудник разбирает пограничные заявки. Данные синтетические; внешние системы, документы и подписание
имитируются, договора и перевода денег нет.

## Запуск (Docker)

Нужны Git, Python 3.12+ и Docker с Compose v2. Зависимости приложения ставятся внутри образов.

```sh
git clone https://github.com/Brhysrk/Alfa-hackathon.git
cd Alfa-hackathon
python3 scripts/init_env.py        # создаёт .env со случайными секретами, существующий файл не трогает
docker compose up --build --wait
```

На Windows вместо `python3` используйте `python` или `py`. Сайт: http://localhost:5173 (запросы `/api` проходят через nginx к backend), документация API: http://localhost:8000/docs.
Проверка: `http://localhost:5173/api/health` возвращает `status: ok`. Остановка: `docker compose down` (без `-v`, иначе удалится база).

Пароль всех учёток - значение `DEMO_PASSWORD` в `.env`. Логины перечислены на экране входа:

| Сценарий | Логин |
|---|---|
| Встречное предложение (10 млн; при 8 млн одобрение) | `demo01@alfa-demo.test` |
| Отказ по денежному потоку | `demo02@alfa-demo.test` |
| Дозапрос данных | `demo03@alfa-demo.test` |
| Отказ из-за просрочки | `demo04@alfa-demo.test` |
| Ручное рассмотрение | `demo06@alfa-demo.test`, `demo11@alfa-demo.test` |
| Сбой ФНС и повтор проверки | `demo08@alfa-demo.test` |
| Сотрудник банка | `manager01@alfa-demo.test` |

Шаги проверки обоих кабинетов: [docs/demo-guide.md](docs/demo-guide.md). Выкладка на сервер или через туннель: [docs/deploy.md](docs/deploy.md).

## Как это работает

Заявка проходит этапы «проверка, данные из источников, оценка риска, решение». Данные приходят из шести источников (досье клиента,
ЕГРЮЛ/ЕГРИП, ФНС, суды, обороты по счёту, БКИ; моки на синтетике из `ml/data/synthetic`), по ним строятся признаки и считает скоркарта,
решение принимают правила `backend/app/policies/demo.json`. Допустимый платёж - меньшая из двух величин: 40 % оборота и денежный
поток по счёту с запасом 1,2, за вычетом действующих платежей. Пороги - допущения демо. Подробности:
[политика решений](docs/decision-policy.md), [источники данных](docs/integrations.md), [архитектура](docs/architecture.md).

## Ассистент и LLM

В поставке LLM не включена: ассистент отвечает готовыми пояснениями по фактам заявки. Для подключения модели с открытыми весами
задайте в `.env` `LLM_BASE_URL`, `LLM_MODEL` и `LLM_API_KEY` (любой OpenAI-совместимый сервер, маршрут `/v1/chat/completions`;
из Docker локальную модель можно адресовать как `http://host.docker.internal:1234/v1`). На публичном стенде модель не подключена.
Статус подключения: `GET /assistant/status`. Выбранную модель, источник весов и лицензию укажите в
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Запуск без Docker

Нужны Python 3.12+ и Node.js 22.13+. Команды ниже для Linux и macOS; на Windows интерпретатор лежит в `.venv\Scripts\python.exe`.

```sh
python3 -m venv .venv && .venv/bin/python -m pip install -r backend/requirements-dev.txt
.venv/bin/python scripts/run_local.py          # API на :8000, база SQLite, создаёт .env при необходимости
cd frontend && npx --yes pnpm@11.25.0 install --frozen-lockfile
VITE_USE_MOCKS=false VITE_API_URL=http://localhost:8000 npx --yes pnpm@11.25.0 dev --port 5173 --strictPort
```

Без `VITE_USE_MOCKS=false` frontend работает на заглушках (пароль `demo`, решения имитируются, на экранах висит плашка). В Docker заглушек нет.

## Проверки

```sh
.venv/bin/python -m pytest -q                                   # backend
.venv/bin/python scripts/export_openapi.py --check              # схема API совпадает с кодом
.venv/bin/python scripts/export_postman.py --check
cd frontend && npx --yes pnpm@11.25.0 build && npx --yes pnpm@11.25.0 lint
API_URL=http://localhost:8000 DEMO_PASSWORD='<из .env>' .venv/bin/python scripts/smoke.py   # сквозной сценарий по HTTP
./scripts/smoke_docker.sh                                       # чистая база PostgreSQL, перезапуск, параллельные запросы
```

CI запускает те же проверки. Результаты прогонов и история работы: [docs/history](docs/history/README.md).

## Документация

| Документ | Содержимое |
|---|---|
| [demo-guide](docs/demo-guide.md) | Сценарий проверки для жюри |
| [architecture](docs/architecture.md) | Компоненты, таблицы, поток заявки |
| [application-states](docs/application-states.md) | Статусы, переходы, повторные действия |
| [decision-policy](docs/decision-policy.md) | Правила решения, лимит заёмщика, старые заявки |
| [integrations](docs/integrations.md) | Источники данных, проверки, сбои, настройки конвейера |
| [api-contract](docs/api-contract.md), [bank-api](docs/bank-api.md) | API клиента и сотрудника; [OpenAPI](docs/openapi.json), [Postman](docs/alfa-credit-cabinet.postman_collection.json) |
| [frontend](docs/frontend.md) | Экраны, режимы запуска, оформление |
| [model-limitations](docs/model-limitations.md) | Ограничения модели и синтетических данных |
| [deploy](docs/deploy.md) | Выкладка: Hugging Face, туннель Tuna, VPS |
| [ml/scoring](ml/scoring/README.md), [ml/reports](ml/reports) | Скоркарта, отчёты по качеству модели |
| [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES.md) | Зависимости и имитируемые интеграции |
| [docs/submission](docs/submission/README.md) | Материалы сдачи |

## Ограничения

Логин закреплён за одной компанией, ролей внутри компании (директор, бухгалтер) нет, пароль общий. Конвейер работает потоком внутри
процесса backend, без очереди сообщений. Согласие на запрос в БКИ - одна запись на заявку без срока и отзыва. Недостающие колонки
БД добавляет миграция при старте (`backend/app/migrations.py`), поэтому том PostgreSQL от прошлой версии обновляется без потери данных.
Остальные ограничения: [model-limitations](docs/model-limitations.md), [decision-policy](docs/decision-policy.md).
