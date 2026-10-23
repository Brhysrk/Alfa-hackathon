"""Собирает Postman-коллекцию основных запросов: docs/alfa-credit-cabinet.postman_collection.json.

Коллекция повторяет путь из docs/demo-guide.md: вход, профиль и лимиты, заявка с согласием, повтор проверки,
дозапрос, принятие и подписание, ассистент, кабинет сотрудника. Токены и номер заявки сохраняются в переменные
коллекции тест-скриптами запросов. Запуск: python scripts/export_postman.py [--check].
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/alfa-credit-cabinet.postman_collection.json"


def request(name, method, path, body=None, token="token", auth=True, tests=None, description=""):
    item = {"name": name, "request": {
        "method": method,
        "header": [{"key": "Content-Type", "value": "application/json"}] if body is not None else [],
        "url": {"raw": "{{base_url}}" + path, "host": ["{{base_url}}"], "path": [p for p in path.split("?")[0].split("/") if p]},
        "description": description}}
    if "?" in path:
        item["request"]["url"]["query"] = [dict(zip(("key", "value"), pair.split("=", 1))) for pair in path.split("?")[1].split("&")]
    if body is not None:
        item["request"]["body"] = {"mode": "raw", "raw": json.dumps(body, ensure_ascii=False, indent=2),
                                   "options": {"raw": {"language": "json"}}}
    if auth:
        item["request"]["auth"] = {"type": "bearer", "bearer": [{"key": "token", "value": "{{" + token + "}}", "type": "string"}]}
    else:
        item["request"]["auth"] = {"type": "noauth"}
    if tests:
        item["event"] = [{"listen": "test", "script": {"type": "text/javascript", "exec": tests}}]
    return item


def status_test(code):
    return [f"pm.test('status {code}', () => pm.response.to.have.status({code}));"]


def save(variable, expression, code=200):
    return [f"pm.test('status {code}', () => pm.response.to.have.status({code}));",
            f"pm.collectionVariables.set('{variable}', {expression});"]


APP = "/applications/{{application_id}}"
COLLECTION = {
    "info": {
        "name": "Умный кредитный кабинет: основные запросы",
        "description": "Путь заявки от входа до выдачи и кабинет сотрудника. Перед запуском задайте переменную demo_password "
                       "(DEMO_PASSWORD из .env). Запросы выполняйте сверху вниз. client_login: demo01…demo12@alfa-demo.test; "
                       "demo07 показывает сбой ФНС и «Повторить проверку».",
        "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
    "variable": [
        {"key": "base_url", "value": "http://localhost:8000"},
        {"key": "demo_password", "value": ""},
        {"key": "client_login", "value": "demo01@alfa-demo.test"},
        {"key": "bank_login", "value": "manager01@alfa-demo.test"},
        {"key": "token", "value": ""}, {"key": "bank_token", "value": ""}, {"key": "application_id", "value": ""}],
    "item": [
        {"name": "1. Вход", "item": [
            request("Вход клиента", "POST", "/auth/login", {"username": "{{client_login}}", "password": "{{demo_password}}"},
                    auth=False, tests=save("token", "pm.response.json().access_token")),
            request("Вход сотрудника", "POST", "/auth/login", {"username": "{{bank_login}}", "password": "{{demo_password}}"},
                    auth=False, tests=save("bank_token", "pm.response.json().access_token"))]},
        {"name": "2. Профиль и каталог", "item": [
            request("Кто я и какая компания (из досье банка)", "GET", "/me", tests=status_test(200)),
            request("Каталог продуктов", "GET", "/products", auth=False, tests=status_test(200)),
            request("Предварительные лимиты по оборотам", "GET", "/me/offers", tests=status_test(200))]},
        {"name": "3. Заявка клиента", "item": [
            request("Создать черновик (компания из входа)", "POST", "/applications",
                    {"product_id": "OBOR", "amount": "10000000.00", "term_months": 24, "purpose": "Пополнение оборотных средств"},
                    tests=save("application_id", "pm.response.json().id", 201)),
            request("Изменить черновик", "PATCH", APP, {"amount": "8000000.00"}, tests=status_test(200)),
            request("Отправить без согласия (422)", "POST", APP + "/submit", {"consent_bki": False}, tests=status_test(422)),
            request("Отправить с согласием на запрос в БКИ", "POST", APP + "/submit", {"consent_bki": True}, tests=status_test(200),
                    description="Ответ приходит сразу, этапы идут в фоне: опрашивайте «Статус заявки», пока next_action = wait_check."),
            request("Статус заявки и журнал этапов", "GET", APP, tests=status_test(200)),
            request("Повторить проверку после сбоя источника", "POST", APP + "/retry", tests=status_test(200),
                    description="Нужен, если next_action = retry_check (например, у demo07)."),
            request("Ответить на дозапрос", "POST", APP + "/info", {"has_bank_statement": True, "has_financial_statements": True},
                    description="Только если статус info_requested (например, у demo03). Передаются ровно запрошенные поля."),
            request("Принять условия", "POST", APP + "/accept", tests=status_test(200)),
            request("Отказаться от предложения", "POST", APP + "/decline"),
            request("Подписать (код 1234)", "POST", APP + "/sign", {"code": "1234"}, tests=status_test(200)),
            request("Мои заявки", "GET", "/applications?limit=20&offset=0", tests=status_test(200))]},
        {"name": "4. Ассистент", "item": [
            request("Статус ассистента", "GET", "/assistant/status", auth=False, tests=status_test(200)),
            request("Вопрос по заявке", "POST", APP + "/assistant",
                    {"messages": [{"role": "user", "content": "Сколько я буду платить в месяц?"}]}, tests=status_test(200))]},
        {"name": "5. Кабинет сотрудника", "item": [
            request("Очередь: ждут решения", "GET", "/bank/applications?status=manual_review&limit=20", token="bank_token", tests=status_test(200)),
            request("Карточка заявки: снимок, источники, журнал", "GET", "/bank" + APP, token="bank_token", tests=status_test(200)),
            request("Решение: встречное предложение", "POST", "/bank" + APP + "/decision",
                    {"outcome": "counter_offer", "approved_amount": "2000000.00", "term_months": 24, "rate": 20,
                     "reasons": ["Условия проверены сотрудником"], "comment": "Внутренняя проверка"},
                    token="bank_token", description="Только для заявки в manual_review (например, у demo11).")]}]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if the saved collection differs from this script")
    args = parser.parse_args()
    text = json.dumps(COLLECTION, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("Saved Postman collection differs. Run: python scripts/export_postman.py", file=sys.stderr)
            return 1
        print("Postman collection is up to date.")
        return 0
    OUT.write_text(text, encoding="utf-8")
    print("Postman collection exported.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
