"""Единый перечень статусов заявки.

API, очередь сотрудника, конвейер и ассистент берут статусы отсюда; тест `test_statuses.py` следит,
чтобы ни один справочник не отстал от перечня (так ассистент уже падал на новых статусах обработки).
"""

# Статус показывает текущий этап конвейера; после сбоя заявка возвращается в submitted.
PROCESSING = ("submitted", "checking", "enrichment", "scoring")
FINAL = ("rejected", "issued", "cancelled")
STATUSES = ("draft", *PROCESSING, "manual_review", "approved", "counter_offer", "info_requested",
            "signing", "issued", "rejected", "cancelled")

# Что делать клиенту. retry_check подставляется сервером поверх статуса, когда обработка остановилась.
NEXT_ACTION = {"draft": "submit", "submitted": "wait_check", "checking": "wait_check",
               "enrichment": "wait_check", "scoring": "wait_check", "approved": "accept_or_decline",
               "counter_offer": "accept_or_decline", "info_requested": "provide_info", "manual_review": "wait_review",
               "signing": "sign", "issued": "none", "rejected": "none", "cancelled": "none"}

