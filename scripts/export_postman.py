"""Собирает Postman-коллекцию основных запросов: docs/alfa-credit-cabinet.postman_collection.json.

Коллекция состоит из независимых сценариев (папок). Каждая папка сама входит под нужной учёткой, создаёт
свою заявку и доводит её до конца, поэтому любую можно запустить отдельно в Collection Runner или вручную
сверху вниз внутри папки. Фоновая обработка заявки ждётся опросом: запрос «Статус заявки» повторяется
(`pm.execution.setNextRequest`), пока next_action = wait_check. Токены и номер заявки сохраняются в переменные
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


def outcome_test(statuses, next_action=None):
    """Проверка исхода после опроса: статус из списка (и, если нужно, ожидаемое next_action)."""
    lines = ["const app = pm.response.json();",
             f"pm.test('status {" / ".join(statuses)}', () => pm.expect(app.status).to.be.oneOf({json.dumps(statuses)}));"]
    if next_action:
        lines.append(f"pm.test('next_action {next_action}', () => pm.expect(app.next_action).to.eql('{next_action}'));")
    return lines


def poll(statuses, next_action=None, name="Статус заявки: ждём окончания проверки", token="token"):
    """Опрос заявки, пока идёт фоновая проверка (next_action = wait_check), затем проверка исхода."""
    tests = ["const app = pm.response.json();",
             "const tries = Number(pm.collectionVariables.get('polls') || 0);",
             "if (app.next_action === 'wait_check' && tries < 40) {",
             "  pm.collectionVariables.set('polls', tries + 1);",
             "  setTimeout(() => {}, 1000);",
             "  pm.execution.setNextRequest(pm.info.requestName);",
             "} else {",
             "  pm.collectionVariables.set('polls', 0);"]
    tests += ["  " + line for line in outcome_test(statuses, next_action)[1:]]
    tests.append("}")
    return request(name, "GET", APP, tests=tests, token=token,
                   description="Повторяется сам, пока заявка обрабатывается в фоне (next_action = wait_check, не больше 40 раз).")


APP = "/applications/{{application_id}}"


def login(name, who, password="{{demo_password}}", variable="token"):
    return request(name, "POST", "/auth/login", {"username": who, "password": password}, auth=False,
                   tests=save(variable, "pm.response.json().access_token"))


def create(product, amount, term, purpose):
    return request("Создать черновик (компания берётся из входа)", "POST", "/applications",
                   {"product_id": product, "amount": amount, "term_months": term, "purpose": purpose},
                   tests=save("application_id", "pm.response.json().id", 201))


def submit(description=""):
    return request("Отправить с согласием на запрос в БКИ", "POST", APP + "/submit", {"consent_bki": True},
                   tests=status_test(200), description=description)


COLLECTION = {
    "info": {
        "name": "Умный кредитный кабинет: основные запросы",
        "description": "Независимые сценарии: у каждой папки свой вход, своя заявка и свой ожидаемый исход, поэтому порядок "
                       "папок не важен. Перед запуском задайте переменную demo_password (DEMO_PASSWORD из .env). "
                       "Внутри папки запросы идут сверху вниз; «Статус заявки» повторяется сам, пока идёт фоновая проверка. "
                       "Исходы указаны для политики demo-0.5.0: при её изменении (backend/app/policies/demo.json) "
                       "ожидания тестов в запросах нужно обновить. Сценарии A и E выдают кредит и тем самым расходуют лимит клиента "
                       "(принятые и выданные кредиты учитываются вместе с БКИ), поэтому повторный запуск на той же базе даст другой "
                       "исход: для повтора сбросьте базу стенда или войдите под другой учёткой.",
        "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
    "variable": [
        {"key": "base_url", "value": "http://localhost:8000"},
        {"key": "demo_password", "value": ""},
        {"key": "token", "value": ""}, {"key": "bank_token", "value": ""},
        {"key": "application_id", "value": ""}, {"key": "polls", "value": "0"}],
    "item": [
        {"name": "0. Справочники без входа", "item": [
            request("Состояние сервиса", "GET", "/health", auth=False, tests=status_test(200)),
            request("Каталог продуктов", "GET", "/products", auth=False, tests=status_test(200)),
            request("Статус ассистента", "GET", "/assistant/status", auth=False, tests=status_test(200))]},
        {"name": "A. Одобрение и выдача (demo01, 8 млн; расходует лимит)", "item": [
            login("Вход клиента demo01", "demo01@alfa-demo.test"),
            request("Кто я и какая компания (из досье банка)", "GET", "/me", tests=status_test(200)),
            request("Предварительные лимиты по оборотам и денежному потоку", "GET", "/me/offers", tests=status_test(200)),
            create("OBOR", "10000000.00", 24, "Пополнение оборотных средств"),
            request("Изменить черновик: 8 млн", "PATCH", APP, {"amount": "8000000.00"}, tests=status_test(200),
                    description="10 млн по политике demo-0.5.0 получают встречное предложение (см. сценарий B), 8 млн одобряются."),
            request("Отправить без согласия (422)", "POST", APP + "/submit", {"consent_bki": False}, tests=status_test(422)),
            submit("Ответ приходит сразу, этапы идут в фоне."),
            poll(["approved"], "accept_or_decline"),
            request("Принять условия", "POST", APP + "/accept", tests=status_test(200)),
            request("Подписать (код 1234)", "POST", APP + "/sign", {"code": "1234"}, tests=status_test(200)),
            request("Мои заявки", "GET", "/applications?limit=20&offset=0", tests=status_test(200)),
            request("Вопрос ассистенту", "POST", APP + "/assistant",
                    {"messages": [{"role": "user", "content": "Сколько я буду платить в месяц?"}]}, tests=status_test(200))]},
        {"name": "B. Отказ по денежному потоку (demo02)", "item": [
            login("Вход клиента demo02", "demo02@alfa-demo.test"),
            create("OBOR", "15000000.00", 12, "Пополнение оборотных средств"),
            submit(),
            poll(["rejected"], "none"),
            request("Причины отказа в журнале этапов", "GET", APP, tests=status_test(200),
                    description="Платёж по кредитам в других банках (45 тыс. ₽) больше доступного денежного потока (42,7 тыс. ₽): "
                                "подтверждённая нехватка потока означает отказ, встречное предложение не строится.")]},
        {"name": "C. Дозапрос данных (demo03)", "item": [
            login("Вход клиента demo03", "demo03@alfa-demo.test"),
            create("OBOR", "5000000.00", 18, "Закупка товара и сырья"),
            submit("БКИ при первом запросе не отвечает: проверка повторяет запрос сама."),
            poll(["info_requested"], "provide_info"),
            request("Ответить на дозапрос", "POST", APP + "/info", {"has_bank_statement": True, "has_financial_statements": True},
                    tests=status_test(200), description="Передаются ровно запрошенные поля (info_request.fields)."),
            poll(["approved", "counter_offer", "rejected", "manual_review"], name="Статус заявки после дозапроса")]},
        {"name": "D. Сбой источника и повтор проверки (demo08)", "item": [
            login("Вход клиента demo08", "demo08@alfa-demo.test"),
            create("INV", "25000000.00", 60, "Покупка оборудования"),
            submit("ФНС недоступна: проверка остановится, заявка останется в submitted."),
            poll(["submitted"], "retry_check", name="Статус: проверка остановилась"),
            request("Повторить проверку", "POST", APP + "/retry", tests=status_test(200),
                    description="Запрашиваются только недостающие источники, полученные ответы берутся из снимка."),
            poll(["counter_offer"], "accept_or_decline", name="Статус заявки после повтора"),
            request("Отказаться от предложения", "POST", APP + "/decline", tests=status_test(200),
                    description="Предложение не резервирует лимит, поэтому сценарий можно повторять.")]},
        {"name": "E. Ручное решение сотрудника (demo06 + manager01; расходует лимит)", "item": [
            login("Вход клиента demo06", "demo06@alfa-demo.test"),
            create("EXP", "150000.00", 12, "Закупка товара"),
            submit(),
            poll(["manual_review"], "wait_review"),
            login("Вход сотрудника", "manager01@alfa-demo.test", variable="bank_token"),
            request("Очередь: ждут решения", "GET", "/bank/applications?status=manual_review&limit=20", token="bank_token",
                    tests=status_test(200)),
            request("Карточка: снимок, источники, применимость модели, журнал", "GET", "/bank" + APP, token="bank_token",
                    tests=status_test(200)),
            request("Решение: одобрить 150 000 ₽ на 12 мес. под 28%", "POST", "/bank" + APP + "/decision",
                    {"outcome": "approved", "approved_amount": "150000.00", "term_months": 12, "rate": 28,
                     "reasons": ["Сведения проверены кредитным специалистом"], "comment": "Внутренняя проверка завершена"},
                    token="bank_token", tests=status_test(200),
                    description="Платёж должен помещаться в допустимую нагрузку (доля оборота и покрытие потоком). Для заявки вне "
                                "популяции модели (массовый адрес) добавьте поле population_exception (не короче 20 символов); "
                                "при ограничении по счёту одобрение невозможно, пока данные не обновлены."),
            request("Статус заявки глазами клиента", "GET", APP, tests=outcome_test(["approved"], "accept_or_decline")),
            request("Принять условия", "POST", APP + "/accept", tests=status_test(200)),
            request("Подписать (код 1234)", "POST", APP + "/sign", {"code": "1234"}, tests=status_test(200))]},
        {"name": "F. По ситуации (не часть сквозных сценариев)", "item": [
            login("Вход клиента demo01", "demo01@alfa-demo.test"),
            request("Продолжить заявку прошлой версии: согласие и пересчёт", "POST", APP + "/continue", {"consent_bki": True},
                    description="Для заявки, созданной до версии 0.5 (в списке consent_required = true). У обычной заявки ответ 409: "
                                "продолжение не требуется. Подставьте её id в переменную application_id."),
            login("Вход сотрудника", "manager01@alfa-demo.test", variable="bank_token"),
            request("Свежие данные источников и пересчёт заявки", "POST", "/bank" + APP + "/refresh-data", token="bank_token",
                    description="Для заявки в manual_review: источники запрашиваются заново, заявка пересчитывается и снова приходит "
                                "на ручной разбор. Нужен, чтобы подтвердить снятие ограничения по счёту (account_suspended), пока оно "
                                "блокирует одобрение. Подставьте id заявки в application_id."),
            request("Решение вне популяции модели (массовый адрес)", "POST", "/bank" + APP + "/decision",
                    {"outcome": "approved", "approved_amount": "150000.00", "term_months": 12, "rate": 28,
                     "reasons": ["Сведения проверены кредитным специалистом"], "comment": "Внутренняя проверка завершена",
                     "population_exception": "Адрес подтверждён договором аренды и выпиской из ЕГРН"},
                    token="bank_token",
                    description="population_exception (не короче 20 символов) нужен, когда у компании массовый адрес: модель для таких "
                                "заявок не валидирована, основание сохраняется в аудите решения.")]}]}


def number_requests(collection):
    """Имена запросов уникальны во всей коллекции: `setNextRequest(name)` при полном запуске ищет запрос по имени среди
    всех папок и выбрал бы последнее совпадение, поэтому повторяющееся имя опроса уводило бы в чужую папку."""
    for folder in collection["item"]:
        prefix = folder["name"].split(".")[0]
        for number, item in enumerate(folder["item"], 1):
            item["name"] = f"{prefix}{number}. {item['name']}"
    names = [item["name"] for folder in collection["item"] for item in folder["item"]]
    assert len(names) == len(set(names)), "request names must be unique"


number_requests(COLLECTION)


# Descriptions reviewed alongside the documentation. Request behavior is unchanged.
COLLECTION["info"]["description"] = 'Сначала задайте base_url (локально http://localhost:8000, через frontend - адрес с /api) и demo_password (DEMO_PASSWORD из серверного .env). Папки A–E - самостоятельные сценарии: каждая входит нужным пользователем и создаёт свою заявку. Внутри папки выполняйте запросы сверху вниз. В Collection Runner запросы статуса повторяются автоматически; при ручном Send опрос нужно повторять самостоятельно. Папка 0 содержит общедоступные справочники. Папка F - отдельные примеры для подходящих заявок, её не нужно запускать целиком вместе с A–E. Исходы рассчитаны на политику demo-0.5.0 и чистую базу. Сценарии A и E выдают кредиты и уменьшают свободный лимит клиента. Для точного повтора нужна отдельная чистая база; другая учётная запись будет иметь свои условия и ожидаемый исход. При изменении политики обновите ожидания проверок.'
_REVIEWED_DESCRIPTIONS = {'A5. Изменить черновик: 8 млн': 'При 10 млн ₽ политика demo-0.5.0 даст встречное предложение. Здесь уменьшаем сумму до 8 млн ₽, чтобы получить одобрение.', 'A8. Статус заявки: ждём окончания проверки': 'В Collection Runner повторяется, пока next_action = wait_check, с паузой 1 секунда и лимитом 40 повторов. При ручном Send повторите запрос самостоятельно, затем проверьте ожидаемый статус.', 'B4. Статус заявки: ждём окончания проверки': 'В Collection Runner повторяется, пока next_action = wait_check, с паузой 1 секунда и лимитом 40 повторов. При ручном Send повторите запрос самостоятельно, затем проверьте ожидаемый статус.', 'B5. Причины отказа в журнале этапов': 'Чистый поток 42 724 ₽ в месяц после запаса покрытия 1,2 даёт 35 603 ₽. Платёж по БКИ - 45 000 ₽: для нового кредита остаётся −9 397 ₽. Даже минимальная сумма продукта не проходит, поэтому ожидается отказ.', 'C4. Статус заявки: ждём окончания проверки': 'В Collection Runner повторяется, пока next_action = wait_check, с паузой 1 секунда и лимитом 40 повторов. При ручном Send повторите запрос самостоятельно, затем проверьте ожидаемый статус.', 'C6. Статус заявки после дозапроса': 'В Collection Runner повторяется, пока next_action = wait_check, с паузой 1 секунда и лимитом 40 повторов. При ручном Send повторите запрос самостоятельно, затем проверьте ожидаемый статус.', 'D4. Статус: проверка остановилась': 'В Collection Runner повторяется, пока next_action = wait_check, с паузой 1 секунда и лимитом 40 повторов. При ручном Send повторите запрос самостоятельно, затем проверьте ожидаемый статус.', 'D6. Статус заявки после повтора': 'В Collection Runner повторяется, пока next_action = wait_check, с паузой 1 секунда и лимитом 40 повторов. При ручном Send повторите запрос самостоятельно, затем проверьте ожидаемый статус.', 'D7. Отказаться от предложения': 'Отказ переводит заявку в cancelled. Поскольку предложение не принималось и кредит не выдавался, лимит клиента остаётся свободным; сценарий можно повторить.', 'E4. Статус заявки: ждём окончания проверки': 'В Collection Runner повторяется, пока next_action = wait_check, с паузой 1 секунда и лимитом 40 повторов. При ручном Send повторите запрос самостоятельно, затем проверьте ожидаемый статус.', 'F2. Продолжить заявку прошлой версии: согласие и пересчёт': 'Пример для заявки прежней версии в manual_review, approved или counter_offer. Если согласия нет, передайте consent_bki: true; при уже сохранённом согласии и recalculation_required: true достаточно {}. У актуальной заявки ответ 409. Войдите владельцем заявки и задайте её ID в application_id.', 'F4. Свежие данные источников и пересчёт заявки': 'Для заявки в manual_review с сохранённым согласием. Источники, кроме CRM, запрашиваются заново, затем повторяются скоринг и правила. Итог может измениться. Запрос позволяет проверить снятие account_suspended; сам флаг он не снимает. Подставьте ID подходящей заявки в application_id.'}
for _folder in COLLECTION["item"]:
    for _item in _folder["item"]:
        if _item["name"] in _REVIEWED_DESCRIPTIONS:
            _item["request"]["description"] = _REVIEWED_DESCRIPTIONS[_item["name"]]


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
