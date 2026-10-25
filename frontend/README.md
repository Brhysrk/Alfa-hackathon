# Интерфейс кредитного кабинета

React-приложение содержит клиентский кабинет и рабочее место сотрудника банка.
Для запуска всего проекта используйте [корневой README](../README.md),
порядок демонстрации описан в [сценарии проверки](../docs/demo-guide.md).

Нужны Node.js 22.13+ и pnpm 11.25.0. После запуска backend на порту 8000:

```sh
npx --yes pnpm@11.25.0 install --frozen-lockfile
VITE_USE_MOCKS=false VITE_API_URL=http://localhost:8000 npx --yes pnpm@11.25.0 dev --host 127.0.0.1 --port 5173 --strictPort
```

Откройте http://localhost:5173, пароль демо-аккаунтов возьмите из серверного .env. Обновление страницы сохраняет вход (токен в sessionStorage вкладки) и открытый экран (маршруты в адресе).
Если VITE_USE_MOCKS не переопределён, .env.development включает самостоятельные заглушки.
Конфигурация настоящего API и отличия заглушек описаны в [слое API](src/api/README.md),
обзор экранов и ограничения — в [документации frontend](../docs/frontend.md).

```sh
npx --yes pnpm@11.25.0 build
npx --yes pnpm@11.25.0 lint
```
