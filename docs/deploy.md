# Развёртывание демо

Для текущего показа используется компьютер команды с Docker Compose и туннелем Tuna. Для отдельного сервера подойдёт тот же Compose. Hugging Face Space запускает приложение одним контейнером с SQLite.

У всех демо-учёток общий пароль `DEMO_PASSWORD`, ограничения попыток входа нет. Ссылку и пароль передаём жюри и команде отдельно от репозитория.

| Вариант | Что потребуется | Что определяет доступность |
|---|---|---|
| Компьютер + Tuna | Docker, аккаунт Tuna, бесплатный постоянный поддомен | Компьютер, Docker и туннель должны работать весь показ |
| VPS + Compose | Сервер, домен и HTTPS | Доступность VPS; база хранится в томе PostgreSQL |
| Hugging Face Docker Space | Аккаунт с доступом к вычислительным Spaces | Настройки оборудования и сна; локальная SQLite не имеет постоянного хранилища |
| Cloudflare quick tunnel | Локальный стенд и `cloudflared` | Адрес действует до перезапуска процесса; доступность нужно проверить из сети жюри |

Условия хостингов проверялись 25 октября 2026 года. Перед новым развёртыванием сверьте их с документацией сервиса. Обычной статической публикации frontend недостаточно: приложению нужен Python backend и база.

## Компьютер + Tuna

У Tuna есть бесплатный постоянный поддомен и туннели без ограничения времени. Для новых бесплатных постоянных адресов используется зона `a.tuna.free`; при первом заходе браузер может показать предупреждение. Это описано в [документации HTTP-туннелей](https://tuna.am/docs/tunnels/http/) и [заметке о смене адресов](https://tuna.am/blog/high-availability/).

1. Скачайте клиент из [официального архива](https://releases.tuna.am/tuna/latest/tuna_windows_amd64.zip), распакуйте и выполните `tuna login`.
2. Узнайте свой постоянный поддомен в кабинете Tuna или в выводе `tuna http 5173`. Для закреплённого адреса укажите его явно: `tuna http 5173 --subdomain=<поддомен>`.
3. Из корня проекта создайте `.env`, если его ещё нет, и поднимите стенд:

   ```powershell
   python scripts/init_env.py
   docker compose up --build -d --wait
   curl.exe http://localhost:5173/api/health
   ```

Для длительного показа туннель можно запустить отдельным контейнером в сети Compose. Сохраните токен Tuna и поддомен в файле вне репозитория, например `E:\alfa\tools\tuna.env`:

```dotenv
TUNA_TOKEN=<токен из аккаунта Tuna>
TUNA_SUBDOMAIN=<поддомен без зоны>
```

Узнайте имя сети командой `docker network ls`. Для стандартного проекта Compose оно имеет вид `<проект>_default`. Затем запустите туннель:

```powershell
docker run -d --name alfa-tuna --restart unless-stopped `
  --network <проект>_default --env-file E:\alfa\tools\tuna.env `
  yuccastream/tuna:latest http frontend:80 --inspect=false
```

У контейнеров стенда в `compose.yaml` политика перезапуска не задана. Чтобы они тоже запускались после перезапуска Docker, выполните:

```powershell
docker compose ps -q | ForEach-Object { docker update --restart unless-stopped $_ }
```

В Docker Desktop включите запуск при входе в систему. Если компьютер должен работать без присмотра, отключите сон от сети: `powercfg /change standby-timeout-ac 0`.

Проверьте `https://<поддомен>.a.tuna.free/api/health`, затем пройдите [сценарий демонстрации](demo-guide.md). Если пересоздаёте сеть Compose, остановите и пересоздайте контейнер туннеля с той же командой. Сам `alfa-tuna` не управляется через `docker compose down`.

## VPS с Docker Compose

На сервере с Git, Python 3.12+ и Docker выполните команды из корневого README. В `.env` задайте `CORS_ORIGIN=https://<домен>`, затем запустите:

```sh
docker compose up --build -d --wait
```

Compose публикует frontend и API только на `127.0.0.1` сервера. Поставьте Caddy или nginx с HTTPS перед `127.0.0.1:5173`: frontend уже передаёт `/api` в backend. Для автозапуска контейнеров задайте политику перезапуска.

Заявки хранятся в томе PostgreSQL и переживают обычный `docker compose down`. Миграции применяются при старте backend. Перед обновлением сохраните копию базы; `docker compose down -v` удаляет том со всеми заявками.

## Hugging Face Space

По [документации Hugging Face](https://huggingface.co/docs/huggingface_hub/main/guides/manage-spaces), Docker Space на `cpu-basic` требует подписку; без неё создание может вернуть HTTP 402. Для платного оборудования действуют отдельные требования к оплате. Проверьте доступ своего аккаунта перед загрузкой.

В одном контейнере работают nginx и backend: nginx отдаёт сайт и передаёт `/api`, SQLite хранится в файловой системе контейнера. Нужны Python 3.12+ и Node.js 22.13+, поскольку frontend собирается локально.

Из корня проекта:

```powershell
python -m pip install -r deploy/requirements.txt
cd frontend
npx --yes pnpm@11.25.0 install --frozen-lockfile
cd ..
hf auth login
python scripts/deploy_space.py
```

Нужен токен Hugging Face с правом записи. Скрипт собирает каталог `build/space`, создаёт Space, задаёт секреты и загружает файлы. Docker-образ после загрузки собирает Hugging Face.

Если `DEMO_PASSWORD` задан в окружении процесса, скрипт использует его. Иначе генерирует пароль и сохраняет в `build/space-credentials.txt`, не печатая в консоль. Обычный повторный запуск также меняет `SECRET_KEY`. Для обновления кода без смены секретов используйте `python scripts/deploy_space.py --code-only`.

Параметр `--private` создаёт закрытый Space: по одной ссылке жюри его не откроет без прав доступа. Для показа без входа в Hugging Face нужен публичный Space; пароль демо-учёток при этом остаётся секретом.

### Ручная загрузка

1. Создайте Docker Space в кабинете Hugging Face или через CLI:

   ```powershell
   hf repo create <логин>/alfa-credit --repo-type space --space-sdk docker
   ```

2. В Settings → Variables and secrets добавьте секреты `DEMO_PASSWORD` (от 12 символов) и `SECRET_KEY` (от 32 символов). Случайный ключ можно получить командой `python -c "import secrets; print(secrets.token_hex(32))"`.
3. После установки зависимостей frontend выполните из корня проекта:

   ```powershell
   python scripts/build_space.py
   hf upload <логин>/alfa-credit build/space . --repo-type space
   ```

4. Дождитесь готовности в Logs и откройте адрес приложения из кабинета Space. Обычно он имеет вид `https://<логин>-alfa-credit.hf.space`. Продолжительность сборки зависит от сервиса.

`build_space.py` копирует backend, модель, синтетические данные, конфигурацию контейнера и собирает frontend. Корневой `.env` и файл с паролем в каталог загрузки не попадают.

### Хранение и сон

SQLite этой поставки лежит на непостоянном диске: после пересоздания среды данные могут исчезнуть. Такая база не подходит для долговременного хранения заявок. Подробнее - [хранение данных в Spaces](https://huggingface.co/docs/hub/spaces-storage).

Оборудование `cpu-basic` засыпает после периода бездействия; настройки сна зависят от оборудования. Перед показом откройте приложение и дождитесь запуска. На постоянную доступность без проверки рассчитывать не стоит; условия описаны в [документации оборудования](https://huggingface.co/docs/hub/spaces-gpus).

Для обновления выполните `build_space.py` и `hf upload` повторно либо используйте `deploy_space.py --code-only`. Во время показа обновление лучше отложить: Space пересобирается.

## Cloudflare quick tunnel

Запасной вариант без аккаунта: `cloudflared` выдаёт временный адрес `https://<случайное>.trycloudflare.com`. При новом запуске адрес меняется.

При уже запущенном стенде:

```powershell
curl.exe http://localhost:5173/api/health
cloudflared tunnel --no-autoupdate --protocol http2 --url http://localhost:5173
```

Адрес появится в выводе; процесс должен работать всё время показа. Вариант с HTTP/2 помогает в сетях, где недоступен QUIC, но не гарантирует доступ к сайту. Cloudflare [сообщал об ограничениях со стороны российских провайдеров](https://blog.cloudflare.com/russian-internet-users-are-unable-to-access-the-open-internet/), поэтому проверьте ссылку из сети, которой будет пользоваться жюри.

## Проверка после развёртывания

Сначала запросите `/api/health`, затем войдите клиентом и сотрудником по [demo-guide](demo-guide.md). Обновите страницу открытой заявки и убедитесь, что на экранах нет плашки «Режим заглушек».

Для сквозного HTTP-прогона на подготовленном демо-стенде:

```powershell
$env:API_URL = "https://<адрес>/api"
$env:DEMO_PASSWORD = "<пароль демо-учёток>"
python scripts/smoke.py
```

Прогон создаёт заявки и выдаёт демо-кредиты, поэтому расходует лимиты персонажей. Если нужен повтор с теми же исходами, используйте отдельную чистую базу. Не сбрасывайте общий стенд, пока им пользуются другие участники.

Убедитесь, что секреты не добавлены в git: `.env` должен быть исключён через `.gitignore`. Фактический состав изменений смотрите в `git status`; один только чистый статус не проверяет историю репозитория.
