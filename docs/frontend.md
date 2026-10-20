# Контракт для Алексея

Базовый URL: http://localhost:8000. CORS разрешает http://localhost:5173;
другой origin задать через CORS_ORIGIN.

1. POST /auth/login: {username, password}; сохранить access_token в памяти.
2. Заголовок остальных запросов: Authorization: Bearer <access_token>.
3. GET /products: [{id, name}], временный каталог без ставок.
4. POST /applications: {inn, product_id, amount, term_months, purpose}.
5. GET /applications: список своих заявок; limit 1..100, offset >= 0.
6. GET /applications/{id}: заявка, история, scoring и decision.
7. PATCH /applications/{id}: только изменяемые поля черновика; null запрещён.
8. POST /applications/{id}/submit: обработка; повторный вызов возвращает тот же результат.

amount отправлять строкой с максимум двумя знаками после точки.
Статусы: draft — черновик, scored — оценка риска рассчитана.
submitted хранится в истории транзакции; промежуточный polling не требуется.
Scoring: score, pd (доля, не проценты), grade, reasons, model_version и
дополнительные поля реального скорера. decision сейчас null.

Ошибки: 401 — повторный вход, 404 — заявка отсутствует/недоступна,
409 — изменение после отправки, 422 — неверные поля,
503 — модель или признаки пока не подключены; черновик сохранён.
Не показывать scored как «Одобрено». Следующее действие берётся из next_action.
