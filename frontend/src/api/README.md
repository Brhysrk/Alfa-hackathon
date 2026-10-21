# Слой API

Страницы импортируют функции только из `client.js`:

```js
import { login, getProducts, createApplication, submitApplication, getApplication } from '../api/client';
import { shouldPoll, statusLabel } from '../api/statuses';
```

## Переключение мок / настоящий бэкенд

В папке `frontend`, рядом с `package.json`:

- `.env` содержит `VITE_API_URL=http://localhost:8000`, адрес бэкенда;
- `.env.development` содержит `VITE_USE_MOCKS=true` и действует только в `npm run dev`. Сборка `npm run build` (Docker) этот файл не читает, поэтому там всегда работает настоящий бэкенд.

`true` включает мок, бэкенд не нужен. `false` отправляет запросы на `VITE_API_URL`. После изменения `.env` файлов перезапусти `npm run dev`.

## Файлы

| Файл | Что внутри |
|---|---|
| `client.js` | все функции API, `fetch` с токеном, ошибки, переключатель на мок |
| `mock.js` | те же функции на данных в памяти и `localStorage`, статусы двигаются по таймеру |
| `errors.js` | `ApiError` (`error.status`, `error.message`) и `fieldErrors(error)` для ошибок 422 под полями формы |
| `statuses.js` | подписи статусов, `isFinal(status)`, `shouldPoll(status)` |
| `assistant.js` | заглушка ИИ-ассистента `askAssistant(question, context)` |

## Демо-аккаунты мока (пароль у всех `demo`)

| Логин | Что произойдёт после отправки заявки |
|---|---|
| `romashka` | одобрение, дальше подписание и выдача |
| `retail` | встречное предложение: сумма 60 % от запрошенной, срок +6 месяцев |
| `nodata` | дозапрос выручки сразу после обогащения, после ответа одобрение |
| `newbie` | отказ после скоринга (грейд F) |
| `review` | ручной разбор: заявка ждёт решения сотрудника (`manager`) |
| `bankrupt` | отказ по стоп-фактору до скоринга |
| `offline` | первая отправка возвращает 503 (экран «Повторить»), вторая проходит |
| `manager` | сотрудник банка: очередь всех заявок и решение по заявкам на ручном разборе |

Любой другой логин с паролем `demo` тоже входит, исход выбирается по его `client_id` и для одного логина всегда одинаковый.

Этапы после отправки: `submitted` → `checking` (1,5 с) → `enrichment` (3,5 с) → `scoring` (6 с) → `scored` (8 с) → исход (10 с). Страница статуса опрашивает `getApplication(id)` раз в 2 секунды, пока `shouldPoll(app.status)` возвращает `true`. Код подписания: любые 4 цифры. Сбросить все заявки мока: `resetMock()` из `mock.js`.

## Что в моке есть, а на бэке пока нет

Статусы `checking`, `enrichment`, `scoring`, `manual_review` и всё из части 2 контракта (`decision`, `info_request`, `/info`, `/accept`, `/decline`, `/sign`, расширенный каталог продуктов). Формат ошибки 422 взят в стиле FastAPI (`detail: [{loc, msg}]`), его нужно подтвердить у Тима.

## Кабинет сотрудника

После входа `getRole()` возвращает `'client'` или `'bank'`, и `App.jsx` открывает нужный кабинет. Функции сотрудника: `bankListApplications`, `bankGetApplication`, `bankDecide` (часть 2.7 контракта). Заявки мока лежат в `localStorage`, поэтому можно открыть две вкладки: в одной клиент `review` отправляет заявку, в другой `manager` принимает по ней решение, и клиент сразу видит его у себя.
