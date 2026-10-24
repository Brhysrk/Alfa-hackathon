"""Общие помощники тестов: вход под персонажем, создание и отправка заявок, шпион за источниками."""
import copy
import threading
import time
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


# 8 млн вместо типовых 10 млн: типовая заявка ideal получает встречное предложение (запас покрытия потоком 1,2), 8 млн одобряются
PAYLOAD = payload("ideal", amount="8000000.00")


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


def with_ports(settings, **ports):
    """Интеграции с подменёнными портами: with_ports(settings, bki=GatePort(...))."""
    base = build_mock_integrations(settings)
    return Integrations(**{name: ports.get(name, base.get(name)) for name in SOURCES})


class GatePort:
    """Источник, который держит запрос, пока тест его не отпустит: позволяет остановить запуск посреди этапа."""

    def __init__(self, real, wait=20):
        self.real, self.wait = real, wait
        self.entered, self.release = threading.Event(), threading.Event()

    def fetch(self, key, *, attempt=1, **context):
        self.entered.set()
        if not self.release.wait(self.wait):
            raise SourceUnavailable("тестовый барьер не отпущен")
        return self.real.fetch(key, attempt=attempt, **context)


class HookPort:
    """Источник, который перед ответом вызывает hook: так тест вмешивается в БД в середине запуска."""

    def __init__(self, real, hook):
        self.real, self.hook = real, hook

    def fetch(self, key, *, attempt=1, **context):
        self.hook()
        return self.real.fetch(key, attempt=attempt, **context)


class TamperPort:
    """Источник отдаёт ответ мока, изменённый функцией mutate(dict) -> dict. times: сколько первых ответов портить."""

    def __init__(self, real, mutate, times=None):
        self.real, self.mutate, self.times, self.calls = real, mutate, times, 0

    def fetch(self, key, *, attempt=1, **context):
        data = copy.deepcopy(self.real.fetch(key, attempt=attempt, **context))
        self.calls += 1
        return self.mutate(data) if self.times is None or self.calls <= self.times else data


def wait_for_status(client, url, headers, wanted, timeout=20):
    """Опрашивает заявку, пока она не придёт в один из статусов wanted. Возвращает её последнее состояние."""
    deadline = time.time() + timeout
    while True:
        current = client.get(url, headers=headers).json()
        if current["status"] in wanted or time.time() > deadline:
            return current
        time.sleep(0.02)
