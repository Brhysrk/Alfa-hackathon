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
| `client.js` | все функции API v0.4, `fetch` с токеном, ошибки, переключатель на мок, описания и цели продуктов |
| `mock.js` | те же функции на `localStorage`, ответы по форме совпадают с настоящим бэком |
| `mockData.js` | каталог продуктов и 12 демо-компаний со скорингом и исходами, снято с настоящего бэка |
| `errors.js` | `ApiError` (`error.status`, `error.message`), русский текст для 422 и `fieldErrors(error)` для ошибок под полями |
| `statuses.js` | подписи статусов, этапы для истории, `isFinal(status)`, `shouldPoll(status)` |
| `assistant.js` | заглушка ИИ-ассистента `askAssistant(question, context)` |

## Демо-учётки

Одинаковые для мока и бэка. На моке пароль `demo`, с бэком `DEMO_PASSWORD` из корневого `.env`. Если положить его в `frontend/.env.development.local` как `VITE_DEMO_PASSWORD=...`, клик по учётке на экране входа сразу входит.

| Логин | Исход типовой заявки |
|---|---|
| `demo01@alfa-demo.test` | одобрение, дальше подписание и выдача |
| `demo02@alfa-demo.test` | встречное предложение с меньшей суммой |
| `demo03@alfa-demo.test` | дозапрос документов, после ответа одобрение |
| `demo04@alfa-demo.test` | отказ (просрочки) |
| `demo05@alfa-demo.test` | отказ (ликвидация) |
| `demo06@alfa-demo.test` | ручной разбор |
| `demo07@alfa-demo.test` | одобрение |
| `demo08@alfa-demo.test` | одобрение, инвестиционный кредит |
| `demo09@alfa-demo.test` | ручной разбор, овердрафт |
| `demo10@alfa-demo.test` | отказ |
| `demo11@alfa-demo.test` | ручной разбор |
| `demo12@alfa-demo.test` | дозапрос выручки, после ответа отказ |
| `manager01@alfa-demo.test`, `manager02@alfa-demo.test` | сотрудник банка: очередь и решения по ручному разбору |

После `submit` решение приходит сразу: `draft` → `submitted` → `scored` → исход. Что делать клиенту, подсказывает поле `next_action` (`provide_info`, `accept_or_decline`, `sign`, `wait_review`, `none`). Код подписания приходит в `signing_code` (в демо `1234`). Сбросить заявки мока: удалить ключ `mock-api-v04` в `localStorage`.

## Кабинет сотрудника

После входа `getRole()` возвращает `'client'` или `'bank'`, и `App.jsx` открывает нужный кабинет. Функции сотрудника: `bankListApplications`, `bankGetApplication`, `bankDecide` (правила в `bank-api.md`: комментарий обязателен, одобрение только на условиях клиента, встречное должно отличаться хотя бы одним условием). Заявки мока лежат в `localStorage`, поэтому можно открыть две вкладки: в одной `demo11` отправляет заявку, в другой `manager01` принимает решение, и клиент сразу видит его у себя.
