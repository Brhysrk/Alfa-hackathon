"""Start backend using the project's generated .env, without exposing credentials."""
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
path = root / '.env'
if not path.exists():
    subprocess.run([sys.executable, str(root/'scripts/init_env.py')], check=True)
env = dict(os.environ)
for line in path.read_text(encoding="utf-8").splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=',1)
        env[key] = value
raise SystemExit(subprocess.call([sys.executable,'-m','uvicorn','app.main:create_app','--factory',
                                 '--host','127.0.0.1','--port','8000'],cwd=root/'backend',env=env))
