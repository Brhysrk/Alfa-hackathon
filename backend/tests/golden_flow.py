"""Сквозной прогон демо-персонажей через HTTP API. Общий для scripts/make_golden.py и test_golden.py.

Типовая заявка персонажа берётся из исходных синтетических файлов, а не из API: так прогон
работает и до, и после изменения API выдачи данных о компании.
"""
import csv
import json
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import Evaluation

SYN = Path(__file__).resolve().parents[2] / "ml/data/synthetic"


def _load():
    personas = json.loads((SYN / "demo_personas.json").read_text(encoding="utf-8"))
    with (SYN / "applications.csv").open(encoding="utf-8") as file:
        baseline = {}
        for row in csv.DictReader(file):
            baseline.setdefault(row["inn"], row)
    result = {}
    for p in personas:
        row = baseline[p["inn"]]
        result[p["key"]] = {"login": p["login"], "payload": {
            "inn": p["inn"], "product_id": row["product_id"], "amount": f"{float(row['amount']):.2f}",
            "term_months": int(row["term_m"]), "purpose": row["purpose"]}}
    return result


PERSONAS = _load()


def login(client, password, username):
    response = client.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def evaluations(client, application_id):
    with Session(client.app.state.engine) as session:
        rows = session.scalars(select(Evaluation).where(Evaluation.application_id == application_id).order_by(Evaluation.id)).all()
        return [{"features": e.features, "result": e.result, "decision": e.decision} for e in rows]


def info_answer(info_request, features):
    """Ответ клиента на дозапрос: подтверждает документы и называет выручку по оборотам счёта."""
    answer = {}
    for field in info_request["fields"]:
        if field["key"] == "declared_revenue":
            answer["declared_revenue"] = str(round(features["monthly_revenue"] * 12, 2))
        else:
            answer[field["key"]] = True
    return answer


def run_persona(client, password, key, submit_body={"consent_bki": True}):  # noqa: B006 - тело не меняется
    """Заявка персонажа от входа до решения (и повторной оценки после дозапроса), без побочных данных."""
    persona = PERSONAS[key]
    headers = login(client, password, persona["login"])
    created = client.post("/applications", headers=headers, json=persona["payload"])
    assert created.status_code == 201, created.text
    url = "/applications/" + created.json()["id"]
    submitted = client.post(url + "/submit", headers=headers, json=submit_body)
    assert submitted.status_code == 200, submitted.text
    if submitted.json()["next_action"] == "retry_check":  # сценарий сбоя источника: клиент повторяет проверку
        submitted = client.post(url + "/retry", headers=headers)
        assert submitted.status_code == 200, submitted.text
    outcome = {"status": submitted.json()["status"], "evaluations": evaluations(client, created.json()["id"])}
    if outcome["status"] == "info_requested":
        answer = info_answer(submitted.json()["info_request"], outcome["evaluations"][0]["features"])
        again = client.post(url + "/info", headers=headers, json=answer)
        assert again.status_code == 200, again.text
        outcome["after_info"] = {"status": again.json()["status"], "answer": answer,
                                 "evaluations": evaluations(client, created.json()["id"])}
    return outcome
