# 台股 AI 儀表板（自建版）

仿參考系統做的本機版台股分析儀表板。FastAPI 後端抓 FinMind 資料、用 pandas 算技術與籌碼指標，
前端單頁 14 個分頁、44 個面板，用 ECharts 繪製。整包跑在一個 Docker 容器裡。

> 所有分數都是**規則式指標**，不是獲利機率、也不是預測。資料為**日線**，非即時報價。
> 本系統無分點進出資料，**無法辨認實際主力**。本專案不構成投資建議。

---

## 快速啟動

```powershell
docker compose up -d --build
```

開啟 <http://127.0.0.1:8091>

停止：

```powershell
docker compose down
```

連接埠固定綁 `127.0.0.1:8091`（只限本機連線），避開既有的 8080 / 8088 / 8090。

---

## FinMind Token

填在專案根目錄的 `.env`：

```
FINMIND_TOKEN=你的token
CACHE_TTL_SECONDS=900
```

改完跑 `docker compose up -d` 重啟（不用重 build）。
到 <http://127.0.0.1:8091/api/health> 看到 `"finmind_token": true`，或在「API 設定」頁確認。

基於安全考量，不開放從瀏覽器寫入 token。

---

## 分頁與面板

| 分頁 | 面板 |
|---|---|
| **總覽** | 01 主K線圖（MA5/10/20/60＋布林＋壓力支撐＋合理價標線）、02 AI 決策核心、03 多維度判讀雷達、04 AI 籌碼熱區圖、05 風險雷達圖、06 累積型情境路徑圖、07 成交價格結構分布、08 法人行為計量、09 短線風險評分 |
| **主力動能** | 10 AI 多空能量條、11 健康度綜合評估表、12 主力動態信號燈、13 個股情緒評分、14 AI 信心維度、15 籌碼異動摘要、16 買賣力分布圖、17 多空強度分布、18 主力追蹤總評判 |
| **K線工作台** | 19 日／週／月K 切換、範圍 60–500 根、疊圖（均線／布林／型態辨識）、副圖（ATR／OBV／DMI／乖離率／RSI／MACD／KD）、畫線工具（趨勢線／水平線／斐波那契／擦除／復原／清除） |
| **朱家泓分析** | 45 戰法總評、46 四大金剛（波浪型態／均線／K 線／成交量）、47 轉折波與進場訊號圖、48 進場條件檢查表、49 操作計畫（停損停利）、50 歷史訊號與事後表現 |
| **產業星鏈** | 20 產業星鏈圖（同業關聯網絡）、21 同業相對位置與明細表 |
| **產業比較** | 22 同業漲跌比較、23 同業連動性散布圖 |
| **基本面** | 24 月營收、25 本益比／淨值比河流圖、26 股利與殖利率、27 外資持股比率 |
| **財報估值** | 28 損益表趨勢、29 三率與 EPS、30 合理價推估、31 財務摘要表 |
| **籌碼風險** | 32 融資融券餘額、33 外資持股摘要、34 法人累積買賣超、35 法人明細 |
| **AI 研判** | 36 AI 綜合研判（文字彙整）、37 訊號清單 |
| **新聞情緒** | 38 未啟用，需外接新聞來源（見「已知限制」） |
| **持倉警示** | 39 新增持倉、40 持倉與停損停利警示（資料只存在本機瀏覽器） |
| **策略回測** | 41 五種規則式策略、淨值曲線、回檔圖、逐筆交易 |
| **任務報告** | 42 完整分析報告彙整 |
| **API 設定** | 43 服務狀態、44 資料集取得狀況 |

ETF（如 00878）沒有月營收、本益比、財報、股利資料，那些面板會顯示「未取得」，其餘照常運作。

### 響應式

| 寬度 | 版面 |
|---|---|
| > 1440px | 側邊欄固定、卡片最多 4 欄 |
| 1200–1440px | 卡片 2–3 欄 |
| 900–1200px | 卡片 2 欄 |
| ≤ 900px | 側邊欄收成抽屜（左上 ☰ 開啟，點背景或 Esc 關閉），卡片 1–2 欄並同列齊高 |
| ≤ 760px | 單欄、數字卡 2 欄、工具列橫向捲動、搜尋列獨立一行、圖表縮小並改用可捲動圖例 |

圖表版面有一部分是依容器像素計算的（星鏈半徑、環形圖圓心），所以每個圖都掛了
`ResizeObserver`，換分頁、開合抽屜、手機轉向都會重算，不是只靠 `window.resize`。
搜尋框在手機上字級設 16px，避免 iOS Safari 自動放大頁面。
也支援 `prefers-reduced-motion`，使用者若關閉動畫效果就不播放轉場。

### 匯出

頂端工具列：下載本頁 PNG（自動拼版）、下載全部圖表 PNG、下載資料 CSV（含 BOM，Excel 可直接開）、
下載離線報告 HTML（內嵌圖表，可單獨傳閱）、列印／PDF（有專用列印樣式）。

---

## API

| 路徑 | 說明 |
|---|---|
| `GET /api/stock/{代號}` | 主資料：行情、指標、六維評分、全部面板。可帶 `?days=400&bars=260` |
| `GET /api/kline/{代號}` | K線工作台專用。`?period=D\|W\|M&bars=120`，含 DMI、乖離率、型態 |
| `GET /api/chu/{代號}` | 朱家泓技術分析法的規則式檢查。`?bars=120` |
| `GET /api/industry/{代號}` | 產業星鏈與同業比較。`?top=14&days=120` |
| `GET /api/fundamentals/{代號}` | 股利政策與財務報表 |
| `GET /api/backtest/{代號}` | 策略回測。`?strategy=ma_cross&days=1200` |
| `GET /api/strategies` | 可用策略清單 |
| `GET /api/health` | 健康檢查，含 token 是否生效 |
| `POST /api/cache/clear` | 清後端快取、強制重抓 |
| `GET /api/docs` | FastAPI 自動產生的 API 文件 |

後端對同一組查詢有 15 分鐘記憶體快取；全市場快照（同業排序用）快取 1 小時。

---

## 專案結構

```
backend/
  app/
    main.py          FastAPI 路由、組裝回傳 payload
    finmind.py       FinMind 呼叫與快取（錯誤收集成 warnings，不中斷整頁）
    market.py        同業排序（TWSE／TPEx 全市場快照）與相關性
    indicators.py    MA/布林/RSI/ATR/OBV/MACD/KD/DMI/乖離/VWAP、K線型態與結構辨識
    analysis.py      六維評分、主力語意、風險、量價分布
    panels.py        各面板的規則式運算
    fundamentals.py  股利、財報、評價河流圖
    strategy.py      策略回測引擎
  static/
    index.html
    assets/core.js      共用狀態、格式化、圖表工廠
    assets/panels.js    總覽／主力動能／籌碼／基本面面板
    assets/tools.js     K線工作台、產業、財報、回測、持倉、報告
    assets/app.js       分頁切換、資料載入、匯出
    assets/styles.css   深色／淺色主題
    assets/echarts.min.js（已內嵌，離線可用）
docker-compose.yml
.env                 FinMind token（已在 .gitignore）
```

---

## 指標怎麼算的

門檻與權重全部集中在 `backend/app/analysis.py` 與 `panels.py`，直接改常數即可。

- **綜合評分**：趨勢 25%、動能 20%、籌碼 20%、法人 15%、波動 10%、流動性 10%。
  80↑ A、65↑ B、50↑ C、35↑ D，其餘 E。
- **法人／籌碼相關分數**：用**個股自身歷史分位數**，不是固定張數門檻。
  否則台積電這種大型股會永遠貼在 0% 或 100%。50% 代表與該股平時相當。
- **主力語意**：「收盤相對 20 日 VWAP 的位置」×「近 5 日三大法人淨買賣超」交叉判斷。
- **多空能量條**：近 20 日紅K（收盤≥開盤）與黑K的成交量比值。
- **籌碼熱區**：量價分布依目前股價切成壓力／支撐／價平／大量／密集區，各自獨立取佔比。
- **情境路徑圖**：近 120 日對數報酬的 mu/sigma，常態假設推算 1/3/5/10 日後的 10/25/50/75/90 百分位。
  ±2% 為震盪門檻。**這是模型情境，不是預測。**
- **合理價**：近 5 年本益比中位數 × 目前推估每股盈餘。只適用於獲利穩定的公司。
- **朱家泓分析**：依其公開著作的方法整理成規則，**非本人意見**。轉折波以 MA5 切分（跌破確認頭、站回確認底）；頭頭高底底高＝多頭。進場訊號為回後買上漲、盤整突破、彈後空下跌、盤整跌破；攻擊量門檻 1.3 倍、長紅黑 K 實體 2%、月線乖離警戒 15%，常數在 `backend/app/chu.py` 開頭。
- **回測**：訊號隔日收盤成交（避免偷看），單邊成本以手續費 3 折＋證交稅粗估，不含滑價。

---

## 已知限制

- **無分點進出資料**，FinMind 沒有這塊，所以「主力行為」是由法人與價量推導的規則式說法，
  不是真正的主力籌碼追蹤。
- **無即時報價**，最新資料為上一個交易日收盤。
- **新聞情緒未啟用**：FinMind 不提供新聞與輿情，也沒有公開穩定的免費中文財經新聞 API，
  所以這頁沒有放假資料。要啟用的話在 `backend/app/` 加一個 news adapter，
  回傳標題與情緒分數，再掛 `/api/news/{stock_id}` 路由即可。
- **產業分類較粗**：FinMind 的 `industry_category` 只給一層，台積電歸在「電子工業」（547 檔），
  不像參考系統有「半導體業」這種細分類。同業排序結果會因此不同。
- **股利資料有落差**：FinMind 的股利資料以「所屬年度」彙總，最新一季可能尚未更新，
  因此當年度合計可能少於其他網站顯示的金額。
- **外資持股**為集保／證交所申報資料，申報日偶有落後一個交易日。
- **持倉資料只存在瀏覽器 localStorage**，換瀏覽器或清快取就會不見，也不會同步到其他裝置。

---

## 部署到 Cloudflare（Python Workers）

線上版：<https://stock2.ryan-hsieh728.workers.dev>

同一份 `backend/app` 程式同時支援 Docker 與 Cloudflare Workers：

| 檔案 | 用途 |
| --- | --- |
| `wrangler.jsonc` | Worker 設定；`backend/static` 由 Workers Static Assets 直接提供 |
| `backend/entry.py` | Worker 進入點，只處理 `/api/*` |
| `backend/fastapi_lite.py` | Workers 上取代 FastAPI 的輕量路由（pandas + FastAPI 會超過啟動記憶體上限） |
| `pyproject.toml` / `pylock.toml` | Worker 用的 Python 套件（Pyodide 版 pandas、numpy） |
| `tools/vendor_worker_deps.py` | 把 `pylock.toml` 的套件下載到 `python_modules/` |

設定 FinMind token（只需一次，沒設會用匿名額度，很快就 402）：

```powershell
npx wrangler secret put FINMIND_TOKEN
```

改完程式後重新部署：

```powershell
uv run python tools/vendor_worker_deps.py
```

```powershell
npx wrangler deploy
```

注意事項：

- 線上版沒有登入保護，知道網址的人都能使用你的 FinMind 額度。
- Workers 免費方案的 CPU 額度是每個請求 10ms，個股頁一次運算約 0.3–0.8 秒，
  目前可以跑，但使用量一大可能被 Cloudflare 以 1102 錯誤限流；屆時需升級 Workers Paid。
- Workers 上的時間是 UTC，`generated_at` 會比台灣時間慢 8 小時。
- Workers 版沒有 `/api/docs`。
