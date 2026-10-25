# Деплой демо на неделю

Нужна ссылка, которая живёт около недели, без постоянной работы вашего компьютера и желательно бесплатно. Данные
синтетические, но у сайта один общий пароль (`DEMO_PASSWORD`) и нет ограничения попыток входа: делитесь ссылкой и паролем
только с жюри и командой.

| Вариант | Цена | Ссылка живёт | Компьютер включён | Когда выбирать |
|---|---|---|---|---|
| **A. Hugging Face Space** | бесплатно | постоянная, `https://<логин>-<имя>.hf.space` | не нужен | основной |
| **B. Свой компьютер + Cloudflare quick tunnel** | бесплатно | пока работает процесс, адрес не меняется | нужен всю неделю | запасной, или показ прямо сейчас |
| C. VPS с `docker compose` (Hetzner, Timeweb и т. п.) | от ~300 ₽/мес | постоянная | не нужен | если нужен PostgreSQL и сохранение заявок |
| Pinggy (`tools/start-tunnel.cmd`) | бесплатно | адрес меняется каждый час | нужен | только для короткого показа |

Render, Railway и ngrok при включённом VPN не открылись, при выключенном могут заработать; Vercel и Netlify подходят только
для сайта без backend (режим заглушек), настоящего демо там нет.

## A. Hugging Face Space

Контейнер один: nginx отдаёт сайт и передаёт `/api` в backend, база SQLite внутри контейнера. Образ собран и проверен
локально: `scripts/smoke.py` прошёл против него по порту 7860.

Для развёртывания нужны Python 3.12+ и Node.js 22.13+; Docker Compose не требует
локальной установки Node.js, но сборка каталога для Space выполняет сборку frontend на компьютере.
В активном виртуальном окружении Python установите отдельные инструменты развёртывания
и зависимости frontend:

```powershell
python -m pip install -r deploy/requirements.txt
cd frontend
npx --yes pnpm@11.25.0 install --frozen-lockfile
cd ..
```

**Быстрый путь:** войдите (`hf auth login`, токен с правом записи) и выполните команду, она создаст Space, задаст
секреты, соберёт образ и загрузит его (пароль демо-учёток сохранится в `build/space-credentials.txt`, в вывод не
печатается; `--private` делает Space закрытым, `--code-only` обновляет код без смены пароля):

```powershell
python scripts/deploy_space.py
```

Ниже те же шаги вручную.

1. Аккаунт на huggingface.co, токен с правом записи (Settings → Access Tokens → Write). Команда `hf` появляется после установки `deploy/requirements.txt`, как показано выше.
   ```powershell
   hf auth login
   ```
2. Создать Space (замените `<логин>`; имя любое):
   ```powershell
   hf repo create <логин>/alfa-credit --repo-type space --space-sdk docker
   ```
3. Задать секреты: сайт Space → Settings → Variables and secrets → New secret:
   - `DEMO_PASSWORD`: придумайте пароль не короче 12 символов (его будете давать жюри);
   - `SECRET_KEY`: 32+ случайных символа (`python -c "import secrets; print(secrets.token_hex(32))"`).
   Без `DEMO_PASSWORD` контейнер не стартует и пишет почему.
4. Собрать и выложить из корня репозитория (ветка `main`):
   ```powershell
   cd frontend; npx --yes pnpm@11.25.0 install --frozen-lockfile; cd ..
   python scripts/build_space.py
   hf upload <логин>/alfa-credit build/space . --repo-type space
   ```
   `build_space.py` кладёт в `build/space` backend, модель и данные, собранный сайт и конфиги; секретов там нет. Файл данных
   больше 10 МБ `hf upload` отправляет сам.
5. Сборка на стороне HF идёт 3–6 минут (вкладка Logs). Потом откроется `https://<логин>-alfa-credit.hf.space`.

**Проверка** (подставьте адрес и пароль):
```powershell
curl https://<логин>-alfa-credit.hf.space/api/health          # {"status":"ok","database":"ok"}
$env:API_URL="https://<логин>-alfa-credit.hf.space/api"; $env:DEMO_PASSWORD="<пароль>"
python scripts/smoke.py                                         # Smoke passed ...
```
Затем в браузере по [demo-guide.md](demo-guide.md): вход `demo01@alfa-demo.test`, заявка, F5, вход `manager01@alfa-demo.test`.

**Что учесть**

- Бесплатный Space засыпает после 48 часов без заходов и просыпается за 30–60 секунд после первого. Чтобы не засыпал,
  заведите бесплатный монитор (например, UptimeRobot) на `https://<логин>-alfa-credit.hf.space/api/health` каждые 30 минут.
- База лежит внутри контейнера: при перезапуске, пересборке и пробуждении после сна заявки пропадают, учётные записи
  (синтетические, заданы в коде) остаются. Не заливайте новую версию во время показа.
- Space должен быть публичным, иначе ссылка не откроется у жюри: код и синтетические данные станут публичными, пароль и
  ключ остаются в секретах. Если это недопустимо, используйте вариант B или C.
- Если `hf upload` или сборка не проходят, отключите VPN и повторите.

Обновление: `python scripts/build_space.py`, затем снова `hf upload …`; Space пересоберётся сам.

## B. Компьютер + Cloudflare quick tunnel

Адрес `https://<случайное>.trycloudflare.com` не имеет срока и не меняется, пока работает процесс `cloudflared`; аккаунт не
нужен. Компьютер должен быть включён и онлайн всю неделю.

```powershell
cd E:\alfa\pipeline
python scripts/init_env.py                # только если нет .env; пароль появится в DEMO_PASSWORD
docker compose -p alfa-pipeline up --build -d --wait
curl http://localhost:5173/api/health     # {"status":"ok","database":"ok"}
E:\alfa\tools\cloudflared.exe tunnel --no-autoupdate --url http://localhost:5173
```
Адрес появится в выводе (строка с `trycloudflare.com`); окно не закрывайте. Проверка: `curl <адрес>/api/health`, затем
вход в браузере. Чтобы работало без вашего участия, отключите сон (`powercfg /change standby-timeout-ac 0`), запустите
`cloudflared` через «Планировщик заданий» при входе в систему и проверьте адрес утром и вечером. Заявки хранятся в томе
PostgreSQL и переживают перезапуск; остановка без потери данных: `docker compose -p alfa-pipeline down` (без `-v`).

При каждом перезапуске `cloudflared` адрес новый. Постоянный адрес на своём домене даёт именованный туннель (бесплатный
аккаунт Cloudflare и домен).

## C. VPS

На любом сервере с Docker: клонировать ветку, `python3 scripts/init_env.py`, поставить `CORS_ORIGIN=https://<домен>` в `.env`,
`docker compose up --build -d --wait`, перед сайтом поставить HTTPS (Caddy или nginx + Let's Encrypt) на порт 5173. Перед
запуском на существующей базе сделайте её копию: схему обновляют миграции при старте, но удаление тома (`down -v`) стирает данные.
`scripts/smoke_docker.sh` проверяет сборку на чистой базе.

## Чек-лист после выкладки

1. `/api/health` отвечает `ok`.
2. `scripts/smoke.py` с `API_URL` выложенного адреса проходит (пересоздаёт заявки демо-клиентов).
3. Вход клиентом и сотрудником, F5 на экране заявки, на экране входа и в кабинетах нет плашки «Режим заглушек».
4. Пароль и `.env` не попали в репозиторий (`git status` чистый, `.env` в `.gitignore`).
