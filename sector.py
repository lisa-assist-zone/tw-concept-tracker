"""台股題材概念股 — 核心計算

MVP 邏輯：
1. 讀 data/concept_stocks.csv（concept,code,name）
2. 透過 quote_provider 介面抓每檔的昨收和最新價，算漲幅 %
3. 依 concept 分組，算平均漲幅、上漲占比、漲停家數、領漲股
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from quote_provider import QuoteProvider, get_provider

TW_TZ = timezone(timedelta(hours=8))


def load_concepts(path: str = "data/concept_stocks.csv") -> pd.DataFrame:
    df = pd.read_csv(path)
    # 去掉重複的同一題材同一檔
    return df.drop_duplicates(subset=["concept", "code"])


def fetch_prices(
    codes: list[str], provider: QuoteProvider | None = None
) -> pd.DataFrame:
    """回傳 code, prev_close, last_price, change_pct"""
    active_provider = provider or get_provider()
    return active_provider.fetch_prices(codes)


def fetch_recent_history(
    codes: list[str], days: int = 5, provider: QuoteProvider | None = None
) -> pd.DataFrame:
    """回傳近 N 個交易日的 date, code, close, change_pct"""
    active_provider = provider or get_provider()
    return active_provider.fetch_recent_history(codes, days=days)


def sector_recent_strength(
    concepts: pd.DataFrame, history: pd.DataFrame, days: int = 5
) -> pd.DataFrame:
    """依日期與題材分組，計算近幾日每日平均漲幅%"""
    if concepts.empty or history.empty or "code" not in history.columns:
        return pd.DataFrame(columns=["date", "concept", "平均漲幅%"])
    df = concepts.merge(history, on="code", how="inner")
    if df.empty:
        return pd.DataFrame(columns=["date", "concept", "平均漲幅%"])

    grouped = (
        df.groupby(["date", "concept"], as_index=False)["change_pct"]
        .mean()
        .rename(columns={"change_pct": "平均漲幅%"})
    )
    latest_dates = sorted(grouped["date"].unique())[-days:]
    grouped = grouped[grouped["date"].isin(latest_dates)].copy()
    grouped["平均漲幅%"] = grouped["平均漲幅%"].round(2)
    return grouped.sort_values(["date", "平均漲幅%"], ascending=[True, False])


def sector_ranking(concepts: pd.DataFrame, prices: pd.DataFrame) -> pd.DataFrame:
    """依題材分組，算出熱門排名"""
    if concepts.empty or prices.empty or "code" not in prices.columns:
        return pd.DataFrame()
    df = concepts.merge(prices, on="code", how="inner")
    if df.empty:
        return df

    def summarise(g: pd.DataFrame) -> pd.Series:
        up = (g["change_pct"] > 0).sum()
        limit_up = (g["change_pct"] >= 9.5).sum()
        top = g.nlargest(3, "change_pct")
        leaders = "、".join(
            f"{r['name']}({r['code']}) {r['change_pct']:.1f}%" for _, r in top.iterrows()
        )
        return pd.Series(
            {
                "檔數": len(g),
                "平均漲幅%": round(g["change_pct"].mean(), 2),
                "上漲家數": int(up),
                "上漲占比%": round(up / len(g) * 100, 1),
                "漲停家數": int(limit_up),
                "領漲股": leaders,
            }
        )

    result = df.groupby("concept").apply(summarise, include_groups=False)
    result = result.reset_index().sort_values(
        by=["平均漲幅%", "上漲占比%"], ascending=False
    )
    return result


def save_daily_ranking(
    ranking: pd.DataFrame,
    output_dir: str | Path = "data/daily",
    date_str: str | None = None,
) -> Path | None:
    """將當天題材排名輸出成 data/daily/YYYY-MM-DD.csv。"""
    if ranking.empty:
        return None
    target_date = date_str or datetime.now(TW_TZ).strftime("%Y-%m-%d")
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{target_date}.csv"

    export_df = ranking.copy()
    export_df.insert(0, "date", target_date)
    export_df.to_csv(out_path, index=False, encoding="utf-8-sig")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="台股題材概念股排名計算")
    parser.add_argument(
        "--save-daily",
        action="store_true",
        help="將排名結果輸出至 data/daily/YYYY-MM-DD.csv",
    )
    parser.add_argument(
        "--output-dir",
        default="data/daily",
        help="每日輸出目錄（預設：data/daily）",
    )
    args = parser.parse_args()

    provider = get_provider()
    print(f"報價來源：{provider.name}")
    concepts = load_concepts()
    print(f"題材數：{concepts['concept'].nunique()}，總筆數：{len(concepts)}")
    codes = sorted(concepts["code"].unique().tolist())
    prices = fetch_prices(codes, provider=provider)
    print(f"成功抓價：{len(prices)} / {len(codes)} 檔")
    ranking = sector_ranking(concepts, prices)
    if ranking.empty:
        print("無排名資料可輸出。")
        return
    print(ranking.to_string(index=False))

    if args.save_daily:
        out_path = save_daily_ranking(ranking, output_dir=args.output_dir)
        if out_path is not None:
            print(f"\n已輸出每日排名：{out_path}")


if __name__ == "__main__":
    main()
