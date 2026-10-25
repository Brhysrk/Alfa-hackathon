# Деплой демо на неделю

Данные синтетические, но у сайта один общий пароль (`DEMO_PASSWORD`) и нет ограничения попыток входа: ссылку и пароль
давайте только жюри и команде.

| Вариант | Цена | Ссылка живёт | Компьютер включён | Когда выбирать |
|---|---|---|---|---|
| **A. Hugging Face Space** | нужен аккаунт с Docker Space (на бесплатном создание отвечает 402) | постоянная, `https://<логин>-<имя>.hf.space` | не нужен | если тариф позволяет |
| **B. Свой компьютер + Tuna** | бесплатно | постоянная, `https://<поддомен>.a.tuna.free` | нужен всю неделю | основной, используется сейчас |
| Свой компьютер + Cloudflare quick tunnel | бесплатно | пока работает процесс | нужен | соединение из России обрывается |
| C. VPS с `docker compose` (Hetzner, Timeweb и т. п.) | от ~300 ₽/мес | постоянная | не нужен | если нужен PostgreSQL и сохранение заявок |
| Pinggy (SSH-туннель) | бесплатно | адрес меняется каждый час | нужен | только для короткого показа |

Vercel и Netlify подходят только для сайта без backend (режим заглушек), настоящего демо там нет.

## A. Hugging Face Space

Контейнер один: nginx отдаёт сайт и передаёт `/api` в backend, база SQLite внутри контейнера. Образ проверен локально
(`scripts/smoke.py` против порта 7860).

Нужны Python 3.12+ и Node.js 22.13+ (сайт собирается на вашем компьютере). Инструменты развёртывания и зависимости frontend:

```powershell
python -m pip install -r deploy/requirements.txt
cd frontend
npx --yes pnpm@11.25.0 install --frozen-lockfile
cd ..
```

**Быстрый путь:** `hf auth login` (токен с правом записи), затем команда создаст Space, задаст секреты, соберёт и загрузит
образ. Пароль демо-учёток сохранится в `build/space-credentials.txt`, в вывод не печатается; `--private` закрывает Space,
`--code-only` обновляет код без смены пароля:

```powershell
python scripts/deploy_space.py
```

Те же шаги вручную:

1. Токен с правом записи (Settings → Access Tokens → Write) и вход:
   ```powershell
   hf auth login
   ```
2. Создать Space (имя любое):
   ```powershell
   hf repo create <логин>/alfa-credit --repo-type space --space-sdk docker
   ```
3. Задать секреты: сайт Space → Settings → Variables and secrets → New secret:
   - `DEMO_PASSWORD`: не короче 12 символов (его получит жюри);
   - `SECRET_KEY`: 32+ случайных символа (`python -c "import secrets; print(secrets.token_hex(32))"`).
   Без `DEMO_PASSWORD` контейнер не стартует и пишет почему.
4. Собрать и выложить из корня репозитория:
   ```powershell
   cd frontend; npx --yes pnpm@11.25.0 install --frozen-lockfile; cd ..
   python scripts/build_space.py
   hf upload <логин>/alfa-credit build/space . --repo-type space
   ```
   `build_space.py` кладёт в `build/space` backend, модель, данные, собранный сайт и конфиги; секретов там нет.
5. Сборка на стороне HF идёт 3-6 минут (вкладка Logs), затем открывается `https://<логин>-alfa-credit.hf.space`.

**Проверка** (подставьте адрес и пароль):
```powershell
curl https://<логин>-alfa-credit.hf.space/api/health          # {"status":"ok","database":"ok"}
$env:API_URL="https://<логин>-alfa-credit.hf.space/api"; $env:DEMO_PASSWORD="<пароль>"
python scripts/smoke.py                                         # Smoke passed ...
```
Затем в браузере по [demo-guide.md](demo-guide.md): вход `demo01@alfa-demo.test`, заявка, F5, вход `manager01@alfa-demo.test`.

**Что учесть**

- Бесплатный Space засыпает после 48 часов без заходов и просыпается за 30-60 секунд. Чтобы не засыпал, заведите монитор
  (например, UptimeRobot) на `https://<логин>-alfa-credit.hf.space/api/health` каждые 30 минут.
- База внутри контейнера: при перезапуске, пересборке и пробуждении заявки пропадают, демо-учётки остаются. Не обновляйте Space во время показа.
- Space должен быть публичным, иначе жюри не откроет ссылку: код и синтетические данные публичны, пароль и ключ лежат в секретах.
- Создание Docker Space отвечает 402 на аккаунте без нужного тарифа: используйте вариант B или C.
- Если `hf upload` или сборка не проходят, отключите VPN и повторите.

Обновление: `python scripts/build_space.py` и снова `hf upload`; Space пересоберётся сам.

## B. Компьютер + Tuna

[Tuna](https://tuna.am/docs/tunnels/http/) - российский сервис туннелей. На бесплатном тарифе у аккаунта один постоянный
поддомен, время работы не ограничено; при первом заходе браузер один раз показывает предупреждение «сайт открыт через tuna».

1. Скачать `tuna.exe` (https://releases.tuna.am/tuna/latest/tuna_windows_amd64.zip) и войти: `tuna login`.
2. Узнать свой поддомен: `tuna http 5173` пишет строку `Your permanent free domain: <поддомен>.a.tuna.free`.
3. Запустить туннель контейнером рядом со стендом, чтобы он поднимался сам после перезагрузки (токен из `tuna login`
   положить в файл `tuna.env` вне репозитория: `TUNA_TOKEN=...` и `TUNA_SUBDOMAIN=<поддомен>`):
   ```powershell
   docker compose up --build -d --wait
   docker run -d --name alfa-tuna --restart unless-stopped --network <проект>_default --env-file tuna.env `
     yuccastream/tuna:latest http frontend:80 --inspect=false
   ```
   Контейнерам стенда тоже нужен автоперезапуск: `docker update --restart unless-stopped <имена>`. В Docker Desktop
   включите «Start Docker Desktop when you sign in», сон отключите: `powercfg /change standby-timeout-ac 0`.
4. Проверка: `curl https://<поддомен>.a.tuna.free/api/health`, затем `scripts/smoke.py` с этим `API_URL` и сброс базы
   (`docker compose down -v`, перед этим `docker network disconnect <проект>_default alfa-tuna`), чтобы жюри начинало с чистого листа.

## Cloudflare quick tunnel

Адрес `https://<случайное>.trycloudflare.com` живёт, пока работает `cloudflared`; аккаунт не нужен. Из России соединение
с Cloudflare регулярно обрывается (ошибка 1033), поэтому этот вариант запасной.

```powershell
python scripts/init_env.py                # только если нет .env; пароль появится в DEMO_PASSWORD
docker compose up --build -d --wait
curl http://localhost:5173/api/health     # {"status":"ok","database":"ok"}
cloudflared tunnel --no-autoupdate --protocol http2 --url http://localhost:5173
```
Адрес появится в выводе (строка с `trycloudflare.com`), окно не закрывайте. `--protocol http2` нужен за VPN: QUIC (UDP) часто
режется. Проверка: `curl <адрес>/api/health`, затем вход в браузере. Чтобы работало без вас: отключите сон
(`powercfg /change standby-timeout-ac 0`), запустите `cloudflared` через «Планировщик заданий» и проверяйте адрес утром и
вечером. Заявки лежат в томе PostgreSQL и переживают перезапуск; остановка: `docker compose down` (без `-v`).

После каждого перезапуска `cloudflared` адрес новый; постоянный адрес даёт именованный туннель (аккаунт Cloudflare и свой домен).

## C. VPS

На сервере с Docker: клонировать репозиторий, `python3 scripts/init_env.py`, задать `CORS_ORIGIN=https://<домен>` в `.env`,
`docker compose up --build -d --wait`, поставить HTTPS (Caddy или nginx + Let's Encrypt) перед портом 5173. Схему существующей
базы обновляют миграции при старте, но `down -v` удаляет том: перед обновлением сделайте копию. `scripts/smoke_docker.sh`
проверяет сборку на чистой базе.

## Чек-лист после выкладки

1. `/api/health` отвечает `ok`.
2. `scripts/smoke.py` с `API_URL` выложенного адреса проходит (пересоздаёт заявки демо-клиентов).
3. Вход клиентом и сотрудником, F5 на экране заявки, на экране входа и в кабинетах нет плашки «Режим заглушек».
4. Пароль и `.env` не попали в репозиторий (`git status` чистый, `.env` в `.gitignore`).
