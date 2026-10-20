# Контракт API: кредитный кабинет предпринимателя

Версия: 0.1 (черновик)

## Общие правила

- Базовый путь: `/api`. Формат запросов и ответов: JSON, кодировка UTF-8.
- Деньги: рубли, целое число (`1500000` = 1,5 млн ₽).
- Сроки: месяцы, целое число.
- Ставки: проценты годовых, число с дробной частью (`18.5`).
- Даты и время: ISO 8601 в UTC (`2026-10-20T15:00:00Z`).
- Идентификаторы: строки (`"a-1001"`, `"c-1"`, `"p-working-capital"`).
- Названия полей: `camelCase`. Значения перечислений: `UPPER_SNAKE_CASE`.

## Статусы заявки

| Статус | Что значит | Кто действует дальше |
| `SUBMITTED` | Заявка получена | банк |
| `CHECKING` | Проверка полноты данных | банк |
| `INFO_REQUESTED` | Банк просит дозаполнить данные или документы | **клиент** |
| `ENRICHMENT` | Запрос данных в БКИ, ЕГРЮЛ/ЕГРИП, «Прозрачный бизнес» (моки) | банк |
| `SCORING` | Расчёт скоринга | банк |
| `APPROVED` | Одобрено на запрошенных условиях | **клиент** |
| `COUNTER_OFFER` | Встречное предложение: другая сумма, срок или продукт | **клиент** |
| `REJECTED` | Отказ | финал |
| `SIGNING` | Клиент принял условия, ожидается подписание | **клиент** |
| `ISSUED` | Кредит выдан | финал |
| `CANCELLED` | Клиент отказался от предложения | финал |

### Переходы

SUBMITTED → CHECKING
CHECKING → INFO_REQUESTED | ENRICHMENT
INFO_REQUESTED → CHECKING (после POST /info)
ENRICHMENT → SCORING
SCORING → APPROVED | COUNTER_OFFER | REJECTED
APPROVED | COUNTER_OFFER → SIGNING (после POST /accept)
APPROVED | COUNTER_OFFER → CANCELLED (после POST /decline)
SIGNING → ISSUED (после POST /sign)

Ошибка – `INVALID_STATUS`.

## Модели данных

### DemoClient

```json
{
  "id": "c-1",
  "name": "ИП Смирнова Анна Сергеевна",
  "inn": "771234567890",
  "type": "IP",
  "persona": "Кофейня, 3 года работы, хорошая кредитная история",
  "company": {
    "name": "ИП Смирнова А. С.",
    "monthlyRevenue": 800000,
    "employees": 5,
    "yearsInBusiness": 3,
    "contactPhone": "+79990000001"
  }
}
```

| Поле      | Тип           | Описание                                      |
| --------- | ------------- | --------------------------------------------- |
| `id`      | string        | идентификатор клиента                         |
| `name`    | string        | имя для показа                                |
| `inn`     | string        | ИНН: 12 цифр для ИП, 10 для ООО               |
| `type`    | `IP` \| `OOO` | форма бизнеса                                 |
| `persona` | string        | короткое описание персонажа для экрана выбора |
| `company` | object        | данные для предзаполнения формы заявки        |

### Product

```json
{
  "id": "p-working-capital",
  "name": "Кредит на пополнение оборотных средств",
  "description": "Для закупки товара и текущих расходов",
  "minAmount": 300000,
  "maxAmount": 10000000,
  "minTermMonths": 3,
  "maxTermMonths": 36,
  "rateFrom": 18.5,
  "purposes": ["Закупка товара", "Зарплата сотрудникам", "Аренда"],
  "requiresCollateral": false
}
```

### ApplicationCreate (тело POST /api/applications)

```json
{
  "clientId": "c-1",
  "productId": "p-working-capital",
  "amount": 1500000,
  "termMonths": 12,
  "purpose": "Закупка товара",
  "company": {
    "inn": "771234567890",
    "name": "ИП Смирнова А. С.",
    "monthlyRevenue": 800000,
    "employees": 5,
    "yearsInBusiness": 3,
    "contactPhone": "+79990000001"
  }
}
```

| Поле                      | Тип     | Обязательно? | Проверка                                                           |
| ------------------------- | ------- | ------------ | ------------------------------------------------------------------ |
| `clientId`                | string  | да           | клиент существует                                                  |
| `productId`               | string  | да           | продукт существует                                                 |
| `amount`                  | integer | да           | от `minAmount` до `maxAmount` продукта                             |
| `termMonths`              | integer | да           | от `minTermMonths` до `maxTermMonths` продукта                     |
| `purpose`                 | string  | да           | одно из `product.purposes`                                         |
| `company.inn`             | string  | да           | 10 или 12 цифр                                                     |
| `company.name`            | string  | да           | не пустое                                                          |
| `company.monthlyRevenue`  | integer | нет          | ≥ 0; если не передано, банк может запросить через `INFO_REQUESTED` |
| `company.employees`       | integer | нет          | ≥ 0                                                                |
| `company.yearsInBusiness` | number  | нет          | ≥ 0                                                                |
| `company.contactPhone`    | string  | да           | формат `+7XXXXXXXXXX`                                              |

### Application

```json
{
  "id": "a-1001",
  "clientId": "c-1",
  "productId": "p-working-capital",
  "productName": "Кредит на пополнение оборотных средств",
  "amount": 1500000,
  "termMonths": 12,
  "purpose": "Закупка товара",
  "company": {
    "inn": "771234567890",
    "name": "ИП Смирнова А. С.",
    "monthlyRevenue": 800000,
    "employees": 5,
    "yearsInBusiness": 3,
    "contactPhone": "+79990000001"
  },
  "status": "COUNTER_OFFER",
  "createdAt": "2026-10-20T15:00:00Z",
  "updatedAt": "2026-10-20T15:00:12Z",
  "history": [
    {
      "status": "SUBMITTED",
      "at": "2026-10-20T15:00:00Z",
      "comment": "Заявка получена"
    },
    {
      "status": "CHECKING",
      "at": "2026-10-20T15:00:03Z",
      "comment": "Проверяем полноту данных"
    },
    {
      "status": "ENRICHMENT",
      "at": "2026-10-20T15:00:06Z",
      "comment": "Запросили данные ЕГРИП и БКИ"
    },
    {
      "status": "SCORING",
      "at": "2026-10-20T15:00:09Z",
      "comment": "Оцениваем заявку"
    },
    {
      "status": "COUNTER_OFFER",
      "at": "2026-10-20T15:00:12Z",
      "comment": "Можем предложить другие условия"
    }
  ],
  "infoRequest": null,
  "decision": {
    "outcome": "COUNTER_OFFER",
    "approvedAmount": 1000000,
    "termMonths": 18,
    "rate": 19.9,
    "monthlyPayment": 64000,
    "productId": "p-working-capital",
    "reasons": [
      "Запрошенная сумма выше полуторной месячной выручки",
      "Хорошая платёжная история, поэтому предлагаем больший срок"
    ],
    "nextSteps": "Примите предложение, чтобы перейти к подписанию"
  }
}
```

| Поле          | Тип                 | Описание                                                     |
| ------------- | ------------------- | ------------------------------------------------------------ |
| `status`      | Status              | текущий статус                                               |
| `history`     | HistoryItem[]       | все смены статуса по порядку, `comment` показывается клиенту |
| `infoRequest` | InfoRequest \| null | заполнено только в статусе `INFO_REQUESTED`                  |
| `decision`    | Decision \| null    | `null`, пока решения нет                                     |

### Decision

| Поле             | Тип                                         | Описание                                                                  |
| ---------------- | ------------------------------------------- | ------------------------------------------------------------------------- |
| `outcome`        | `APPROVED` \| `COUNTER_OFFER` \| `REJECTED` | исход                                                                     |
| `approvedAmount` | integer \| null                             | одобренная сумма, `null` при отказе                                       |
| `termMonths`     | integer \| null                             | срок                                                                      |
| `rate`           | number \| null                              | ставка, % годовых                                                         |
| `monthlyPayment` | integer \| null                             | ежемесячный платёж (аннуитет)                                             |
| `productId`      | string \| null                              | продукт предложения; может отличаться от запрошенного при `COUNTER_OFFER` |
| `reasons`        | string[]                                    | понятные клиенту причины решения, обязательно и при отказе                |
| `nextSteps`      | string                                      | что клиенту делать дальше                                                 |

### InfoRequest

```json
{
  "message": "Уточните среднюю месячную выручку за последние 6 месяцев",
  "fields": [
    {
      "key": "monthlyRevenue",
      "label": "Средняя выручка в месяц, ₽",
      "type": "number",
      "required": true
    },
    {
      "key": "bankStatement",
      "label": "Выписка по счёту",
      "type": "file",
      "required": false
    }
  ]
}
```

`type`: `number`, `text` или `file`. Для `file` в MVP передаётся только имя файла строкой.

## Эндпоинты

### GET /api/demo-clients

Список демо-персонажей.

Ответ `200`: `DemoClient[]`

### GET /api/products

Список кредитных продуктов.

Ответ `200`: `Product[]`

### GET /api/products/{id}

Ответ `200`: `Product`. Ошибка: `404 NOT_FOUND`.

### POST /api/applications

Создать и сразу отправить заявку.

Тело: `ApplicationCreate`

Ответ `201`: `Application` со статусом `SUBMITTED`. Ошибки: `400 VALIDATION_ERROR`, `404 NOT_FOUND` (клиент или продукт).

### GET /api/applications?clientId={clientId}

Заявки клиента, новые сверху.

Ответ `200`: `Application[]` (поле `history` можно не отдавать для краткости).

### GET /api/applications/{id}

Заявка целиком. Этот эндпоинт фронт опрашивает для отслеживания статуса.

Ответ `200`: `Application`. Ошибка `404 NOT_FOUND`.

### POST /api/applications/{id}/info

Ответ клиента на дозапрос. Допустим только в статусе `INFO_REQUESTED`.

Тело: объект с ключами из `infoRequest.fields`:

```json
{ "monthlyRevenue": 950000, "bankStatement": "vypiska.pdf" }
```

Ответ `200`: `Application` со статусом `CHECKING`. Ошибки: `400 VALIDATION_ERROR`, `409 INVALID_STATUS`.

### POST /api/applications/{id}/accept

Клиент принимает одобрение или встречное предложение. Допустим в статусах `APPROVED` и `COUNTER_OFFER`.

Тело: пустое.

Ответ `200`: `Application` со статусом `SIGNING`. Ошибка `409 INVALID_STATUS`.

### POST /api/applications/{id}/decline

Клиент отказывается от предложения. Допустим в статусах `APPROVED` и `COUNTER_OFFER`.

Тело: `{ "reason": "Не устраивает ставка" }`

Ответ `200`: `Application` со статусом `CANCELLED`. Ошибка `409 INVALID_STATUS`.

### POST /api/applications/{id}/sign

Подписание (имитация).

Тело: `{ "code": "1234" }`

Ответ `200`: `Application` со статусом `ISSUED`. Ошибки: `400 VALIDATION_ERROR` (неверный код), `409 INVALID_STATUS`.

## Ошибки

Формат:

```json
{
  "error": "VALIDATION_ERROR",
  "message": "Сумма больше максимальной для продукта",
  "fields": { "amount": "Максимум 10 000 000 ₽" }
}
```

| HTTP | `error`            | Когда                                                                                    |
| ---- | ------------------ | ---------------------------------------------------------------------------------------- |
| 400  | `VALIDATION_ERROR` | неверные данные; `fields` содержит ошибки по полям, фронт показывает их под полями формы |
| 404  | `NOT_FOUND`        | заявка, клиент или продукт не найдены                                                    |
| 409  | `INVALID_STATUS`   | действие недопустимо в текущем статусе заявки                                            |
| 500  | `INTERNAL_ERROR`   | всё остальное                                                                            |

## Демо-персонажи и исходы

Набор персонажей:

| `clientId` | Персонаж                                | Ожидаемый исход                           |
| ---------- | --------------------------------------- | ----------------------------------------- |
| `c-1`      | ИП, кофейня, 3 года, хорошая история    | `APPROVED`                                |
| `c-2`      | ООО, розница, просит сумму выше выручки | `COUNTER_OFFER`                           |
| `c-3`      | ИП, не указал выручку                   | `INFO_REQUESTED`, после ответа `APPROVED` |
| `c-4`      | ООО, 4 месяца работы, просрочки в БКИ   | `REJECTED`                                |
