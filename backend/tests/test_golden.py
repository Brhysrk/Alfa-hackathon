"""Решения по 12 демо-персонажам не должны меняться при рефакторинге расчёта.

Эталон снят скриптом scripts/make_golden.py с версии, где признаки считались прямо из CSV.
Если расчёт или правила менялись намеренно, пересоздайте файл и опишите причину в коммите.
"""
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from golden_flow import PERSONAS, run_persona
from test_api import settings  # noqa: F401 - фикстура

GOLDEN = json.loads((Path(__file__).parent / "golden/personas.json").read_text(encoding="utf-8"))


def test_golden_covers_all_personas():
    assert set(GOLDEN) == set(PERSONAS) and len(GOLDEN) == 12


@pytest.mark.parametrize("key", sorted(PERSONAS))
def test_persona_matches_golden(settings, key):  # noqa: F811
    with TestClient(create_app(settings)) as client:
        actual = json.loads(json.dumps(run_persona(client, settings.demo_password, key)))
    assert actual == GOLDEN[key]
