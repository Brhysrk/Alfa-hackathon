# Умный кредитный кабинет предпринимателя

**Демонстрационный стенд:** https://quick-plover-7453.a.tuna.free. Пароль всех демо-учёток на стенде: `3a7cc727ac426458fa3b0c8d`. Стенд доступен, пока работает компьютер команды. При первом открытии Tuna может показать предупреждение - нажмите «Продолжить». Устройство стенда описано в [инструкции развёртывания](docs/deploy.md).

Это прототип для хакатона. Предприниматель выбирает кредит, подаёт заявку и получает решение с пояснением и следующим действием. Сотрудник банка видит очередь и разбирает заявки, требующие ручной проверки.

Все компании и данные синтетические. Ответы внешних систем, получение документов, подписание и выдача имитируются: сервис не оформляет договор и не переводит деньги.

## Запуск через Docker

Нужны Git, Python 3.12+ и Docker с Compose v2. Зависимости приложения устанавливаются в контейнерах.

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

## Как принимается решение

Заявка проходит проверку условий, сбор данных, скоринг и применение кредитной политики. Шесть источников - досье клиента, ЕГРЮЛ/ЕГРИП, ФНС, суды, обороты по счёту и БКИ - реализованы моками на CSV из `ml/data/synthetic`.

Скоркарта оценивает риск, а правила из `backend/app/policies/demo.json` определяют исход и условия. Допустимый новый платёж равен меньшей из двух величин: 40% среднемесячных поступлений или чистый месячный поток по счёту, делённый на 1,2. Из обеих величин вычитаются платежи по БКИ и по уже принятым и выданным кредитам этого банка. Пороги выбраны для демо.

Расчёт и ограничения описаны в [политике решений](docs/decision-policy.md), работа с источниками - в [интеграциях](docs/integrations.md), модули и хранение данных - в [архитектуре](docs/architecture.md).

## Ассистент

На стенде ассистент работает на открытой модели **Qwen3.5-9B** (веса `lmstudio-community/Qwen3.5-9B-GGUF`, квантизация Q4_K_M, лицензия Apache-2.0). Модель запущена в LM Studio на компьютере команды, backend обращается к ней по OpenAI-совместимому API (`LLM_BASE_URL=http://host.docker.internal:1234/v1`, `LLM_MODEL=qwen3.5-9b`). Ключ `LLM_API_KEY` для LM Studio не нужен; для другого сервера задайте его в `.env`. Подробности о модели и лицензии: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md#языковая-модель), настройка стенда: [docs/deploy.md](docs/deploy.md#модель-ассистента).

Если модель недоступна или в `.env` не заданы `LLM_BASE_URL` и `LLM_MODEL` (так по умолчанию у нового клона), ассистент отвечает готовыми пояснениями по фактам заявки. Ассистент поясняет решение, но не меняет заявку. Режим показывает `GET /assistant/status`.

## Запуск без Docker

Нужны Python 3.12+ и Node.js 22.13+. Все команды выполняются из корня репозитория, если не указано иное.

Linux и macOS: в первом терминале запустите API:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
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
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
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

`smoke.py` проходит основной сценарий по HTTP и создаёт демо-заявки. `smoke_docker.sh` проверяет чистую PostgreSQL, перезапуск и конкурентные запросы. Эти проверки также входят в CI. Записи о выполненных прогонах хранятся в [docs/history](docs/history/README.md).

## Документация

| Документ | О чём |
|---|---|
| [demo-guide](docs/demo-guide.md) | Порядок демонстрации для жюри |
| [architecture](docs/architecture.md) | Компоненты, таблицы и поток заявки |
| [application-states](docs/application-states.md) | Статусы, переходы и повторные действия |
| [decision-policy](docs/decision-policy.md) | Правила решения, лимит клиента и старые заявки |
| [integrations](docs/integrations.md) | Источники данных, проверки ответов и обработка сбоев |
| [api-contract](docs/api-contract.md), [bank-api](docs/bank-api.md) | Клиентский и банковский API; [OpenAPI](docs/openapi.json), [Postman](docs/alfa-credit-cabinet.postman_collection.json) |
| [frontend](docs/frontend.md) | Экраны и режимы интерфейса |
| [product-rationale](docs/product-rationale.md) | Зачем нужна каждая функция и как проверить пользу |
| [model-limitations](docs/model-limitations.md) | Ограничения модели и синтетики |
| [deploy](docs/deploy.md) | Запуск стенда с туннелем Tuna и модель ассистента |
| [ml/scoring](ml/scoring/README.md), [ml/reports](ml/reports) | Скоркарта и отчёты по модели |
| [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES.md) | Зависимости и смоделированные интеграции |
| [docs/submission](docs/submission/README.md) | Материалы сдачи, закреплённые на отдельном коммите |

## Ограничения прототипа

У каждого логина одна компания; ролей директора и бухгалтера внутри компании нет. Пароль общий для демо-учёток. Конвейер выполняется в потоке backend без очереди сообщений. Согласие на запрос в БКИ хранится одной записью на заявку, без срока и отзыва.

Миграции при старте добавляют недостающие колонки (`backend/app/migrations.py`), сохраняя существующие данные. Перед обновлением стенда сделайте резервную копию базы. Остальные ограничения описаны в [model-limitations](docs/model-limitations.md) и [decision-policy](docs/decision-policy.md).
