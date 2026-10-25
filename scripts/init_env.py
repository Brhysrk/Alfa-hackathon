"""Generate local demo credentials; never overwrite an existing .env."""
import secrets
from pathlib import Path

path = Path(__file__).resolve().parents[1] / ".env"
with path.open("x") as file:
    file.write(f"POSTGRES_PASSWORD={secrets.token_hex(24)}\n"
               f"SECRET_KEY={secrets.token_hex(32)}\n"
               f"DEMO_PASSWORD={secrets.token_hex(12)}\n"
               "CORS_ORIGIN=http://localhost:5173\n"
               "LLM_BASE_URL=\nLLM_API_KEY=\nLLM_MODEL=\nLLM_TIMEOUT=60\nLLM_REASONING_EFFORT=none\n")
path.chmod(0o600)
print("Created .env. Demo login password is stored in DEMO_PASSWORD.")
