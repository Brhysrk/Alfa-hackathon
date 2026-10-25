"""Выкладывает демо в Hugging Face Space одной командой: создаёт Space, задаёт секреты, собирает и загружает образ.

Нужен токен Hugging Face с правом записи: `hf auth login` или переменная окружения HF_TOKEN. Пароль демо-учёток берётся
из переменной DEMO_PASSWORD, иначе генерируется и сохраняется в build/space-credentials.txt (каталог в .gitignore),
в вывод пароль не печатается. Для обновления кода без смены пароля и ключа запускайте с --code-only.

    python scripts/deploy_space.py [--name alfa-credit] [--private] [--code-only] [--dry-run]
"""
import argparse
import os
import secrets
import subprocess
import sys
from pathlib import Path

try:
    from huggingface_hub import HfApi
except ModuleNotFoundError as exc:
    if exc.name != "huggingface_hub":
        raise
    sys.exit("Установите инструмент развёртывания: python -m pip install -r deploy/requirements.txt")

ROOT = Path(__file__).resolve().parents[1]
SPACE_DIR = ROOT / "build" / "space"
CREDENTIALS = ROOT / "build" / "space-credentials.txt"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="alfa-credit", help="имя Space (без логина)")
    parser.add_argument("--private", action="store_true", help="закрытый Space: ссылка не откроется без входа в аккаунт")
    parser.add_argument("--code-only", action="store_true", help="обновить только код: пароль и ключ не менять")
    parser.add_argument("--dry-run", action="store_true", help="только собрать каталог и проверить вход")
    args = parser.parse_args()

    api = HfApi()
    try:
        user = api.whoami()["name"]
    except Exception as exc:  # noqa: BLE001 - любая ошибка входа: токена нет или он недействителен
        sys.exit(f"Не удалось войти в Hugging Face ({type(exc).__name__}). Выполните `hf auth login` или задайте HF_TOKEN.")
    repo_id = f"{user}/{args.name}"
    print(f"Аккаунт: {user}, Space: {repo_id}")

    subprocess.run([sys.executable, str(ROOT / "scripts/build_space.py")], check=True)
    if args.dry_run:
        print("dry-run: каталог собран, вход выполнен, ничего не загружено.")
        return

    api.create_repo(repo_id, repo_type="space", space_sdk="docker", private=args.private, exist_ok=True)
    if not args.code_only:
        password = os.environ.get("DEMO_PASSWORD")
        if not password:
            password = secrets.token_hex(12)
            CREDENTIALS.parent.mkdir(exist_ok=True)
            CREDENTIALS.write_text(f"DEMO_PASSWORD={password}\n", encoding="utf-8")
            print(f"Пароль демо-учёток сгенерирован и сохранён в {CREDENTIALS}")
        api.add_space_secret(repo_id, "DEMO_PASSWORD", password)
        api.add_space_secret(repo_id, "SECRET_KEY", secrets.token_hex(32))
    api.upload_folder(repo_id=repo_id, repo_type="space", folder_path=str(SPACE_DIR),
                      commit_message="Deploy feature/pipeline-integrations")
    host = f"{user}-{args.name}".lower().replace("_", "-")
    print(f"Загружено. Сборка идёт на стороне Hugging Face (3-6 минут): https://huggingface.co/spaces/{repo_id}")
    print(f"Адрес сайта после сборки: https://{host}.hf.space")


if __name__ == "__main__":
    main()
