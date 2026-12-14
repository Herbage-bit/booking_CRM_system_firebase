# Firebase Hosting + Cloudflare Tunnel + GitHub Actions 部署流程

本 repo（`Herbage-bit/booking_CRM_system_firebase`）是原專案 `Herbage-bit/booking_CRM_system` 的**不用 AWS 的部署版**：

- **前端**（React / Vite）放在 **Firebase Hosting**，push `main` 且 CI 通過後由 GitHub Actions 自動部署。
- **後端**（FastAPI 容器）與資料庫（SQL Server）跑在自己的電腦，由 **Cloudflare Tunnel** 對外提供 HTTPS 的 API 網址，主機不開任何對外 port。
- 原專案（走 AWS）不含這裡的任何改動；原專案的新功能以 `git merge upstream/main` 單向帶進來（見第 9 節）。

程式面的設計說明見 `system_layout.md` 4-6；本文件是**從零開始的操作步驟**。

---

## 0. 架構與網址

```
瀏覽器
  ├─ https://booking.test.herbage.dev（前端，自訂網域）──────┐
  │   https://booking-crm-7b160.web.app（Firebase 預設網址）──┴─▶ Firebase Hosting（靜態檔）
  │
  └─ https://booking-api.herbage.dev/api/...（API，跨網域呼叫）
        ▼
     Cloudflare（HTTPS）──Tunnel──▶ 自己電腦的 docker compose
                                     ├─ tunnel（cloudflared，主動連出）
                                     └─ api（FastAPI :8000）──▶ 本機 SQL Server
```

| 項目 | 值 |
|---|---|
| Firebase 專案 ID | `booking-crm-7b160` |
| 前端網址 | `https://booking.test.herbage.dev`（自訂）、`https://booking-crm-7b160.web.app`、`https://booking-crm-7b160.firebaseapp.com` |
| API 網址 | `https://booking-api.herbage.dev`（API 路徑在 `/api` 底下） |
| 網域 | `herbage.dev`（DNS 在 Cloudflare） |
| 本機資料夾 | `D:\personal_project\booking_CRM_system_firebase` |

為什麼前端直接連 API 網址、不用 `/api` 轉發：Firebase Hosting 的 rewrite 只能轉給 Cloud Functions / Cloud Run，不能轉到外部網址（redirect 也不會帶著 POST 與 `Authorization`），所以前端改成跨網域呼叫，由後端的 CORS 放行前端網址。登入 token 放在 `Authorization` header、不用 cookie，跨網域沒有第三方 cookie 的問題。

---

## 1. 程式面的改動（已完成，供參考）

| 檔案 | 內容 |
|---|---|
| `frontend/src/api/client.ts` | `API_BASE_URL` = 打包時的 `VITE_API_BASE_URL`（只寫到網域、不含 `/api`），所有請求加上這個前綴；留白 = 同源 `/api`（本機 Vite 代理） |
| `frontend/src/liff/api.ts` | LIFF 的請求也用 `API_BASE_URL` |
| `frontend/src/env.d.ts`、`frontend/.env.example` | `VITE_` 變數的型別與範本 |
| `frontend/firebase.json` | 發布 `dist`；`/liff`、`/liff/**` → `liff.html`，其他路徑 → `index.html`；`/assets/**` 快取一年、HTML `no-cache` |
| `docker-compose.yml` | `tunnel` 服務（cloudflared，`profiles: ["tunnel"]`，token 從根目錄 `.env` 帶入） |
| `.github/workflows/ci.yml` | `deploy-frontend` job：push main、三個檢查通過後打包並部署到 Firebase |

> 新增 API 呼叫時一律經過 `API_BASE_URL`，不要寫死 `/api`。

---

## 2. Cloudflare Tunnel（後端對外）

### 2-1. 建立 tunnel

1. Cloudflare → **Zero Trust → Networks → Tunnels → Create a tunnel**，類型 **Cloudflared**，名稱例如 `booking-api`。
2. 安裝環境選 **Docker**。畫面上的 `docker run ... --token eyJ...` **不用執行**，只複製 `--token` 後面那一長串。
3. 存到專案根目錄的 `.env`（不進 git；compose 會自動讀這個檔來替換 `${TUNNEL_TOKEN}`）：
   ```
   TUNNEL_TOKEN=eyJ...
   ```
   token 等於這條 tunnel 的鑰匙，不要貼到別處、不要 commit。

### 2-2. 啟動 tunnel

建立頁面會停在「Waiting for your tunnel to connect」，要先把容器跑起來才能按 Continue：

```powershell
cd D:\personal_project\booking_CRM_system_firebase
docker compose --profile tunnel up -d
docker compose logs -f tunnel     # 出現 Registered tunnel connection 就是連上了，Ctrl+C 離開
```

- `failed to sufficiently increase receive buffer size` 只是效能提示，可忽略。
- 平常的 `docker compose up` 不會啟動 tunnel；停止時也要加 `--profile tunnel`，tunnel 容器才會一起停。

### 2-3. 設定對外網址（Published application / Public Hostname）

| 欄位 | 值 |
|---|---|
| Subdomain | `booking-api` |
| Domain | `herbage.dev` |
| Path | 留白 |
| Service URL | `http://api:8000` |

- 要寫 `http://`（容器只聽 HTTP，對外的 HTTPS 由 Cloudflare 處理）。
- 要寫 `api`（compose 的服務名稱），**不能寫 `localhost`**：cloudflared 在自己的容器裡，`localhost` 是它自己。
- DNS 的 CNAME 由 Cloudflare 自動建立。

### 2-4. 驗證

```powershell
curl.exe https://booking-api.herbage.dev/api/health    # 回 200
```

---

## 3. Firebase 專案與 Hosting

1. [Firebase Console](https://console.firebase.google.com) → 建立專案（Google Analytics 可關），記下**專案 ID**（`booking-crm-7b160`）。
2. 左側 **建構 → Hosting → 開始使用**，CLI 的步驟一路「下一步」略過（`firebase.json` 已在 repo 裡）。

---

## 4. 部署用的 service account（給 GitHub Actions）

1. Firebase Console → ⚙️ **專案設定 → 服務帳戶** → 點 **管理服務帳戶權限**，會開啟已選好同一個專案的 Google Cloud Console。
   - ⚠️ 不要用這頁的「產生新的私密金鑰」：那是 Firebase Admin SDK 的帳戶，權限太大。
   - Google Cloud Console 看不到專案時：確認右上角登入的帳號與 Firebase 相同；專案選擇器切到「**全部**」分頁用 ID 搜尋；機構選「沒有機構」。
   - 不需要 Cloud Run（後端走 Tunnel）。
2. **服務帳戶 → 建立服務帳戶**：名稱 `github-deploy`，角色 **Firebase Hosting 管理員**（Firebase Hosting Admin）。
   - 部署時出現權限錯誤，再加 **API 金鑰檢視者**（API Keys Viewer）。
3. 進入該帳戶 → **金鑰 → 新增金鑰 → JSON**，下載 json 檔。
4. 貼到 GitHub（下一節）之後**刪掉這個檔案**，不要放進專案資料夾。

> 沒有用 `firebase init hosting:github`：它建立的 secret 名稱會帶專案 ID（與 `ci.yml` 不同），還會另外產生 workflow 檔。

---

## 5. GitHub repo 設定

本 repo → **Settings → Secrets and variables → Actions**（設在 `booking_CRM_system_firebase`，不要設在原 repo）：

| 類型 | 名稱 | 值 |
|---|---|---|
| Secret | `FIREBASE_SERVICE_ACCOUNT` | service account 金鑰 json 的**全部內容**（`{` 到 `}`） |
| Variable | `FIREBASE_PROJECT_ID` | `booking-crm-7b160` |
| Variable | `VITE_API_BASE_URL` | `https://booking-api.herbage.dev`（不加 `/api`、結尾不加 `/`） |
| Variable | `VITE_LIFF_ID` | `2009314192-pYpbCwgr`（LINE LIFF ID，見第 12 節） |

`VITE_` 開頭的值會寫進前端 JS、本來就公開，所以放 Variables。

---

## 6. 後端設定（CORS 與安全）

後端容器的設定讀 `backend/.env`，再以 `backend/.env.docker` 覆蓋（都不進 git）。

1. `backend/.env` 的 `CORS_ORIGINS` 填所有前端網址（逗號分隔，不加結尾 `/`）：
   ```
   CORS_ORIGINS=https://booking.test.herbage.dev,https://booking-crm-7b160.web.app,https://booking-crm-7b160.firebaseapp.com,http://localhost:5173
   ```
2. 確認：
   - `AUTH_MODE=jwt`（`.env.docker` 已設）。tunnel 是公開網路，`dev` 會讓任何人以 `X-Dev-Employee-Id` 冒充員工。
   - `ORIGIN_SECRET` 留白。那是 CloudFront 用的 header，瀏覽器直連時帶不了。
   - `JWT_SECRET` 有值（至少 32 字元）。
   - LINE LIFF 要用的 `LINE_CHANNEL_ID`、`CLIENT_DB_CONNECTION_STRING` 見第 12 節。
3. **改了 `.env` 一定要重建容器**（容器只在建立時讀設定）：
   ```powershell
   docker compose --profile tunnel up -d --force-recreate
   ```
4. 驗證設定有進容器、預檢會過：
   ```powershell
   docker exec booking_crm_system_firebase-api-1 printenv CORS_ORIGINS
   curl.exe -s -o NUL -D - -X OPTIONS https://booking-api.herbage.dev/api/auth/login -H "Origin: https://booking.test.herbage.dev" -H "Access-Control-Request-Method: POST" -H "Access-Control-Request-Headers: authorization,content-type"
   ```
   預期 `HTTP/1.1 200 OK` 且 `access-control-allow-origin` 是送出的那個網址；不在清單裡的網址回 `400`。

---

## 7. CI/CD：push 就部署

`.github/workflows/ci.yml`：

| Job | 何時 | 做什麼 |
|---|---|---|
| 前端（tsc、build、oxlint） | PR、push main | 型別檢查、打包、lint |
| 資料庫與後端 | PR、push main | SQL Server 容器從空資料庫建 schema + seed，跑 pytest |
| 後端 Docker image | PR、push main | build image 並啟動檢查 |
| **部署前端（Firebase Hosting）** | **只在 push main**，且上面三個都通過 | 以 repo Variables 打包，`FirebaseExtended/action-hosting-deploy` 部署到 live channel |

- 沒設 `FIREBASE_PROJECT_ID` 時部署 job 顯示 skipped（不算失敗）。
- `VITE_API_BASE_URL` 沒設或不是 `https://` 開頭，直接擋下不部署。
- 手動 **Run workflow** 時部署 job 會略過（只在 push 觸發）。沒有新 commit 又想重新部署：
  ```powershell
  git commit --allow-empty -m "重新部署"
  git push
  ```
- 到 GitHub **Actions** 看「部署前端（Firebase Hosting）」變綠就完成。

### 手動部署（不經 CI，選用）

```powershell
Copy-Item frontend\.env.example frontend\.env.production.local   # 填 VITE_API_BASE_URL，不進 git
npm --prefix frontend run build
cd frontend
npx firebase-tools login
npx firebase-tools deploy --only hosting --project booking-crm-7b160
```

### 上線檢查

- 開前端網址，用 seed 帳號登入（密碼見 `db/seed/seed_mock_data.sql` 開頭），預約排程有載入。
- 任一頁按 F5，不會 404（`firebase.json` 的 rewrite 生效）。
- 登入出現「無法連線到伺服器」：F12 看 Console，有 CORS 錯誤就回第 6 節（網址打錯或容器沒重建）。

---

## 8. 自訂網域（Cloudflare 子網域取代 Firebase 網址）

以 `booking.test.herbage.dev` 為例。

1. Firebase Console → **Hosting → 新增自訂網域** → 輸入 `booking.test.herbage.dev`，**不勾**重新導向。設定模式用**快速設定**，會給一筆紀錄：

   | 記錄類型 | 網域名稱 | 值 |
   |---|---|---|
   | CNAME | `booking.test.herbage.dev` | `booking-crm-7b160.web.app` |

2. Cloudflare → `herbage.dev` → **DNS → Records → Add record**：

   | 欄位 | 值 |
   |---|---|
   | Type | **CNAME**（不是 A） |
   | Name | `booking.test`（Cloudflare 自動接 `.herbage.dev`） |
   | Target | `booking-crm-7b160.web.app` |
   | Proxy status | **DNS only（灰色雲朵）** |
   | TTL | Auto |

   - ⚠️ **一定要灰色**：橘色時 Cloudflare 擋在 Firebase 前面，Firebase 驗證不到網域、發不了憑證；而且 `booking.test.herbage.dev` 是兩層子網域，Cloudflare 免費憑證只涵蓋一層（`*.herbage.dev`），會出現 SSL 錯誤。灰色時憑證由 Firebase 提供。
   - `booking-api` 那筆是 tunnel 建的（橘色），不要動。
3. 回 Firebase 驗證，等狀態變成「**已連結**」（幾分鐘到最多 24 小時；這之前開網址出現憑證錯誤是正常的）。
4. 把新網址加進後端 `CORS_ORIGINS` 並重建容器（第 6 節）。
5. 不用改 `VITE_API_BASE_URL`、不用重新部署。登入狀態依網址分開存，新網址第一次要重新登入。Firebase 預設網址關不掉；只想讓人用新網址，就把預設網址從 `CORS_ORIGINS` 拿掉（那些網址會無法登入）。

驗證 DNS：
```powershell
nslookup booking.test.herbage.dev
```

---

## 9. 日常操作

### 啟動 / 停止後端與 tunnel

```powershell
cd D:\personal_project\booking_CRM_system_firebase
docker compose --profile tunnel up -d          # 啟動（改過後端程式加 --build）
docker compose --profile tunnel up -d --build  # 後端程式有改時
docker compose ps                               # 看狀態（api 要 healthy）
docker compose --profile tunnel down            # 停止
```

電腦關機時 API 就停了。展示前確認 Docker Desktop 設成登入時啟動（容器是 `restart: unless-stopped`，Docker 起來就會自動拉起）。

### 從原專案帶入新功能

remote：`origin` = 本 repo，`upstream` = 原專案（push 已停用，不會推回原專案）。

```powershell
git fetch upstream
git merge upstream/main     # 衝突通常在 ci.yml 或文件，保留本 repo 的部署設定
git push                    # 觸發 CI，通過後自動部署前端
```

後端有改：再 `docker compose --profile tunnel up -d --build`。資料庫有新的 migration：用 `db/deploy.ps1 -Migrations V0xx_xxx.sql` 手動套用。

### 只有前端會自動部署

| 部分 | 怎麼更新 |
|---|---|
| 前端 | push main → 自動 |
| 後端 | 手動 `docker compose ... up -d --build` |
| 資料庫 | 手動 `db/deploy.ps1` |

---

## 10. 疑難排解

| 狀況 | 原因 / 解法 |
|---|---|
| Tunnel 建立頁一直「Waiting for your tunnel to connect」 | 先 `docker compose --profile tunnel up -d`，連上後才能 Continue |
| `Provided Tunnel token is not valid` | token 不完整或多了空白、引號 |
| Service URL 顯示 Invalid format | 要寫 `http://api:8000`（含協定） |
| API 回 `502 Bad Gateway` | tunnel 通但連不到後端：Service URL 是否 `http://api:8000`、`docker compose ps` 的 api 是否 healthy |
| API 回 `403 請透過正式網址連線` | `ORIGIN_SECRET` 有值，要留白 |
| 瀏覽器 CORS 錯誤 / 預檢 400 | `CORS_ORIGINS` 沒有這個前端網址，或改完沒 `--force-recreate` |
| 部署 job 顯示 skipped | 沒設 `FIREBASE_PROJECT_ID`，或不是 push main 觸發 |
| 部署 job 權限錯誤 | service account 加 **API 金鑰檢視者** 角色 |
| 前端打開但所有 API 失敗、拿到 HTML | 打包時沒有 `VITE_API_BASE_URL` |
| 重新整理頁面 404 | `firebase.json` 的 rewrite 沒部署上去 |
| 自訂網域憑證錯誤 / 驗證不過 | Cloudflare 那筆 CNAME 要是**灰色** DNS only；剛設定時等它發憑證 |
| Google Cloud Console 看不到 Firebase 專案 | 帳號不同、選擇器只顯示「最近」、或機構篩選；從 Firebase 專案設定的「管理服務帳戶權限」點過去 |

---

## 11. 機密與安全

| 機密 | 放哪 | 不可以 |
|---|---|---|
| `TUNNEL_TOKEN` | 根目錄 `.env` | commit、貼到聊天 |
| Firebase service account 金鑰 | GitHub Secret `FIREBASE_SERVICE_ACCOUNT` | 留在電腦或專案資料夾 |
| `JWT_SECRET`、資料庫密碼（含 `booking_client_api`） | `backend/.env`、`backend/.env.docker` | commit |
| LINE Channel secret | 不需要，不要放進任何設定 | — |

- `.env`、`backend/.env`、`backend/.env.docker` 都被 `.gitignore` 排除。
- `AUTH_MODE` 一律 `jwt`。
- API 對整個網際網路開放（tunnel 不限來源），登入失敗次數限制尚未實作，展示完不用時可 `docker compose --profile tunnel down` 關掉對外入口。

---

## 12. LINE LIFF（客戶綁定與查預約）

客戶在 LINE 裡開 `liff.html`：第一次輸入電話 + 姓名綁定，之後看到自己即將到來的預約。

| 項目 | 值 |
|---|---|
| LINE Login Channel ID | `2009314192` |
| LIFF ID | `2009314192-pYpbCwgr` |
| LIFF 網址（給客戶點的） | `https://liff.line.me/2009314192-pYpbCwgr` |

兩個值都不是機密。**Channel secret 用不到**：後端用 LINE 的公鑰自己驗證 ID token。

### 12-1. LINE Developers 設定

LINE Login channel → **LIFF** 分頁 → 這個 LIFF app：

| 欄位 | 值 |
|---|---|
| Endpoint URL | `https://booking.test.herbage.dev/liff.html` |
| Scopes | **`openid`** 一定要勾（沒勾拿不到 ID token，所有 API 都 401）；`profile` 可勾 |
| Size | Full |

- Channel 還在 **Developing** 時，只有 channel 管理員和 **Roles** 裡加的測試者能登入；要給其他人用，先加成測試者或改成 **Published**。

### 12-2. 資料庫

1. 建立新的 view `vw_client_line_profile`（`GET /api/liff/me` 用）：
   ```powershell
   ./db/deploy.ps1
   ```
2. 重跑 `db/security/setup_logins.sql`，把新 view 授權給 `role_client`（兩個密碼都要帶；login 已存在時不會改密碼）：
   ```powershell
   sqlcmd -S localhost -I -f 65001 -b -C -i db/security/setup_logins.sql -v APP_API_PASSWORD="..." CLIENT_API_PASSWORD="..."
   ```
   `booking_client_api` 的密碼忘了：`ALTER LOGIN booking_client_api WITH PASSWORD = N'...'` 重設。

### 12-3. 後端設定

`backend/.env`（Docker 也會讀）：
```
LINE_CHANNEL_ID=2009314192
```

`backend/.env.docker`（客戶 API 用受 RLS 限制的帳號，**一定要設**；沒設會沿用 `booking_app_api`，它沒有客戶 view 的權限，`/api/liff` 回 500）：
```
CLIENT_DB_CONNECTION_STRING=Driver={ODBC Driver 18 for SQL Server};Server=host.docker.internal,1433;Database=booking_sys;UID=booking_client_api;PWD=<密碼>;TrustServerCertificate=yes;
```

重建容器（後端程式有改，要 `--build`）：
```powershell
docker compose --profile tunnel up -d --build --force-recreate
```

驗證（沒帶 token 應回 401；回 404「未啟用 LINE 功能」= `LINE_CHANNEL_ID` 沒進容器）：
```powershell
curl.exe -s https://booking-api.herbage.dev/api/liff/me
```

### 12-4. 前端

GitHub repo Variables 設 `VITE_LIFF_ID`（第 5 節），push main 後 CI 重新打包部署。LIFF 頁面與員工後台同一個網域，`CORS_ORIGINS` 不用改。

### 12-5. 實測

1. 手機 LINE 開 `https://liff.line.me/2009314192-pYpbCwgr`（傳給自己再點）。
2. 第一次出現綁定畫面：輸入 seed 客戶的電話與姓名（員工後台的客戶列表查得到）。
3. 綁定後顯示「〇〇〇 您好」與即將到來的預約；在員工後台幫這位客戶約一堂課，重新開啟 LIFF 會出現。
4. 員工後台的客戶列表，這位客戶出現 LINE 標籤。

| 狀況 | 原因 / 解法 |
|---|---|
| 「尚未設定 LIFF ID」 | 打包時沒有 `VITE_LIFF_ID`：設 GitHub Variable 後重新部署 |
| 「LINE 初始化失敗」 | LIFF ID 打錯，或 Endpoint URL 與開啟的網址網域不同 |
| 「LINE 登入已過期」（一開就出現） | 看 `docker compose logs api` 的原因：`LIFF 請求沒有帶 LINE ID token` = Scopes 沒勾 `openid`（勾了之後關掉頁面重開、同意授權；沒跳出同意畫面就到 LINE 的「設定 → 帳號 → 已連結的應用程式」解除連結再開）；`InvalidAudienceError` = 後端 `LINE_CHANNEL_ID` 與 LIFF 所在 channel 不同 |
| 「未啟用 LINE 功能」 | 後端沒有 `LINE_CHANNEL_ID`，或改完沒重建容器 |
| 「資料庫發生錯誤」 | `CLIENT_DB_CONNECTION_STRING` 沒設 / 密碼錯，或 `setup_logins.sql` 沒重跑（新 view 沒授權）；看 `docker compose logs api` |
| 「查無符合的客戶資料」 | 電話或姓名不符；電話要與建檔時完全相同（只留數字） |
| 外部瀏覽器開 LIFF 網址 | 會先導到 LINE 登入，登入完回到頁面 |
