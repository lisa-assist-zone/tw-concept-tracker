"""台股題材概念股 — 官方收盤資料版（證交所 TWSE + 櫃買中心 TPEx）

用途：yfinance 在 Muse 機器上曾抓到 0/335 時的備援。
兩邊都是免費 OpenAPI、免金鑰：
- 上市：https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL
  欄位 Date(民國 YYYMMDD), Code, Name, ClosingPrice, Change
- 上櫃：https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes
  欄位 Date(民國 YYYMMDD), SecuritiesCompanyCode, CompanyName, Close, Change
  注意 TPEx 的 Change 可能帶正負號與空白/換行，例如 "-0.37 \n"。

重要：兩邊更新時間不同。2026-12-11 19:25 實測 TPEx 已是 1151211，
TWSE 仍是 1151210。日期不一致時本程式直接拒絕合併，避免把不同
交易日的漲跌混在一起誤報。漲跌幅 = Change / (Close - Change) * 100。
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

import pandas as pd

from sector import load_concepts, sector_ranking

TWSE_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
# OpenAPI 的 STOCK_DAY_ALL 常比 TPEx 晚更新（2026-12-14 18:30 實測仍停在
# 12/11，TPEx 已是 12/14）；www 官方端點同日下午就已釋出當日收盤，
# 日期不一致時改用它，再與 TPEx 比對日期，仍不一致才拒絕合併。
TWSE_WWW_URL = "https://www.twse.com.tw/exchangeReport/STOCK_DAY_ALL?response=json"
TPEX_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
SNAPSHOT_DIR = Path(__file__).parent / "data" / "snapshots"


def _fetch_json(url: str) -> list[dict]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _to_float(value) -> float | None:
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def parse_twse(rows: list[dict]) -> tuple[str, dict[str, float]]:
    """回傳 (民國日期, {代號: 漲跌幅%})，代號不含 .TW"""
    dates = {str(r.get("Date", "")).strip() for r in rows if r.get("Date")}
    change_pct: dict[str, float] = {}
    for r in rows:
        close, change = _to_float(r.get("ClosingPrice")), _to_float(r.get("Change"))
        if close is None or change is None or close - change == 0:
            continue
        change_pct[str(r["Code"]).strip()] = change / (close - change) * 100
    return (dates.pop() if len(dates) == 1 else ""), change_pct


def parse_tpex(rows: list[dict]) -> tuple[str, dict[str, float]]:
    """回傳 (民國日期, {代號: 漲跌幅%})，代號不含 .TWO"""
    dates = {str(r.get("Date", "")).strip() for r in rows if r.get("Date")}
    change_pct: dict[str, float] = {}
    for r in rows:
        close, change = _to_float(r.get("Close")), _to_float(r.get("Change"))
        if close is None or change is None or close - change == 0:
            continue
        change_pct[str(r["SecuritiesCompanyCode"]).strip()] = (
            change / (close - change) * 100
        )
    return (dates.pop() if len(dates) == 1 else ""), change_pct


def _fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "ignore")


def parse_twse_www(text: str) -> tuple[str, dict[str, float]]:
    """www 端點回 CSV 文字（欄位：日期,證券代號,證券名稱,...,收盤價,漲跌價差,...）"""
    import csv
    import io

    dates: set[str] = set()
    change_pct: dict[str, float] = {}
    for row in csv.DictReader(io.StringIO(text)):
        date = str(row.get("日期", "")).strip().strip('"')
        if date:
            dates.add(date)
        close, change = _to_float(row.get("收盤價")), _to_float(row.get("漲跌價差"))
        if close is None or change is None or close - change == 0:
            continue
        change_pct[str(row.get("證券代號", "")).strip().strip('"')] = (
            change / (close - change) * 100
        )
    return (dates.pop() if len(dates) == 1 else ""), change_pct


def fetch_official_prices(codes: list[str]) -> tuple[str, pd.DataFrame]:
    """codes 形如 2330.TW / 6488.TWO；回傳 (民國日期, code/change_pct 表)"""
    twse_date, twse = parse_twse(_fetch_json(TWSE_URL))
    tpex_date, tpex = parse_tpex(_fetch_json(TPEX_URL))
    if twse_date != tpex_date:
        # OpenAPI 常晚 TPEx 一天；改抓 www 官方端點，日期對上才採用
        www_date, www = parse_twse_www(_fetch_text(TWSE_WWW_URL))
        if www_date and www_date == tpex_date:
            twse_date, twse = www_date, www
    if not twse_date or twse_date != tpex_date:
        raise RuntimeError(
            f"上市/上櫃資料日期不一致（TWSE={twse_date or '未知'}, "
            f"TPEx={tpex_date or '未知'}），拒絕合併不同交易日資料。"
        )
    rows = []
    for code in codes:
        bare, _, suffix = code.rpartition(".")
        primary, fallback = (tpex, twse) if suffix.upper() == "TWO" else (twse, tpex)
        # 清單裡不少上櫃股被標成 .TW（2026-12-12 實測 72 檔），
        # 只照後綴找會漏抓；上市/上櫃代號不重疊，找不到時改查另一邊。
        source = primary if bare in primary else fallback
        if bare in source:
            rows.append({"code": code, "change_pct": source[bare]})
    return twse_date, pd.DataFrame(rows)


def roc_to_yyyymmdd(roc_date: str) -> str:
    """民國 1151211 → 20261211"""
    return f"{int(roc_date[:3]) + 1911}{roc_date[3:]}"


def save_snapshot(roc_date: str, prices: pd.DataFrame) -> Path:
    """把當日漲跌幅存成快照，供多日強弱累積；同日重跑直接覆寫。"""
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SNAPSHOT_DIR / f"{roc_to_yyyymmdd(roc_date)}.csv"
    prices[["code", "change_pct"]].to_csv(path, index=False)
    return path


def multi_day_ranking(
    concepts: pd.DataFrame, max_days: int = 5
) -> tuple[list[str], pd.DataFrame]:
    """用最近 max_days 個交易日快照算累積漲跌幅排名。

    回傳 (實際用到的日期清單 YYYYMMDD, 排名表)。快照不足 2 日回傳空表。
    累積漲跌幅 = 連乘 (1 + 每日漲跌幅/100) - 1，只算每個交易日都有資料的股票。
    """
    files = sorted(SNAPSHOT_DIR.glob("*.csv"))[-max_days:]
    if len(files) < 2:
        return [f.stem for f in files], pd.DataFrame()
    snaps = {
        f.stem: pd.read_csv(f).set_index("code")["change_pct"] for f in files
    }
    days = [f.stem for f in files]
    common = set.intersection(*[set(s.index) for s in snaps.values()])
    cum = {}
    for code in common:
        value = 1.0
        for day in days:
            value *= 1 + snaps[day][code] / 100
        cum[code] = (value - 1) * 100
    cum_s = pd.Series(cum)
    rows = []
    for concept, group in concepts.groupby("concept"):
        members = [c for c in group["code"].unique() if c in cum]
        if not members:
            continue
        vals = cum_s[members]
        name_map = dict(zip(group["code"], group["name"]))
        top = vals.sort_values(ascending=False).head(3)
        leaders = "、".join(
            f"{name_map.get(c, c)}({c}) {v:.1f}%" for c, v in top.items()
        )
        rows.append(
            {
                "concept": concept,
                "檔數": len(members),
                f"{len(days)}日平均%": round(vals.mean(), 2),
                f"{len(days)}日中位數%": round(vals.median(), 2),
                "上漲家數": int((vals > 0).sum()),
                "領漲股": leaders,
            }
        )
    ranking = pd.DataFrame(rows).sort_values(
        by=f"{len(days)}日平均%", ascending=False
    )
    return days, ranking


if __name__ == "__main__":
    concepts = load_concepts(sys.argv[1] if len(sys.argv) > 1 else "data/concept_stocks.csv")
    codes = sorted(concepts["code"].unique().tolist())
    print(f"題材數：{concepts['concept'].nunique()}，總筆數：{len(concepts)}")
    try:
        roc_date, prices = fetch_official_prices(codes)
    except Exception as exc:  # 網路失敗或日期不一致都明說，不編造
        print(f"官方資料抓取失敗：{exc}")
        raise SystemExit(1)
    print(f"資料日期（民國）：{roc_date}，成功抓價：{len(prices)} / {len(codes)} 檔")
    if prices.empty:
        print("抓不到報價，請稍後再試。")
        raise SystemExit(1)
    print(sector_ranking(concepts, prices).to_string(index=False))
    snap_path = save_snapshot(roc_date, prices)
    print(f"\n已存當日快照：{snap_path}")
    days, multi = multi_day_ranking(concepts, max_days=5)
    if multi.empty:
        print(f"多日強弱：快照累積中（目前 {len(days)} 個交易日，滿 2 日開始計算）")
    else:
        print(
            f"\n近 {len(days)} 個交易日累積強弱（{days[0]}–{days[-1]}，"
            "只算每日都有資料的股票）："
        )
        print(multi.to_string(index=False))
