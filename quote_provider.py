"""報價來源抽象介面與實作（yfinance / Fugle API）"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
import requests
import yfinance as yf
from dotenv import load_dotenv

PRICE_COLUMNS = ["code", "prev_close", "last_price", "change_pct"]
HISTORY_COLUMNS = ["date", "code", "close", "change_pct"]


def _extract_close_series(
    data: pd.DataFrame, code: str, single_ticker: bool
) -> pd.Series:
    if single_ticker:
        return data["Close"].dropna()
    if code in data.columns.get_level_values(0):
        return data[code]["Close"].dropna()
    return pd.Series(dtype=float)


class QuoteProvider(ABC):
    """報價來源介面，方便切換 yfinance 與盤中即時 API（如 Fugle）。"""

    name: str = "base"

    @abstractmethod
    def fetch_prices(self, codes: list[str]) -> pd.DataFrame:
        """回傳欄位：code, prev_close, last_price, change_pct"""

    @abstractmethod
    def fetch_recent_history(self, codes: list[str], days: int = 5) -> pd.DataFrame:
        """回傳欄位：date, code, close, change_pct"""


class YFinanceProvider(QuoteProvider):
    """使用 yfinance 抓取台股報價（約延遲 15 分鐘）。"""

    name = "yfinance"

    def fetch_prices(self, codes: list[str]) -> pd.DataFrame:
        if not codes:
            return pd.DataFrame(columns=PRICE_COLUMNS)

        data = yf.download(
            codes,
            period="5d",
            group_by="ticker",
            threads=True,
            progress=False,
        )
        if data.empty:
            return pd.DataFrame(columns=PRICE_COLUMNS)

        rows = []
        single_ticker = len(codes) == 1 and not isinstance(data.columns, pd.MultiIndex)
        for code in codes:
            try:
                closes = _extract_close_series(data, code, single_ticker)
                if len(closes) < 2:
                    continue
                prev = float(closes.iloc[-2])
                last = float(closes.iloc[-1])
                if prev == 0:
                    continue
                rows.append(
                    {
                        "code": code,
                        "prev_close": prev,
                        "last_price": last,
                        "change_pct": (last - prev) / prev * 100,
                    }
                )
            except Exception:
                continue
        return pd.DataFrame(rows, columns=PRICE_COLUMNS)

    def fetch_recent_history(self, codes: list[str], days: int = 5) -> pd.DataFrame:
        if not codes or days <= 0:
            return pd.DataFrame(columns=HISTORY_COLUMNS)

        data = yf.download(
            codes,
            period="15d",
            group_by="ticker",
            threads=True,
            progress=False,
        )
        if data.empty:
            return pd.DataFrame(columns=HISTORY_COLUMNS)

        rows = []
        single_ticker = len(codes) == 1 and not isinstance(data.columns, pd.MultiIndex)
        for code in codes:
            try:
                closes = _extract_close_series(data, code, single_ticker)
                if len(closes) < 2:
                    continue
                pct = closes.pct_change() * 100
                recent = (
                    pd.DataFrame({"close": closes, "change_pct": pct})
                    .dropna()
                    .tail(days)
                )
                for idx, r in recent.iterrows():
                    rows.append(
                        {
                            "date": pd.Timestamp(idx).strftime("%Y-%m-%d"),
                            "code": code,
                            "close": float(r["close"]),
                            "change_pct": float(r["change_pct"]),
                        }
                    )
            except Exception:
                continue
        return pd.DataFrame(rows, columns=HISTORY_COLUMNS)


class FugleProvider(QuoteProvider):
    """使用 Fugle MarketData REST API 抓取盤中即時報價（API Key 由 .env 讀取）。"""

    name = "fugle"
    BASE_URL = "https://api.fugle.tw/marketdata/v1.0/stock/intraday/quote"

    def __init__(self, api_key: str | None = None, max_workers: int = 8) -> None:
        load_dotenv()
        self.api_key = (api_key or os.getenv("FUGLE_API_KEY") or "").strip()
        if not self.api_key:
            raise ValueError(
                "找不到 FUGLE_API_KEY，請在 .env 或環境變數中設定。"
            )
        self.max_workers = max_workers
        self._history_fallback = YFinanceProvider()

    @staticmethod
    def _to_symbol(code: str) -> str:
        return code.split(".")[0]

    def _fetch_one(self, session: requests.Session, code: str) -> dict | None:
        symbol = self._to_symbol(code)
        try:
            resp = session.get(
                f"{self.BASE_URL}/{symbol}",
                headers={"X-API-KEY": self.api_key},
                timeout=10,
            )
            if resp.status_code != 200:
                return None
            payload = resp.json()
            prev = payload.get("previousClose") or payload.get("referencePrice")
            last = (
                payload.get("lastPrice")
                or payload.get("closePrice")
                or (payload.get("lastTrade") or {}).get("price")
            )
            if prev is None or last is None or float(prev) == 0:
                return None
            prev_f = float(prev)
            last_f = float(last)
            return {
                "code": code,
                "prev_close": prev_f,
                "last_price": last_f,
                "change_pct": (last_f - prev_f) / prev_f * 100,
            }
        except Exception:
            return None

    def fetch_prices(self, codes: list[str]) -> pd.DataFrame:
        if not codes:
            return pd.DataFrame(columns=PRICE_COLUMNS)

        rows = []
        with requests.Session() as session:
            with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                futures = {
                    pool.submit(self._fetch_one, session, code): code
                    for code in codes
                }
                for fut in as_completed(futures):
                    row = fut.result()
                    if row is not None:
                        rows.append(row)
        return pd.DataFrame(rows, columns=PRICE_COLUMNS)

    def fetch_recent_history(self, codes: list[str], days: int = 5) -> pd.DataFrame:
        # 近 5 日日線歷史沿用 yfinance，避免消耗大量盤中即時 API 配額
        return self._history_fallback.fetch_recent_history(codes, days=days)


def get_provider(source: str | None = None) -> QuoteProvider:
    """依 .env 的 QUOTE_PROVIDER（或指定參數）回傳對應的 QuoteProvider。"""
    load_dotenv()
    selected = (source or os.getenv("QUOTE_PROVIDER") or "yfinance").strip().lower()
    if selected == "fugle":
        return FugleProvider()
    if selected == "yfinance":
        return YFinanceProvider()
    raise ValueError(f"不支援的 QUOTE_PROVIDER: {selected!r}（可選：yfinance, fugle）")
