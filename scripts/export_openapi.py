"""Export the API contract without starting a server, opening a DB or loading secrets."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if the saved schema differs from the API")
    parser.add_argument("--output", type=Path, default=ROOT / "docs/openapi.json")
    args = parser.parse_args()
    app = create_app(Settings(database_url="sqlite://", secret_key="schema-export-only-unused-secret-key",
                              demo_password="schema-export-only-unused-password"))
    try:
        schema = json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n"
    finally:
        app.state.engine.dispose()
    if args.check:
        if not args.output.exists() or args.output.read_text(encoding="utf-8") != schema:
            print("Saved OpenAPI differs from the API. Run: python scripts/export_openapi.py", file=sys.stderr)
            return 1
        print("OpenAPI is up to date.")
        return 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(schema, encoding="utf-8")
    print("OpenAPI exported.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
