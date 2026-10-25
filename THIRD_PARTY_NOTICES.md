# Сторонние компоненты и смоделированные интеграции

Перечень прямых зависимостей приложения и основных компонентов окружения.
Версии Python ниже соответствуют `backend/requirements.txt` и `backend/requirements-tested.txt`.
Версии frontend сверены с установленными пакетами и `pnpm-lock.yaml`.
Локальное окружение может отличаться от зафиксированного: фактические версии нужно проверять отдельно.
Полные тексты лицензий и уведомления о включённых компонентах поставляются
в соответствующих пакетах и контейнерных образах. Транзитивные Python-зависимости
перечислены в `backend/requirements-tested.txt`, frontend - в `frontend/pnpm-lock.yaml`.

## Python

| Компонент | Версия | Лицензия из метаданных | Назначение |
|---|---|---|---|
| [fastapi](https://github.com/fastapi/fastapi) | 0.156.4 | MIT | HTTP API и OpenAPI |
| [pydantic](https://github.com/pydantic/pydantic) | 2.14.1 | MIT | Проверка входных данных и генерация схемы |
| [uvicorn](https://github.com/Kludex/uvicorn) | 0.54.0 | BSD-3-Clause | ASGI-сервер |
| SQLAlchemy | 2.1.5 | MIT | Модели и транзакции БД |
| [psycopg](https://github.com/psycopg/psycopg) | 3.3.6 | LGPL-3.0-only | Драйвер PostgreSQL |
| [psycopg-binary](https://github.com/psycopg/psycopg) | 3.3.6 | LGPL-3.0-only | Бинарная сборка драйвера |
| [pandas](https://github.com/pandas-dev/pandas) | 3.0.6 | BSD 3-Clause License | Чтение CSV и построение признаков |
| [numpy](https://github.com/numpy/numpy) | 2.5.4 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Численные операции ML |
| [pytest](https://github.com/pytest-dev/pytest) | 9.1.1 | MIT | Тестирование |
| [httpx](https://github.com/encode/httpx) | 0.28.1 | BSD-3-Clause | HTTP-клиент для тестов |

## Frontend и инструменты сборки

| Компонент | Версия | Лицензия из package.json |
|---|---|---|
| react | 19.3.1 | MIT |
| react-dom | 19.3.1 | MIT |
| tailwindcss | 4.3.3 | MIT |
| @tailwindcss/vite | 4.3.3 | MIT |
| vite | 8.3.4 | MIT |
| @vitejs/plugin-react | 6.1.2 | MIT |
| eslint | 10.13.0 | MIT |
| @eslint/js | 10.0.1 | MIT |
| @types/react | 19.3.0 | MIT |
| @types/react-dom | 19.3.0 | MIT |
| eslint-plugin-react-hooks | 7.1.1 | MIT |
| eslint-plugin-react-refresh | 0.5.7 | MIT |
| globals | 17.13.0 | MIT |

При установке с `--frozen-lockfile` версии определяет lock-файл. Диапазоны в `package.json` могут допускать
другие версии.

## Окружение

В Compose используются официальные образы `postgres:16.15-alpine`, `python:3.12.15-slim`,
`node:22.23.4-alpine` и `nginx:1.28.3-alpine`. Их теги и назначение указаны в `compose.yaml`
и Dockerfile. Образы включают собственные системные зависимости и лицензионные
уведомления; этот перечень не заменяет их полный состав.

## Скоркарта, синтетика и внешние источники

Скоркарта и генератор синтетики разработаны командой и находятся в `ml/`.
Backend использует готовые CSV и `ml/scoring/artifacts/scorecard.json`.
Логика скоринга и допущения описаны в `ml/scoring/README.md` и `ml/README.md`.
Скоркарта является моделью прототипа и не проходила банковскую валидацию на реальных данных.

### Датасеты

Генератор синтетики откалиброван по агрегатам открытых данных. Сырые данные в репозиторий не входят (`ml/data/raw` исключён из git, остаётся только список источников `SOURCES.md`),
в нём лежат только агрегаты калибровки (`ml/calibration/*.json`) и полностью синтетические CSV.

| Набор | Где используется | Лицензия и условия |
|---|---|---|
| [RFSD, Russian Financial Statements Database](https://huggingface.co/datasets/irlspbru/RFSD), финансовая отчётность российских компаний | `ml/calibrate_rfsd.py`: распределения и корреляции показателей, доля прекращений деятельности | CC BY 4.0. Bondarkov S., Ledenev V., Skougarevskiy D. Russian Financial Statements Database // Scientific Data, 2025, 12(1), [doi:10.1038/s41597-025-05150-1](https://doi.org/10.1038/s41597-025-05150-1) |
| Открытые данные ФНС России ([nalog.gov.ru/opendata](https://www.nalog.gov.ru/opendata/)): недоимка, налоговые правонарушения, суммы доходов и расходов, уплаченные налоги, реестр МСП | `ml/calibrate_fns.py`: доли и распределения налоговых показателей, структура сегментов | Открытые данные; условия использования - на портале ФНС. Из реестра МСП взяты только агрегаты, персональные данные не используются |
| SBA, «Should This Loan be Approved or Denied?» (кредиты малому бизнесу США) | `ml/calibrate_sba.py`: направление и относительная сила эффектов срока, размера и отрасли | Условия использования - на странице набора. Данные публичные, в репозитории только коэффициенты |

Остальные наборы из `ml/data/raw/SOURCES.md` (UCI, Kaggle) скачивались для изучения предметной области и в калибровке не используются.

### Библиотеки для обучения и калибровки

Для генерации, переобучения и калибровки нужны библиотеки, которые не требуются для запуска сервиса и не закреплены в runtime requirements:

| Компонент | Лицензия | Назначение |
|---|---|---|
| SciPy | BSD-3-Clause | Распределения, копулы, проверка синтетики |
| scikit-learn | BSD-3-Clause | Логистическая регрессия, метрики |
| LightGBM | MIT | Бенчмарк скоркарты в `train_scorecard.py` |
| Polars, PyArrow | MIT, Apache-2.0 | Чтение parquet при калибровке по RFSD |

Перед повторением обучения и калибровки зафиксируйте их версии.

## Моделируемые интеграции

Все источники реализованы моками в `backend/app/integrations/` на синтетических CSV из `ml/data/synthetic`.
Внутренние контракты моделируют поля, нужные конвейеру, и описаны в `backend/app/integrations/contracts.py`
([подробнее](docs/integrations.md)). Совместимость с API конкретного поставщика не заявлена. Системы банка и госсервисы не вызываются.

| Интеграция | Реальный аналог | Как воспроизводится |
|---|---|---|
| Клиентское досье (`crm`) | CRM/MDM банка | `demo_personas.json` (логин → ИНН), companies.csv, financials.csv, applications.csv |
| ЕГРЮЛ / ЕГРИП (`egrul`) | Выписка ФНС | companies.csv и external_checks.csv по ИНН |
| ФНС (`fns`) | «Прозрачный бизнес», ГИР БО | financials.csv, external_checks.csv |
| Суды и Федресурс (`courts`) | Картотека арбитражных дел, Федресурс | external_checks.csv |
| Обороты по счёту (`abs_turnover`) | АБС банка | account_turnover_monthly.csv |
| Бюро кредитных историй (`bki`) | НБКИ, ОКБ и др. | bki_summary.csv, bki_obligations.csv; запрос только по согласию клиента |
| Сбои источников | Таймауты и недоступность сервисов | `ml/data/synthetic/mock_scenarios.json`, `MOCK_LATENCY_MS` |
| Получение документов | Хранилище документов клиента | Подтверждение флагов и включение готовых данных |
| Подписание и выдача | Электронная подпись, проводка в АБС | Проверочный код 1234 внутри интерфейса, смена статуса без операции с деньгами |

## Языковая модель

Ассистент заявки на демонстрационном стенде использует открытую модель. Веса в репозиторий не входят.

| Параметр | Значение |
|---|---|
| Модель | Qwen3.5-9B (Alibaba Cloud, Qwen Team) |
| Источник весов | [Qwen/Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B); файл для запуска - квантизация Q4_K_M из [lmstudio-community/Qwen3.5-9B-GGUF](https://huggingface.co/lmstudio-community/Qwen3.5-9B-GGUF) (`Qwen3.5-9B-Q4_K_M.gguf`) |
| Лицензия | Apache-2.0 (по метаданным обоих репозиториев на Hugging Face на 26 октября 2026 года) |
| Как запускается | LM Studio на компьютере команды, локальный сервер с OpenAI-совместимым API на порту 1234 |
| Как подключена | `LLM_BASE_URL=http://host.docker.internal:1234/v1`, `LLM_MODEL=qwen3.5-9b`, `LLM_REASONING_EFFORT=none`; ключ API не нужен |
| Данные | Модели передаются только факты текущей заявки; сервис проверяет вопрос и ответ (`backend/app/assistant.py`), внутренние комментарии сотрудника не передаются |

LM Studio - отдельное приложение, в репозиторий и в Compose не входит; его условия использования определяет разработчик приложения.
Если сервер модели выключен или переменные `LLM_BASE_URL` и `LLM_MODEL` пусты (так по умолчанию в `.env.example`), сервис возвращает
готовые пояснения. Другую модель можно подключить тем же способом, но её название, источник весов и лицензию нужно записать здесь.
