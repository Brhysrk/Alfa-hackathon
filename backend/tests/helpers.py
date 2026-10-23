"""Общие помощники тестов: вход под персонажем, создание и отправка заявок, шпион за источниками."""
from app.integrations import SOURCES, Integrations, SourceUnavailable, build_mock_integrations
from app.pipeline.snapshot import Snapshot
from golden_flow import PERSONAS, login

PASSWORD = "test-password-long"
MANAGER = "manager01@alfa-demo.test"
CONSENT = {"consent_bki": True}


def auth(client, username="demo01@alfa-demo.test"):
    return login(client, PASSWORD, username)


def payload(key="ideal", **changes):
    """Типовая заявка персонажа. ИНН можно передать, но он должен быть ИНН его компании."""
    return {**PERSONAS[key]["payload"], **changes}


PAYLOAD = payload("ideal")


def create(client, headers, body=PAYLOAD):
    response = client.post("/applications", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return f"/applications/{response.json()['id']}"


def submit(client, headers, body=PAYLOAD, retry=True):
    url = create(client, headers, body)
    response = client.post(url + "/submit", headers=headers, json=CONSENT)
    assert response.status_code == 200, response.text
    if retry and response.json()["next_action"] == "retry_check":  # демо-сценарий сбоя источника
        response = client.post(url + "/retry", headers=headers)
        assert response.status_code == 200, response.text
    return url, response.json()


def as_persona(client, key, **changes):
    """Клиент входит как персонаж и отправляет его типовую заявку. Возвращает (url, заявка, заголовки)."""
    headers = auth(client, PERSONAS[key]["login"])
    url, application = submit(client, headers, payload(key, **changes))
    return url, application, headers


def snapshot_for(settings, key, integrations=None):
    """Снимок данных персонажа со всеми шестью источниками, как его собирает конвейер."""
    integrations = integrations or build_mock_integrations(settings)
    persona = PERSONAS[key]
    inn = persona["payload"]["inn"]
    responses = {"crm": integrations.crm.fetch(persona["login"])}
    for name in SOURCES:
        if name != "crm":
            context = {"consent_id": "test-consent"} if name == "bki" else {}
            responses[name] = integrations.get(name).fetch(inn, attempt=3, **context)
    return Snapshot(responses=responses)


class SpyPort:
    def __init__(self, name, real, calls, failures):
        self.name, self.real, self.calls, self.failures = name, real, calls, failures

    def fetch(self, key, *, attempt=1, **context):
        self.calls.append((self.name, key, attempt))
        if self.failures.get(self.name, 0) > 0:
            self.failures[self.name] -= 1
            raise SourceUnavailable(f"{self.name}: тестовый сбой")
        return self.real.fetch(key, attempt=attempt, **context)


def spy_integrations(settings, failures=None):
    """Интеграции с журналом вызовов и управляемыми сбоями: failures = {"bki": 2} — два сбоя подряд."""
    real, calls, failures = build_mock_integrations(settings), [], dict(failures or {})
    return Integrations(**{name: SpyPort(name, real.get(name), calls, failures) for name in SOURCES}), calls, failures
