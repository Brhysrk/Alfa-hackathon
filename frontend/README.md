# Интерфейс кредитного кабинета

React-приложение включает кабинет клиента и рабочее место сотрудника банка. Полный запуск описан в [корневом README](../README.md), сценарии показа - в [demo-guide](../docs/demo-guide.md).

Нужны Node.js 22.13+ и pnpm 11.25.0. Сначала запустите backend на порту 8000, затем выполните команды из каталога `frontend`.

Linux и macOS:

```sh
npx --yes pnpm@11.25.0 install --frozen-lockfile
VITE_USE_MOCKS=false VITE_API_URL=http://localhost:8000 npx --yes pnpm@11.25.0 dev --host 127.0.0.1 --port 5173 --strictPort
```

Windows PowerShell:

```powershell
npx --yes pnpm@11.25.0 install --frozen-lockfile
$env:VITE_USE_MOCKS = "false"
$env:VITE_API_URL = "http://localhost:8000"
npx --yes pnpm@11.25.0 dev --host 127.0.0.1 --port 5173 --strictPort
```

Откройте http://localhost:5173. Пароль аккаунтов - `DEMO_PASSWORD` из серверного `.env`. После обновления страницы сохраняются вход и открытый экран, пока токен действителен.

Без переопределения `VITE_USE_MOCKS` файл `.env.development` включает заглушки с паролем `demo`. Отличия этого режима описаны в [слое API](src/api/README.md), экраны - в [frontend.md](../docs/frontend.md).

Проверки из каталога `frontend`:

```sh
npx --yes pnpm@11.25.0 build
npx --yes pnpm@11.25.0 lint
```
