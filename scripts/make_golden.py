"""Пишет эталон решений для 12 демо-персонажей: backend/tests/golden/personas.json.

Эталон снимается с работающего API: признаки, оценка скоркарты и решение по каждой заявке, включая
повторную оценку после дозапроса. Тест test_golden.py сравнивает с ним текущий код, поэтому любой
рефакторинг расчёта должен оставлять файл без изменений. Запуск (из корня репозитория):
    python scripts/make_golden.py
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend/tests"))

from fastapi.testclient import TestClient  # noqa: E402
from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from golden_flow import run_persona, PERSONAS  # noqa: E402

OUT = ROOT / "backend/tests/golden/personas.json"


def main():
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(f"sqlite:///{tmp}/golden.db", "s" * 40, "golden-password-long")
        golden = {}
        with TestClient(create_app(settings)) as client:
            for key in PERSONAS:
                golden[key] = run_persona(client, settings.demo_password, key)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(golden, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    print("written", OUT, "personas:", len(golden))


if __name__ == "__main__":
    main()
