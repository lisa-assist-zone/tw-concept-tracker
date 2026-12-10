"""Streamlit 儀表板 MVP：台股題材熱門類股"""

import altair as alt
import pandas as pd
import streamlit as st

from quote_provider import get_provider
from sector import (
    fetch_prices,
    fetch_recent_history,
    load_concepts,
    sector_ranking,
    sector_recent_strength,
)

st.set_page_config(page_title="台股題材熱門類股", layout="wide")
st.title("台股題材熱門類股")

try:
    active_provider = get_provider()
    provider_label = active_provider.name
except ValueError as err:
    st.error(f"報價來源設定錯誤：{err}")
    st.stop()

st.caption(
    f"資料來源：Yahoo 概念股 2026/12/10 快照＋資安補充；目前報價來源：`{provider_label}`，僅供觀察，非投資建議。"
)

concepts = load_concepts("data/concept_stocks.csv")

if st.button("重新整理報價"):
    st.cache_data.clear()


@st.cache_data(ttl=300)
def get_dashboard_data(provider_name: str):
    provider = get_provider(provider_name)
    codes = sorted(concepts["code"].unique().tolist())
    prices = fetch_prices(codes, provider=provider)
    ranking = sector_ranking(concepts, prices)
    history = fetch_recent_history(codes, days=5, provider=provider)
    recent_strength = sector_recent_strength(concepts, history, days=5)
    return ranking, prices, recent_strength


with st.spinner("抓取報價與近 5 日資料中…"):
    ranking, prices, recent_strength = get_dashboard_data(provider_label)

if ranking.empty:
    st.warning("抓不到報價，請稍後再試，或檢查網路 / yfinance 是否被限流。")
else:
    st.subheader("今日題材漲幅熱力圖（依平均漲幅排序）")
    hm_df = ranking.reset_index(drop=True).copy()
    cols_per_row = 4
    hm_df["col"] = hm_df.index % cols_per_row
    hm_df["row"] = hm_df.index // cols_per_row
    hm_df["label"] = hm_df.apply(
        lambda r: f"{r['concept']}\n{r['平均漲幅%']:+.2f}%", axis=1
    )
    max_abs = max(float(hm_df["平均漲幅%"].abs().max()), 1.0)
    hm_df["text_color"] = hm_df["平均漲幅%"].apply(
        lambda v: "#ffffff" if abs(v) > max_abs * 0.45 else "#111827"
    )

    heatmap = (
        alt.Chart(hm_df)
        .mark_rect(cornerRadius=6, stroke="#ffffff", strokeWidth=2)
        .encode(
            x=alt.X("col:O", axis=None),
            y=alt.Y("row:O", axis=None),
            color=alt.Color(
                "平均漲幅%:Q",
                scale=alt.Scale(
                    domain=[-max_abs, 0, max_abs],
                    range=["#16a34a", "#f3f4f6", "#dc2626"],
                ),
                legend=alt.Legend(title="平均漲幅%"),
            ),
            tooltip=[
                alt.Tooltip("concept:N", title="題材"),
                alt.Tooltip("平均漲幅%:Q", title="平均漲幅%", format="+.2f"),
                alt.Tooltip("上漲占比%:Q", title="上漲占比%", format=".1f"),
                alt.Tooltip("漲停家數:Q", title="漲停家數"),
                alt.Tooltip("檔數:Q", title="檔數"),
                alt.Tooltip("領漲股:N", title="領漲股"),
            ],
        )
    )
    text_layer = (
        alt.Chart(hm_df)
        .mark_text(fontSize=13, fontWeight="bold", lineBreak="\n")
        .encode(
            x=alt.X("col:O", axis=None),
            y=alt.Y("row:O", axis=None),
            text="label:N",
            color=alt.Color("text_color:N", scale=None),
        )
    )
    n_rows = int(hm_df["row"].max()) + 1
    st.altair_chart(
        (heatmap + text_layer)
        .resolve_scale(color="independent")
        .properties(height=max(n_rows * 85, 220)),
        use_container_width=True,
    )

    st.subheader("今天最熱的題材")
    st.dataframe(ranking, use_container_width=True, hide_index=True)

    st.subheader("近 5 日題材強弱比較")
    if recent_strength.empty:
        st.info("暫無近 5 日歷史資料。")
    else:
        summary_5d = (
            recent_strength.groupby("concept", as_index=False)["平均漲幅%"]
            .sum()
            .rename(columns={"平均漲幅%": "近5日累計漲幅%"})
            .sort_values("近5日累計漲幅%", ascending=False)
        )
        ordered_concepts = summary_5d["concept"].tolist()

        col_left, col_right = st.columns([3, 2])
        with col_left:
            matrix_df = recent_strength.copy()
            matrix_max = max(float(matrix_df["平均漲幅%"].abs().max()), 1.0)
            matrix_df["text_color"] = matrix_df["平均漲幅%"].apply(
                lambda v: "#ffffff" if abs(v) > matrix_max * 0.45 else "#111827"
            )
            matrix_base = alt.Chart(matrix_df).encode(
                x=alt.X("date:O", title="交易日"),
                y=alt.Y("concept:N", sort=ordered_concepts, title="題材（依近5日累計強弱排序）"),
            )
            matrix_rect = matrix_base.mark_rect(stroke="#ffffff", strokeWidth=1).encode(
                color=alt.Color(
                    "平均漲幅%:Q",
                    scale=alt.Scale(
                        domain=[-matrix_max, 0, matrix_max],
                        range=["#16a34a", "#f3f4f6", "#dc2626"],
                    ),
                    legend=alt.Legend(title="單日平均漲幅%"),
                ),
                tooltip=[
                    alt.Tooltip("date:N", title="日期"),
                    alt.Tooltip("concept:N", title="題材"),
                    alt.Tooltip("平均漲幅%:Q", title="單日平均漲幅%", format="+.2f"),
                ],
            )
            matrix_text = matrix_base.mark_text(fontSize=11).encode(
                text=alt.Text("平均漲幅%:Q", format="+.2f"),
                color=alt.Color("text_color:N", scale=None),
            )
            st.altair_chart(
                (matrix_rect + matrix_text)
                .resolve_scale(color="independent")
                .properties(height=380),
                use_container_width=True,
            )

        with col_right:
            cum_df = recent_strength.sort_values(["concept", "date"]).copy()
            cum_df["累計漲幅%"] = (
                cum_df.groupby("concept")["平均漲幅%"].cumsum().round(2)
            )
            line_chart = (
                alt.Chart(cum_df)
                .mark_line(point=True)
                .encode(
                    x=alt.X("date:O", title="交易日"),
                    y=alt.Y("累計漲幅%:Q", title="近5日累計平均漲幅%"),
                    color=alt.Color(
                        "concept:N",
                        sort=ordered_concepts,
                        legend=alt.Legend(title="題材"),
                    ),
                    tooltip=[
                        alt.Tooltip("date:N", title="日期"),
                        alt.Tooltip("concept:N", title="題材"),
                        alt.Tooltip("平均漲幅%:Q", title="當日漲幅%", format="+.2f"),
                        alt.Tooltip("累計漲幅%:Q", title="累計漲幅%", format="+.2f"),
                    ],
                )
                .properties(height=380)
            )
            st.altair_chart(line_chart, use_container_width=True)

    st.subheader("明細")
    concept = st.selectbox("選擇題材", sorted(concepts["concept"].unique()))
    detail = concepts[concepts["concept"] == concept].merge(
        prices, on="code", how="left"
    )
    detail = detail.sort_values("change_pct", ascending=False)
    st.dataframe(detail, use_container_width=True, hide_index=True)
