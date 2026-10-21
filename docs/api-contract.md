# API v0.3 — synthetic demo

Расширение контракта v0.2. JSON сохраняет snake_case, amount — десятичная строка,
PD — доля. Авторизация и отдельный submit сохраняются. История — events,
элемент содержит status и created_at; дополнительное поле history не вводится.

GET /products читает products.csv; id — OBOR, INV, OVD, EXP. Старые
working_capital/investment/overdraft/express и p-* принимаются как входные
алиасы и сохраняются с каноническим ID. Ставки rate_from/rate_to — проценты
годовых. Каталог включает min/max_amount, min/max_term_months,
min_business_age_months, min_annual_revenue, collateral. Сумма и срок проверяются
при создании и изменении черновика с учётом совокупного состояния заявки.

GET /demo/clients (с токеном) — 12 синтетических компаний с рекомендуемыми
параметрами заявки, без паролей. GET /companies/{inn} (с токеном) — карточка
из синтетики. Неизвестная компания возвращает 422 при создании заявки.

После submit статус: approved, counter_offer, info_requested, rejected либо
manual_review. submitted и scored остаются этапами events. decision содержит
outcome, reasons, next_steps, policy_version и policy_status=demo_draft;
для предложения также approved_amount, term_months, rate (проценты),
monthly_payment и product_id. Сохраняются исходные запрошенные параметры;
контрпредложение содержит отдельную сумму. next_action принимает submit,
provide_info, accept_or_decline, sign, wait_review, none.

Правила в backend/app/policies/demo.json — рабочая политика демо, которую команда
ещё не утвердила. Грейды D/E, thin_file, массовый адрес и блокировка счёта ведут
на manual_review; кабинета сотрудника пока нет. Стоп-факторы ликвидации,
банкротства, дисквалификации и текущая/90-дневная просрочка ведут на отказ.
Недостающие документы и расхождение выручки приводят к дозапросу. PTI <= 0.40
определяет доступную сумму; ставка для расчёта и предложения — середина
диапазона продукта. Альтернативная сумма заново проходит build_features и
Scorecard.score, её скор сохраняется в decision.offer_scoring. Версия правил
и результат каждого пересчёта сохраняются в application_evaluations.

POST /applications/{id}/info принимает только запрошенные ключи из
info_request.fields: has_bank_statement: true, has_financial_statements: true,
declared_revenue: "число". Флаги означают имитацию получения документов из
существующего набора CSV, файлы не загружаются и не проверяются. После ответа
заявка пересчитывается; при ошибке модели данные и состояние откатываются.

POST /applications/{id}/accept переводит предложение в signing;
POST /applications/{id}/decline — в cancelled;
POST /applications/{id}/sign принимает {"code":"1234"} и переводит signing
в issued. signing_code="1234" приходит только в signing. Это имитация
подписания и выдачи, реальные договоры/платежи отсутствуют.
Повторные submit/accept/decline/sign с тем же действием возвращают сохранённый
результат без новых событий; конфликтующие переходы — 409, неверный код — 422.

Существующие таблицы не меняются: новые application_info и
application_evaluations создаются при старте. Старый scored без decision
можно повторно submit для динамического пересчёта. Старая запись scoring_results
обновляется, прежние входные снимки остаются только в резервной копии БД.
