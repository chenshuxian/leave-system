# 工策會內部請假系統（展示版）

職員線上請假，依序經代理人核定、人事確認、總幹事核可。規格見 [docs/SPEC.md](docs/SPEC.md)，進度見 [tasks/todo.md](tasks/todo.md)。

> **第一次在新環境架設正式使用的系統**，請看 [docs/SETUP.md](docs/SETUP.md)（下載、設定、建立管理員、批量匯入職員、備份）。

## 用 Docker 啟動展示版

需要 Docker Desktop。

```
docker compose up --build
```

- 網站：http://localhost:8000
- 測試信箱（Mailpit）：http://localhost:8025

### 快速展示（建議）

另開一個終端機，載入展示資料（10 位各角色職員、115、116 年國定假日、各種狀態的假單）：

```
docker compose exec web python manage.py seed_demo
```

所有展示帳號密碼都是 `Demo-1234`（公開的固定密碼，正式環境請勿執行 `seed_demo`），帳號是員工編號：`admin`（系統管理員）、`D001` 總幹事、`V001` 副總、`H001` 人事、`E001`～`E006` 一般職員。展示步驟見 [docs/DEMO.md](docs/DEMO.md)。

### 從空白開始

不載入展示資料時，先建立第一個管理員帳號（帳號即員工編號）：

```
docker compose exec web python manage.py createsuperuser
```

用這個帳號登入後，到「職員管理」新增職員，或用「CSV 匯入」一次匯入職員與系統外已用假別。系統會產生暫時密碼，並寄出通知信（帳號、暫時密碼、登入網址）給職員；職員第一次登入時必須改密碼。展示版的信都寄到 Mailpit 測試信箱 http://localhost:8025 。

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

### 端到端測試（真實瀏覽器）

```
uv run playwright install chromium
uv run pytest -m e2e
```

一般的 `uv run pytest` 不跑端到端測試。
