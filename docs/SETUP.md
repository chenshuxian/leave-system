# 新環境架設使用手冊

這份手冊說明如何在一台全新的電腦或伺服器上，第一次架設工策會請假系統。內容包括下載程式、設定、啟動、建立第一個管理員、批量匯入職員，以及日後的更新與備份。

照順序做完約需 20 到 30 分鐘，大部分時間花在第一次下載與建置。

---

## 一、事前準備

主機上需要安裝兩樣軟體：

| 軟體 | 用途 | 下載 |
|---|---|---|
| Git | 下載程式碼 | https://git-scm.com/downloads |
| Docker Desktop（Mac、Windows）或 Docker Engine（Linux） | 執行網站與資料庫 | https://www.docker.com/products/docker-desktop/ |

安裝後打開終端機確認版本（Windows 用 PowerShell）：

```
git --version
docker --version
docker compose version
```

三個指令都有顯示版本號就可以了。**Docker Desktop 要先打開**，看到鯨魚圖示在執行，後面的指令才會成功。

另外要準備：

- 能讀取 GitHub 私人儲存庫 `chenshuxian/leave-system` 的帳號。
- 主機的 8000 埠（網站）與 8025 埠（測試信箱）沒被其他程式占用。

---

## 二、下載程式碼

### 第一次（主機上還沒有程式）

```
cd 要放程式的資料夾
git clone https://github.com/chenshuxian/leave-system.git
cd leave-system
```

儲存庫是私人的，第一次 clone 會要求登入 GitHub。

### 已經 clone 過，要拿最新版

```
cd leave-system
git checkout main
git pull
```

---

## 三、設定 `.env`

`.env` 放密碼和主機設定，不會被上傳到 Git。

1. 複製範本：

   ```
   cp .env.example .env
   ```

   Windows PowerShell 用 `copy .env.example .env`。

2. 用文字編輯器打開 `.env`，依下表填寫：

| 變數 | 說明 | 範例 |
|---|---|---|
| `DJANGO_SECRET_KEY` | 網站加密用的金鑰，**一定要換**。用下方指令產生一組貼上。 | `k3J9...`（50 字以上亂碼） |
| `POSTGRES_PASSWORD` | 資料庫密碼。**第一次啟動後就不要再改**。 | 自訂一組 |
| `DJANGO_ALLOWED_HOSTS` | 職員連線用的主機名稱或 IP，多個用逗號分隔。 | `localhost,127.0.0.1,192.168.1.10` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | 完整網址，用 IP 或網域連線時一定要填，否則登入會被擋。 | `http://192.168.1.10:8000` |
| `SITE_URL` | 通知信裡的登入網址。 | `http://192.168.1.10:8000` |
| `EMAIL_*` | 寄真實信件的 SMTP 設定。先不填的話，信只會寄到 Mailpit 測試信箱。 | 見第九節 |

產生 `DJANGO_SECRET_KEY`：

```
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Windows 沒有 python3 時，改成 `python`；都沒有的話，隨便打一串 50 字以上的英數亂碼也可以。

> 只在自己電腦上試用、用 `http://localhost:8000` 連線的話，可以跳過這一步，系統會用展示用的預設值。**正式給職員使用前一定要設定。**

---

## 四、啟動系統

在 `leave-system` 資料夾執行：

```
docker compose up -d --build
```

- 第一次會下載映像檔並建置，約 3 到 10 分鐘。
- `-d` 表示在背景執行，關掉終端機也不會停。
- 啟動時會自動建立資料表，不需要另外執行。

確認三個服務都在執行：

```
docker compose ps
```

`db`、`mailpit`、`web` 三列的狀態都是 `running`（或 `Up`）就成功了。打開瀏覽器到 http://localhost:8000 ，會看到登入頁。

如果打不開，看網站的紀錄找原因：

```
docker compose logs web --tail 50
```

---

## 五、載入國定假日

系統依國定假日計算請假時數，第一次一定要載入：

```
docker compose exec web python manage.py load_holidays
```

會載入 115、116 年（2026、2027）的國定假日，資料取自人事行政總處的辦公日曆表。重複執行不會產生重複資料。

之後年度的假日，由人事到「後台設定 → 行事曆例外日」自行新增。

---

## 六、建立第一個管理員帳號

```
docker compose exec web python manage.py createsuperuser
```

畫面會依序詢問：

| 提示 | 填什麼 |
|---|---|
| 使用者名稱 | 登入帳號，也就是**員工編號**，例如 `A0001` |
| 姓名 | 管理員姓名 |
| 電子郵件 | 管理員的 Email |
| Password／Password (again) | 密碼，輸入時畫面不會顯示字元 |

看到 `Superuser created successfully.` 就完成了。用這組帳號登入 http://localhost:8000 。

管理員帳號不用改密碼就能直接使用，可以進「職員管理」、「請假查詢」、「餘額總覽」與「後台設定」。

> 管理員帳號只有管理員自己能修改，人事無法編輯或重設它的密碼。

---

## 七、設定簽核角色（一定要做）

簽核流程需要三種角色：**人事、總幹事、副總**。缺任何一種，相關的假單就沒人能簽，首頁也會出現黃色提醒。

可以用下列兩種方式指定角色：

- **少量**：「職員管理 → 新增職員」，在「角色」勾選。
- **大量**：在第八節的 CSV 匯入，「角色」欄填 `人事`、`總幹事` 或 `副總`。

建議由管理員先建立一位**人事**，之後的職員資料交給人事維護。

---

## 八、批量新增職員（CSV 匯入）

人員多的時候用 CSV 一次匯入。用管理員或人事帳號登入，到「職員管理 → CSV 匯入」。

### 步驟 1：下載範本

頁面上有兩個範本：

- **職員範本**：建立帳號用。
- **已用假別範本**：匯入系統上線前已經請過的假。

### 步驟 2：用 Excel 填寫職員資料

| 欄位 | 必填 | 說明 |
|---|---|---|
| 員工編號 | 是 | 登入帳號，不可重複 |
| 姓名 | 是 | |
| Email | 是 | 寄送帳號通知信用 |
| 單位 | 否 | 空白時預設為「工策會」 |
| 性別 | 否 | 填 `男` 或 `女`；影響生理假、產假等假別資格 |
| 到職日 | 否 | 格式 `2020-03-01`，也接受 `2020/03/01` |
| 年資起算日 | 否 | 休假天數依此計算；空白時用到職日 |
| 角色 | 否 | `人事`、`總幹事`、`副總`、`管理員`，多個用「、」分隔；空白為一般職員 |

範例：

```
員工編號,姓名,Email,單位,性別,到職日,年資起算日,角色
A001,王小明,a001@example.com,,男,2020-03-01,,
A002,林小美,a002@example.com,工策會,女,2018-08-01,2016-08-01,人事
A003,陳大同,a003@example.com,工策會,男,2010-03-01,,總幹事
A004,李副總,a004@example.com,工策會,女,2012-08-01,,副總
```

### 步驟 3：存成 CSV

在 Excel 選「另存新檔」，檔案類型選 **CSV UTF-8（逗號分隔）**。選一般的「CSV（逗號分隔）」也可以，系統兩種編碼都讀得懂。

### 步驟 4：上傳

1. 選「職員」。
2. 選擇檔案。
3. 按「上傳並匯入」。

結果分兩種：

- **有任何一列錯誤**：頁面會列出每個錯誤的列號和原因，**整份檔案都不會寫入**。修正後重新上傳即可。
- **全部正確**：頁面列出新建帳號的**暫時密碼（只顯示這一次）**，並寄通知信給每位新職員。職員第一次登入時必須改密碼。

補充：

- 員工編號已經存在的人，會更新姓名、Email、單位等資料，但不會改密碼。所以同一份檔案修正後可以重複上傳。
- 還沒設定寄信（第九節）時，信只會寄到 Mailpit 測試信箱 http://localhost:8025 ，不會到職員手上。這時請把結果頁的暫時密碼另外交給職員，或先截圖保存。

### 步驟 5（選擇性）：匯入上線前已請的假

系統上線時是年中的話，用「已用假別範本」把今年已經請過的時數帶進來：

| 欄位 | 說明 |
|---|---|
| 員工編號 | 必須是已匯入的職員 |
| 年度 | 西元年，例如 `2026` |
| 假別 | 名稱（如 `事假`、`休假`）或代碼 |
| 系統外已用時數 | 上線前已請的**小時數**，8 小時為 1 日 |
| 前年保留時數 | 只有休假可填，其他假別留空 |

範例：

```
員工編號,年度,假別,系統外已用時數,前年保留時數
A001,2026,休假,24,40
A001,2026,事假,8,
A002,2026,病假,4,
```

上傳時選「已用假別」。系統會用這個數字加上系統內已核准的時數，所以重複匯入同一份檔案，結果不會重複累加。

---

## 九、寄送真實 Email（選擇性）

預設所有信只寄到 Mailpit 測試信箱（http://localhost:8025 ）。要寄到職員信箱：

1. 在 `.env` 取消註解並填好 `EMAIL_*` 設定。以 Gmail 為例：
   - 先在 Google 帳戶開啟兩步驟驗證。
   - 到「應用程式密碼」建立一組 16 碼密碼，填進 `EMAIL_HOST_PASSWORD`。
2. 重新啟動：

   ```
   docker compose up -d
   ```

3. 到「職員管理 → 新增職員」建一個 Email 填自己信箱的測試帳號，收到帳號通知信就成功了。

---

## 十、日常維運

| 要做的事 | 指令 |
|---|---|
| 停止系統 | `docker compose down` |
| 再次啟動 | `docker compose up -d` |
| 看網站紀錄 | `docker compose logs web --tail 100` |
| 更新到最新版 | `git pull` 後執行 `docker compose up -d --build`（資料表會自動更新） |

### 備份與還原資料庫

以下指令在 Mac、Linux、Windows 都適用。

備份：

```
docker compose exec db pg_dump -U leave --clean --if-exists -f /tmp/backup.sql leave
docker compose cp db:/tmp/backup.sql ./backup-20261210.sql
```

還原（**會覆蓋現有資料**）：

```
docker compose cp ./backup-20261210.sql db:/tmp/backup.sql
docker compose exec db psql -U leave -q -f /tmp/backup.sql leave
```

職員上傳的證明文件存在 Docker 的 `media` volume。備份時建議一併複製：

```
docker compose cp web:/app/media ./media-backup
```

> ⚠️ `docker compose down -v` 會**刪除資料庫與上傳檔案**，只能在要完全重來的時候使用。

---

## 十一、常見問題

**打開網頁出現 Bad Request (400)**
連線用的主機名稱或 IP 不在 `DJANGO_ALLOWED_HOSTS` 裡。加進 `.env` 後執行 `docker compose up -d`。

**登入時出現 CSRF 驗證失敗 (403)**
`.env` 的 `DJANGO_CSRF_TRUSTED_ORIGINS` 沒有填實際使用的網址（要含 `http://` 與埠號）。

**`docker compose` 顯示 failed to connect to the docker API**
Docker Desktop 沒開，打開後再執行一次。

**`no configuration file provided: not found`**
不在 `leave-system` 資料夾裡。先 `cd leave-system`。

**8000 埠被占用**
把 `docker-compose.yml` 中 `"8000:8000"` 改成例如 `"8080:8000"`，用 http://localhost:8080 連線，`.env` 中的網址也要一起改。

**改了 `POSTGRES_PASSWORD` 後網站連不上**
資料庫密碼只在第一次建立時生效。請把它改回原本的值。

**試用用的展示資料**
`docker compose exec web python manage.py seed_demo` 會建立 10 個展示帳號，密碼都是公開的 `Demo-1234`。**正式環境不要執行。**
