# 台股題材概念股熱門類股追蹤器 — MVP

即時觀察台灣股票各題材概念股的漲跌，找出當天最熱的類股。

資料來源：Yahoo 股市概念股（2026/12/10 快照）＋《數位時代》資安 20 檔
概念股總數：11 個題材、469 筆

## 檔案結構

```
tw-concept-tracker/
├── README.md                  # 這份說明
├── ANTIGRAVITY_PROMPT.md      # 貼到 Antigravity 繼續做的提示詞
├── requirements.txt
├── .gitignore
├── data/
│   └── concept_stocks.csv     # 題材對照表：concept,code,name
├── sector.py                  # 核心計算：抓價、算類股指標
└── app.py                     # Streamlit 儀表板 MVP
```

## 快速開始

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

打開 http://localhost:8501 就能看到今天各題材的排名。

## 熱門怎麼算

不是只看漲幅，一起看：

- 類股平均漲幅（%）
- 上漲家數占比（上漲檔數 / 總檔數）
- 漲停家數
- 領漲股（漲幅最大前 3 檔）
- 成交量（之後接 Fugle / FinMind 再加）

目前 MVP 用 yfinance 抓價，會有約 15 分鐘延遲，適合盤後檢視和原型驗證。
要做盤中即時，請把 `sector.py` 裡的 `fetch_prices()` 換成 Fugle API，
並把 API Key 放在 `.env`，不要寫進程式碼、不要推上 GitHub。

## 推上 GitHub

```bash
git init
git add .
git commit -m "init: tw concept tracker MVP"
git branch -M main
git remote add origin https://github.com/<你的帳號>/tw-concept-tracker.git
git push -u origin main
```

之後在 Antigravity 裡打開這個資料夾，貼上 `ANTIGRAVITY_PROMPT.md` 的內容繼續做。

## 注意

- 台股交易時間 09:00–13:30，盤中建議每 5 分鐘抓一次，不要太頻繁，避免被限流。
- 成分股會變動，定期對照 Yahoo 更新 `data/concept_stocks.csv`。
- 這是觀察工具，不是投資建議。
