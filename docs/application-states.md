# Состояния заявки

Схема соответствует `backend/app/main.py`, `pipeline/runner.py`, `bank.py` и `decisions.py`.
В API используются коды в нижнем регистре. История называется `events`,
элемент содержит `status` и `created_at`; подробный журнал этапов лежит в `steps`.

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> draft: PATCH параметров
    draft --> submitted: POST submit с согласием на запрос в БКИ
    submitted --> checking: конвейер запущен
    checking --> enrichment: условия продукта и согласие в порядке
    enrichment --> scoring: данные источников получены
    scoring --> approved: правила допускают условия
    scoring --> counter_offer: доступна меньшая сумма
    scoring --> info_requested: нужны сведения
    scoring --> manual_review: требуется специалист
    scoring --> rejected: отказ по правилам
    checking --> submitted: сбой этапа, retry_check
    enrichment --> submitted: источник не ответил, retry_check
    scoring --> submitted: оценка недоступна, retry_check
    info_requested --> submitted: POST info
    submitted --> checking: POST retry или ответ на дозапрос
    manual_review --> approved: решение сотрудника
    manual_review --> counter_offer: новые условия сотрудника
    manual_review --> info_requested: дозапрос сотрудника
    manual_review --> rejected: отказ сотрудника
    approved --> signing: POST accept
    counter_offer --> signing: POST accept
    approved --> cancelled: POST decline
    counter_offer --> cancelled: POST decline
    signing --> issued: POST sign с кодом 1234
    issued --> [*]
    rejected --> [*]
    cancelled --> [*]
```

Статус `checking`, `enrichment` или `scoring` показывает, на каком этапе конвейер находится сейчас.
В `events` после `submitted` появляются `checking`, `enrichment`, `scoring`, затем `scored` и итоговый
статус. Сбой этапа возвращает заявку в `submitted` (в `events` появляется ещё один `submitted`), а в `steps`
остаётся запись `failed` с причиной. Для старой записи со статусом `scored` без сохранённой оценки допускается
повторный `submit` с согласием; на схеме этот переход совместимости не выделен.

Соответствие статусов продуктовой таблице: `checking`, `enrichment`, `scoring` совпадают по смыслу с
`COMPLETENESS_CHECK`, `ENRICHMENT`, `SCORING`; `DECISION` в API не виден и входит в этап `scoring`;
`OFFER_ACCEPTED` объединён с `signing`, `DISBURSED` и `CLOSED` — с `issued`. Отдельного статуса для остановки
проверки нет: это `submitted` с `next_action: retry_check`.

## Что делает пользователь

| Статус | `next_action` | Доступное действие |
|---|---|---|
| `draft`, старый `scored` | `submit` | Отправить заявку с согласием; редактировать можно только `draft` |
| `submitted`, `checking`, `enrichment`, `scoring` | `wait_check` | Ждать: конвейер работает, страницу обновлять не нужно |
| `submitted` после сбоя | `retry_check` | Нажать «Повторить проверку» (`POST /retry`) |
| `approved`, `counter_offer` | `accept_or_decline` | Принять условия или отказаться |
| `info_requested` | `provide_info` | Передать ровно поля из `info_request.fields` |
| `manual_review` | `wait_review` | Клиент ждёт, сотрудник принимает решение |
| `signing` | `sign` | Ввести демонстрационный код из интерфейса |
| `issued`, `rejected`, `cancelled` | `none` | Посмотреть сохранённый результат |

Сотрудник может менять решение только в `manual_review`. Отказ и дозапрос
требуют причин и внутреннего комментария. Одобрение и контрпредложение также
проверяют условия каталога, сведения о компании и доступный платёж.
Новые условия не перезаписывают исходные сумму и срок заявки.

При успешном ответе на дозапрос заявка снова проходит конвейер на прежнем снимке данных и автоматические
правила применяются заново; результат может повторно оказаться `manual_review`. Предыдущий разбор сохраняется.
Отдельных статусов `offer_accepted`, `disbursed`, `closed` в API нет.

## Повторы и ошибки

| Запрос | Повтор | Конфликт или ошибка |
|---|---|---|
| `submit` без согласия | Не меняет заявку | 422, источники не опрашиваются |
| `submit` в обработке или после оценки | Возвращает текущее состояние без новой оценки | Для неподходящего исходного статуса без оценки — 409 |
| `retry` без сбоя | Возвращает текущее состояние | На черновике — 409 |
| `accept` в `signing` или `issued` | Возвращает текущее состояние | Другой недопустимый статус — 409 |
| `decline` в `cancelled` | Возвращает текущее состояние | Другой недопустимый статус — 409 |
| `sign` в `issued` с верным кодом | Возвращает текущее состояние | Неверный код — 422, неподходящий статус — 409 |
| `info` | Повтор допускается только при новом дозапросе | В другом статусе — 409, неверные поля — 422 |
| Решение сотрудника | После выхода из `manual_review` повтор — 409 | Клиентская роль — 403, неверные условия — 422 |

Недоступный источник или модель оценки не даёт 503: заявка остаётся сохранённой, ответ содержит
`next_action: "retry_check"` и причину в `steps`. Недоступная модель при ручном решении сотрудника
по-прежнему возвращает 503 с сохранением предыдущего состояния. Если сервис остановили во время проверки,
при запуске такая заявка возвращается в `submitted` с шагом `interrupted` и ждёт повтора.
Без действительного токена ответ 401. Чужая заявка на клиентском маршруте
возвращает 404. Конкурирующие решения сериализуются блокировкой строки на PostgreSQL.
