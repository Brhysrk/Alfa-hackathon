# Развёртывание демо

Демо работает на компьютере команды: Docker Compose поднимает backend, frontend и PostgreSQL, а туннель Tuna открывает сайт по
постоянному адресу **https://quick-plover-7453.a.tuna.free**. Пароль всех демо-учёток: `3a7cc727ac426458fa3b0c8d`. Ограничения попыток входа нет,
поэтому ссылку и пароль знают только команда и организаторы.

Tuna даёт бесплатный постоянный поддомен и туннели без ограничения времени. Для новых бесплатных адресов используется зона
`a.tuna.free`; при первом заходе браузер один раз показывает предупреждение. Подробнее: [HTTP-туннели Tuna](https://tuna.am/docs/tunnels/http/).
Сайт доступен, пока работают компьютер, Docker и туннель.

## Запуск стенда

1. Скачайте клиент из [официального архива](https://releases.tuna.am/tuna/latest/tuna_windows_amd64.zip), распакуйте и выполните `tuna login`.
2. Узнайте свой постоянный поддомен в кабинете Tuna или в выводе `tuna http 5173`. Для закреплённого адреса укажите его явно: `tuna http 5173 --subdomain=<поддомен>`.
3. Из корня проекта создайте `.env`, если его ещё нет, задайте в нём `DEMO_PASSWORD` и поднимите стенд:

   ```powershell
   python scripts/init_env.py
   docker compose up --build -d --wait
   curl.exe http://localhost:5173/api/health
   ```

Для длительного показа запустите туннель отдельным контейнером в сети Compose. Сохраните токен Tuna и поддомен в файле вне репозитория,
например `E:\alfa\tools\tuna.env`:

```dotenv
TUNA_TOKEN=<токен из аккаунта Tuna>
TUNA_SUBDOMAIN=<поддомен без зоны>
```

Имя сети покажет `docker network ls`; для стандартного проекта Compose оно имеет вид `<проект>_default`. Затем:

```powershell
docker run -d --name alfa-tuna --restart unless-stopped `
  --network <проект>_default --env-file E:\alfa\tools\tuna.env `
  yuccastream/tuna:latest http frontend:80 --inspect=false
```

У контейнеров стенда в `compose.yaml` политика перезапуска не задана. Чтобы они запускались после перезапуска Docker, выполните:

```powershell
docker compose ps -q | ForEach-Object { docker update --restart unless-stopped $_ }
```

Эту команду нужно повторять после пересоздания контейнеров (`docker compose up` с изменениями).
В Docker Desktop включите запуск при входе в систему. Если компьютер работает без присмотра, отключите сон от сети: `powercfg /change standby-timeout-ac 0`.
Контейнер `alfa-tuna` не управляется через `docker compose down`; если пересоздаёте сеть Compose, пересоздайте и его той же командой.

## Модель ассистента

Ассистент использует Qwen3.5-9B, запущенную в LM Studio на этом же компьютере. Сведения о модели и лицензии:
[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md#языковая-модель). Чтобы ассистент отвечал моделью:

1. В LM Studio скачайте `lmstudio-community/Qwen3.5-9B-GGUF` (файл `Qwen3.5-9B-Q4_K_M.gguf`), запустите локальный сервер на порту 1234
   и загрузите модель под именем `qwen3.5-9b`. Из командной строки (утилита `lms` ставится вместе с LM Studio):

   ```powershell
   lms server start --port 1234
   lms load qwen/qwen3.5-9b --identifier qwen3.5-9b --context-length 8192 --gpu max -y
   ```

   Модель занимает около 6,5 ГБ памяти. После перезагрузки компьютера сервер и модель нужно запустить заново.
2. В `.env` задайте:

   ```dotenv
   LLM_BASE_URL=http://host.docker.internal:1234/v1
   LLM_MODEL=qwen3.5-9b
   ```

3. Пересоздайте backend: `docker compose up -d backend`, затем снова выполните команду с `docker update` выше.

Контейнер обращается к LM Studio по адресу `host.docker.internal`, ключ API не нужен. Если LM Studio выключен, ассистент отвечает
готовыми пояснениями: заявки и решения от этого не зависят. Текущий режим показывает `GET /api/assistant/status`.

## Проверка после запуска

Запросите `https://<поддомен>.a.tuna.free/api/health`, затем войдите клиентом и сотрудником по [demo-guide](demo-guide.md).
Обновите страницу открытой заявки и убедитесь, что на экранах нет плашки «Режим заглушек».

Сквозной HTTP-прогон:

```powershell
$env:API_URL = "https://<поддомен>.a.tuna.free/api"
$env:DEMO_PASSWORD = "<пароль демо-учёток>"
python scripts/smoke.py
```

Прогон создаёт заявки и выдаёт демо-кредиты, поэтому расходует лимиты персонажей. После него и перед показом сбросьте базу:
отключите `alfa-tuna` от сети (`docker network disconnect <проект>_default alfa-tuna`), выполните `docker compose down -v` и
`docker compose up -d --wait`, подключите контейнер обратно (`docker network connect <проект>_default alfa-tuna`) и перезапустите его.
Не делайте этого, пока стендом пользуются другие участники.

Секреты не должны попасть в git: `.env` исключён через `.gitignore`.
