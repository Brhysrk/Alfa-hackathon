"""Собирает каталог для Hugging Face Space (Docker SDK): build/space.

Внутри: Dockerfile и конфиги из deploy/space, backend, ml (код скоркарты, модель и синтетические данные) и
уже собранный frontend (VITE_API_URL=/api, без заглушек), поэтому сборка образа на стороне HF не ставит npm-пакеты.
Каталог не содержит .env и секретов: пароль и ключ задаются секретами Space.

    python scripts/build_space.py            собрать build/space
    hf upload <user>/<space> build/space . --repo-type space     выложить (нужен токен HF)
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build" / "space"
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "*.db", ".pytest_cache", "tests")


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    for item in (ROOT / "deploy/space").iterdir():
        # Windows-checkout с CRLF ломает `#!/bin/bash` в контейнере: в образ файлы идут только с LF
        (OUT / item.name).write_bytes(item.read_bytes().replace(b"\r\n", b"\n"))
    (OUT / "backend").mkdir()
    shutil.copy2(ROOT / "backend/requirements.txt", OUT / "backend/requirements.txt")
    shutil.copytree(ROOT / "backend/app", OUT / "backend/app", ignore=SKIP)
    shutil.copytree(ROOT / "ml/scoring", OUT / "ml/scoring", ignore=SKIP)
    shutil.copytree(ROOT / "ml/data/synthetic", OUT / "ml/data/synthetic", ignore=shutil.ignore_patterns("api"))
    env = {**os.environ, "VITE_API_URL": "/api", "VITE_USE_MOCKS": "false"}
    vite = ROOT / "frontend/node_modules/.bin" / ("vite.CMD" if sys.platform == "win32" else "vite")
    if not vite.exists():
        sys.exit("Сначала установите зависимости: cd frontend && pnpm install --frozen-lockfile")
    subprocess.run([str(vite), "build", "--outDir", str(OUT / "site"), "--emptyOutDir"], cwd=ROOT / "frontend", env=env, check=True)
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6
    print(f"Готово: {OUT} ({size:.0f} МБ). Проверка: docker build -t alfa-space {OUT}")


if __name__ == "__main__":
    main()
