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

用這個帳號登入後，到「職員管理」新增職員；系統會產生暫時密碼，職員第一次登入時必須改密碼。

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
