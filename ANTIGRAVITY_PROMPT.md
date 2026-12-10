# 貼到 Antigravity 的提示詞

我是 Kuo，正在做一個台股題材概念股熱門類股追蹤器。

現況：
- 專案在 tw-concept-tracker/，已有 data/concept_stocks.csv（11 個題材、469 筆，欄位 concept,code,name）
- sector.py 會用 yfinance 抓價，算每個題材的平均漲幅、上漲占比、漲停家數、領漲股
- app.py 是 Streamlit 儀表板 MVP

請幫我依序完成，不要一次改太多：

1. 先跑 `python sector.py`，確認能抓到價、算出排名，修掉任何錯誤。
2. 幫 app.py 加上：依漲幅排序的熱力圖、近 5 日題材強弱比較。
3. 把報價來源抽成一個介面，讓我之後可以切換成 Fugle API（盤中即時），API Key 從 .env 讀，不要寫死。
4. 加一個 GitHub Actions，每天收盤後自動跑一次，輸出當天排名到 data/daily/。

每次改完都告訴我改了什麼、怎麼測試。
