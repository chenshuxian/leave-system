# 工策會內部請假系統（展示版）

職員線上請假，依序經代理人核定、人事確認、總幹事核可。規格見 [docs/SPEC.md](docs/SPEC.md)，進度見 [tasks/todo.md](tasks/todo.md)。

## 用 Docker 啟動展示版

需要 Docker Desktop。

```
docker compose up --build
```

- 網站：http://localhost:8000
- 測試信箱（Mailpit）：http://localhost:8025

第一次啟動後，建立第一個管理員帳號（帳號即員工編號）：

```
docker compose exec web python manage.py createsuperuser
```

用這個帳號登入後，到「職員管理」新增職員。系統會產生暫時密碼，並寄出通知信（帳號、暫時密碼、登入網址）給職員；職員第一次登入時必須改密碼。展示版的信都寄到 Mailpit 測試信箱 http://localhost:8025 。

### 寄到真實信箱

預設所有信件只寄到 Mailpit，不會送到外部信箱。要寄真實信件：

1. 複製 `.env.example` 成 `.env`，填入 SMTP 設定。用 Gmail 時，要先開啟兩步驟驗證，再到 Google 帳戶的「應用程式密碼」建立一組 16 碼密碼，填在 `EMAIL_HOST_PASSWORD`。
2. 重新啟動：`docker compose up -d`

`.env` 含密碼，已列在 `.gitignore`，不會被提交。

信中的網址由環境變數 `SITE_URL` 決定（預設 `http://localhost:8000`），部署到其他主機時請改成實際網址。

展示用的密碼與金鑰寫在 `docker-compose.yml` 的預設值，只適用展示；正式環境請用環境變數 `DJANGO_SECRET_KEY`、`POSTGRES_PASSWORD` 覆寫。

## 本機開發

需要 [uv](https://docs.astral.sh/uv/)。

```
uv sync
DJANGO_DEBUG=1 uv run python manage.py migrate
DJANGO_DEBUG=1 uv run python manage.py runserver
```

未設定 `DATABASE_URL` 時使用 SQLite。

## 測試與檢查

```
uv run pytest --cov
uv run ruff check . && uv run ruff format --check .
```
