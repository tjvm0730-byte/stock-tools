"""종목분석기 — 네이버 증권 데이터 기반 국내 주식 분석 Streamlit 앱.

실행: python -m streamlit run app.py --server.port 8503 --server.headless true
"""
from __future__ import annotations

import math
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import indicators as ind
import naver_data as nd

st.set_page_config(page_title="종목분석기", page_icon="📈", layout="wide")

KST = ZoneInfo("Asia/Seoul")   # 배포 서버(UTC)에서도 한국 날짜 기준으로 동작
DISCLAIMER = "본 자료는 투자 참고용이며 특정 종목의 매수·매도 권유가 아닙니다. 투자 판단과 책임은 투자자 본인에게 있습니다."
UP, DOWN = "#d32f2f", "#1565c0"          # 상승 빨강 / 하락 파랑 (국내 관행, 진한 색)
GREY = "#444444"                          # 보조 텍스트(연회색 금지)
PERIODS = {"3개월": 90, "6개월": 180, "1년": 365, "2년": 730}
MA_COLORS = {5: "#ef6c00", 20: "#2e7d32", 60: "#6a1b9a", 120: "#37474f"}
MA_DEFAULT = [20, 60]                     # 기본은 20일·60일선만(색 수를 줄여 단순하게)
CHART_CFG = {"displaylogo": False, "locale": "ko", "displayModeBar": False}   # 확대/저장 도구막대 숨김(단순하게)


# ---------- 데이터 로딩 (캐시) ----------
@st.cache_data(ttl=300, show_spinner=False)
def search(keyword: str) -> list[dict]:
    return nd.search_stock(keyword.strip()) if keyword.strip() else []


@st.cache_data(ttl=300, show_spinner=False)
def load_daily(code: str) -> pd.DataFrame:
    return nd.get_daily(code, days=800)


@st.cache_data(ttl=30, show_spinner=False)   # 현재가만 30초(자동 새로고침 60초용), 나머지는 300초
def load_basic(code: str) -> dict:
    return nd.get_basic(code)


@st.cache_data(ttl=300, show_spinner=False)
def load_infos(code: str) -> dict:
    return nd.get_total_infos(code)


@st.cache_data(ttl=300, show_spinner=False)
def load_trend(code: str) -> pd.DataFrame:
    return nd.get_investor_trend(code, pages=3)


@st.cache_data(ttl=300, show_spinner=False)
def load_news(code: str) -> list[dict]:
    return nd.get_news(code, page_size=50)   # 네이버 API 최대 50건


@st.cache_data(ttl=300, show_spinner=False)
def load_gnews(name: str) -> list[dict]:
    try:
        return nd.get_google_news(name, limit=30)
    except Exception:  # noqa: BLE001
        return []


@st.cache_data(ttl=300, show_spinner=False)
def load_day_news(name: str, day: str) -> list[str]:
    """특정 날짜(YYYY-MM-DD)의 뉴스 제목 (구글뉴스 날짜 범위 검색, KST 기준 필터)."""
    d = pd.Timestamp(day)
    q = f"{name} after:{(d - pd.Timedelta(days=1)).strftime('%Y-%m-%d')} before:{(d + pd.Timedelta(days=1)).strftime('%Y-%m-%d')}"
    try:
        items = nd.get_google_news(q, limit=15)
    except Exception:  # noqa: BLE001
        return []
    same, other = [], []
    for g in items:
        try:
            ts = parsedate_to_datetime(g["published"]).astimezone(KST).replace(tzinfo=None)
        except Exception:  # noqa: BLE001
            continue
        title = g["title"]
        if g["source"] and title.endswith(" - " + g["source"]):
            title = title[: -(len(g["source"]) + 3)]
        (same if ts.strftime("%Y-%m-%d") == day else other).append(title)
    return same or other


@st.cache_data(ttl=300, show_spinner=False)
def load_finance(code: str, period: str) -> pd.DataFrame:
    return nd.get_finance(code, period)


@st.cache_data(ttl=300, show_spinner=False)
def load_minute(code: str) -> pd.DataFrame:
    return nd.get_minute(code, range_days=1)


# ---------- 포맷 유틸 ----------
def won(v: float, digits: int = 0) -> str:
    return "-" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:,.{digits}f}"


def big_won(v: float) -> str:
    """원 단위 금액을 조/억 단위 문자열로."""
    if v is None or math.isnan(v):
        return "-"
    a = abs(v)
    sign = "-" if v < 0 else ""
    if a >= 1e12:
        return f"{sign}{a / 1e12:,.1f}조"
    if a >= 1e8:
        return f"{sign}{a / 1e8:,.0f}억"
    if a >= 1e4:
        return f"{sign}{a / 1e4:,.0f}만"
    return f"{sign}{a:,.0f}"


def shares(v: float) -> str:
    if v is None or math.isnan(v):
        return "-"
    return f"{v / 1e4:+,.1f}만주" if abs(v) >= 1e4 else f"{v:+,.0f}주"


def pct(v: float, digits: int = 2) -> str:
    return "-" if v is None or math.isnan(v) else f"{v:+.{digits}f}%"


def table(df: pd.DataFrame, core: list[str], height: int | None = None, key: str = ""):
    """핵심 컬럼만 기본 표시, 나머지 컬럼은 expander (모바일 대응)."""
    kw = {"height": height} if height else {}
    st.dataframe(df[core], hide_index=True, width="stretch", **kw)
    if [c for c in df.columns if c not in core]:
        with st.expander("표의 나머지 항목 보기"):
            st.dataframe(df, hide_index=True, width="stretch")


def xcat(idx: pd.DatetimeIndex) -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in idx]


def base_layout(fig: go.Figure, height: int, title: str | None = None):
    fig.update_layout(
        height=height, title=title, margin=dict(l=10, r=10, t=44 if title else 28, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, font=dict(size=14), itemwidth=40),
        hovermode="x unified", template="plotly_white",
        font=dict(family="Malgun Gothic, Noto Sans KR, sans-serif", size=15, color="#1a1a1a"),
        hoverlabel=dict(font_size=15),
    )
    fig.update_xaxes(showgrid=False, tickfont=dict(size=14))
    fig.update_yaxes(tickfont=dict(size=14))
    return fig


# ---------- 차트 ----------
def candle_chart(dfw: pd.DataFrame, levels: list[dict], sig: pd.DataFrame,
                 show_bb: bool, show_levels: bool, show_signals: bool, ma_windows: list[int],
                 max_signals: int | None = 12) -> go.Figure:
    """max_signals: 차트에 표시할 최근 시그널 개수(None이면 전체). 표에는 영향 없음."""
    x = xcat(dfw.index)
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.74, 0.26], vertical_spacing=0.02)
    fig.add_trace(go.Candlestick(
        x=x, open=dfw["open"], high=dfw["high"], low=dfw["low"], close=dfw["close"], name="일봉",
        increasing_line_color=UP, increasing_fillcolor=UP, decreasing_line_color=DOWN, decreasing_fillcolor=DOWN,
        whiskerwidth=0.4, line_width=1.5,
    ), row=1, col=1)
    for w in ma_windows:
        col, c = f"ma{w}", MA_COLORS[w]
        if col in dfw and dfw[col].notna().any():
            fig.add_trace(go.Scatter(x=x, y=dfw[col], name=f"{w}일선", line=dict(color=c, width=2.5),
                                     hovertemplate=f"{w}일 평균 %{{y:,.0f}}<extra></extra>"), row=1, col=1)
    if show_bb:
        bb = ind.bollinger(dfw)
        fig.add_trace(go.Scatter(x=x, y=bb["upper"], name="밴드 위", line=dict(color="#616161", width=2, dash="dot"),
                                 hovertemplate="밴드 위 %{y:,.0f}<extra></extra>"), row=1, col=1)
        fig.add_trace(go.Scatter(x=x, y=bb["lower"], name="밴드 아래", line=dict(color="#616161", width=2, dash="dot"),
                                 fill="tonexty", fillcolor="rgba(97,97,97,0.08)",
                                 hovertemplate="밴드 아래 %{y:,.0f}<extra></extra>"), row=1, col=1)
    if show_levels:
        lo, hi = float(dfw["low"].min()) * 0.97, float(dfw["high"].max()) * 1.03
        for lv in levels:
            if not (lo <= lv["price"] <= hi):
                continue
            if lv["source"] == "pivot":
                color = "#2e7d32" if lv["kind"] == "support" else "#c62828"
                dash, width = "solid", 2.5
            elif lv["source"].startswith("ma"):
                color, dash, width = MA_COLORS[int(lv["source"][2:])], "dash", 2
            else:
                color, dash, width = "#6a1b9a", "dot", 2
            pos = "top right" if lv["source"] == "pivot" else ("bottom left" if lv["source"].startswith("52w") else "top left")
            fig.add_hline(y=lv["price"], line=dict(color=color, dash=dash, width=width), row=1, col=1,
                          annotation_text=lv["label"], annotation_position=pos,
                          annotation_font=dict(size=14, color=color), annotation_bgcolor="rgba(255,255,255,0.85)")
    if show_signals and sig is not None and not sig.empty:
        s = sig[(sig.index >= dfw.index[0]) & (sig.index <= dfw.index[-1])]
        if max_signals:
            s = s.tail(max_signals)
        b, sl = s[s["type"] == "buy"], s[s["type"] == "sell"]
        if not b.empty:
            fig.add_trace(go.Scatter(
                x=xcat(b.index), y=b["price"] * 0.985, mode="markers", name="매수 포인트",
                marker=dict(symbol="triangle-up", size=20, color=UP, line=dict(color="#7f0000", width=1.5)),
                customdata=b["reason"], hovertemplate="<b>매수 포인트</b> %{x}<br>%{customdata}<extra></extra>",
            ), row=1, col=1)
        if not sl.empty:
            fig.add_trace(go.Scatter(
                x=xcat(sl.index), y=sl["price"] * 1.015, mode="markers", name="매도 포인트",
                marker=dict(symbol="triangle-down", size=20, color=DOWN, line=dict(color="#0d47a1", width=1.5)),
                customdata=sl["reason"], hovertemplate="<b>매도 포인트</b> %{x}<br>%{customdata}<extra></extra>",
            ), row=1, col=1)
    colors = [UP if c >= p else DOWN for c, p in zip(dfw["close"], dfw["close"].shift(1).fillna(dfw["close"]))]
    fig.add_trace(go.Bar(x=x, y=dfw["volume"], name="거래량", marker_color=colors, opacity=0.8, showlegend=False,
                         hovertemplate="거래량 %{y:,.0f}<extra></extra>"), row=2, col=1)
    if "ma20_vol" in dfw:
        fig.add_trace(go.Scatter(x=x, y=dfw["ma20_vol"], name="거래량 20일평균", line=dict(color="#212121", width=2.5),
                                 showlegend=False, hovertemplate="20일평균 %{y:,.0f}<extra></extra>"), row=2, col=1)
    base_layout(fig, 520)
    fig.update_layout(xaxis_rangeslider_visible=False, hovermode="x", showlegend=False)
    fig.update_xaxes(type="category", nticks=6, tickangle=-30, tickfont=dict(size=14))
    fig.update_yaxes(tickformat=",", row=1, col=1)
    fig.update_yaxes(tickformat=",", row=2, col=1)
    return fig


AVG_COLOR, REBOUND_COLOR, STOP_COLOR = "#ef6c00", "#c62828", "#212121"   # 내 평단 주황 / 반등 확인 빨강 / 손절 검토 검정


def mypos_chart(dfw: pd.DataFrame, avg: float, lines: list[tuple[float, str, str, str, str]]) -> go.Figure:
    """캔들 + 내 평단·반등 확인·손절 검토 가격선. lines: (가격, 라벨, 색, 선 모양, 라벨 위치)."""
    fig = candle_chart(dfw, [], None, False, False, False, [])
    prices = [avg] + [p for p, *_ in lines]
    lo = min(float(dfw["low"].min()), *prices) * 0.97
    hi = max(float(dfw["high"].max()), *prices) * 1.03
    for p, label, color, dash, pos in lines:
        fig.add_hline(y=p, line=dict(color=color, dash=dash, width=2.5), row=1, col=1,
                      annotation_text=label, annotation_position=pos,
                      annotation_font=dict(size=15, color=color), annotation_bgcolor="rgba(255,255,255,0.6)")
    fig.add_hline(y=avg, line=dict(color=AVG_COLOR, width=4), row=1, col=1,
                  annotation_text=f"<b>내 평단 {avg:,.0f}원</b>", annotation_position="top left",
                  annotation_font=dict(size=16, color=AVG_COLOR), annotation_bgcolor="rgba(255,255,255,0.9)")
    fig.update_yaxes(range=[lo, hi], row=1, col=1)
    return fig


def minute_chart(m: pd.DataFrame) -> go.Figure:
    x = [d.strftime("%H:%M") for d in m.index]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.75, 0.25], vertical_spacing=0.02)
    fig.add_trace(go.Candlestick(x=x, open=m["open"], high=m["high"], low=m["low"], close=m["close"], name="1분봉",
                                 increasing_line_color=UP, increasing_fillcolor=UP,
                                 decreasing_line_color=DOWN, decreasing_fillcolor=DOWN), row=1, col=1)
    fig.add_trace(go.Scatter(x=x, y=ind.vwap(m), name="평균 체결가(VWAP)", line=dict(color="#ef6c00", width=2.5),
                             hovertemplate="평균 체결가 %{y:,.0f}<extra></extra>"), row=1, col=1)
    colors = [UP if c >= p else DOWN for c, p in zip(m["close"], m["close"].shift(1).fillna(m["close"]))]
    fig.add_trace(go.Bar(x=x, y=m["volume"], name="거래량", marker_color=colors, showlegend=False), row=2, col=1)
    base_layout(fig, 450)
    fig.update_layout(xaxis_rangeslider_visible=False, hovermode="x")
    fig.update_xaxes(type="category", nticks=7, tickfont=dict(size=14))
    fig.update_yaxes(tickformat=",")
    return fig


def indicator_charts(dfw: pd.DataFrame) -> tuple[go.Figure, go.Figure]:
    """(RSI·MACD·스토캐스틱 500px, OBV·ATR 400px) 두 개의 차트."""
    x = xcat(dfw.index)
    f1 = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.07,
                       subplot_titles=("RSI — 과열(70 위)·침체(30 아래) 정도", "MACD — 추세의 힘과 방향", "스토캐스틱 — 최근 가격 위치(80 위 과열·20 아래 침체)"))
    r = ind.rsi(dfw["close"])
    f1.add_trace(go.Scatter(x=x, y=r, name="RSI", line=dict(color="#6a1b9a", width=2.5)), row=1, col=1)
    f1.add_hline(y=70, line=dict(color=UP, dash="dot", width=2), row=1, col=1)
    f1.add_hline(y=30, line=dict(color=DOWN, dash="dot", width=2), row=1, col=1)
    m = ind.macd(dfw["close"])
    f1.add_trace(go.Bar(x=x, y=m["hist"], name="히스토그램",
                        marker_color=[UP if v >= 0 else DOWN for v in m["hist"].fillna(0)]), row=2, col=1)
    f1.add_trace(go.Scatter(x=x, y=m["macd"], name="MACD", line=dict(color="#1565c0", width=2.5)), row=2, col=1)
    f1.add_trace(go.Scatter(x=x, y=m["signal"], name="시그널", line=dict(color="#ef6c00", width=2.5)), row=2, col=1)
    st_ = ind.stochastic(dfw)
    f1.add_trace(go.Scatter(x=x, y=st_["k"], name="%K", line=dict(color="#1565c0", width=2.5)), row=3, col=1)
    f1.add_trace(go.Scatter(x=x, y=st_["d"], name="%D", line=dict(color="#ef6c00", width=2.5)), row=3, col=1)
    f1.add_hline(y=80, line=dict(color=UP, dash="dot", width=2), row=3, col=1)
    f1.add_hline(y=20, line=dict(color=DOWN, dash="dot", width=2), row=3, col=1)
    base_layout(f1, 560)
    f2 = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.12,
                       subplot_titles=("OBV — 거래량으로 본 매집 흐름(올라가면 사는 힘)", "ATR — 하루 평균 변동 폭(원)"))
    o = ind.obv(dfw)
    f2.add_trace(go.Scatter(x=x, y=o, name="OBV", line=dict(color="#2e7d32", width=2.5)), row=1, col=1)
    f2.add_trace(go.Scatter(x=x, y=ind.sma(o, 20), name="OBV 20일평균", line=dict(color="#616161", width=2, dash="dash")), row=1, col=1)
    f2.add_trace(go.Scatter(x=x, y=ind.atr(dfw), name="ATR", line=dict(color="#5d4037", width=2.5)), row=2, col=1)
    base_layout(f2, 420)
    for f in (f1, f2):
        f.update_layout(showlegend=False, hovermode="x", margin=dict(l=10, r=10, t=36, b=10))
        f.update_annotations(font=dict(size=16, color="#1a1a1a"))
        f.update_xaxes(type="category", nticks=6, tickangle=-30, tickfont=dict(size=14))
        f.update_yaxes(tickformat=",")
    return f1, f2


def radar_chart(scores: dict) -> go.Figure:
    cats = list(scores.keys())
    vals = list(scores.values())
    fig = go.Figure(go.Scatterpolar(r=vals + vals[:1], theta=cats + cats[:1], fill="toself",
                                    line=dict(color="#1565c0", width=3), fillcolor="rgba(21,101,192,0.25)",
                                    hovertemplate="%{theta}: %{r}점<extra></extra>"))
    fig.update_layout(polar=dict(radialaxis=dict(range=[0, 100], tickvals=[25, 50, 75, 100], tickfont=dict(size=13)),
                                 angularaxis=dict(tickfont=dict(size=16))),
                      height=420, margin=dict(l=60, r=60, t=40, b=40), showlegend=False,
                      font=dict(family="Malgun Gothic, Noto Sans KR, sans-serif", size=15, color="#1a1a1a"))
    return fig


# ---------- 뉴스 병합 ----------
def merge_news(code: str, name: str) -> pd.DataFrame:
    rows = []
    for n in load_news(code):
        try:
            ts = pd.to_datetime(n["datetime"], format="%Y%m%d%H%M")
        except Exception:  # noqa: BLE001
            continue
        rows.append({"time": ts, "title": n["title"], "press": n["press"], "url": n["url"], "src": "네이버"})
    for g in load_gnews(name):
        try:
            ts = parsedate_to_datetime(g["published"]).astimezone(KST).replace(tzinfo=None)
        except Exception:  # noqa: BLE001
            continue
        title = g["title"]
        if g["source"] and title.endswith(" - " + g["source"]):
            title = title[: -(len(g["source"]) + 3)]
        rows.append({"time": ts, "title": title, "press": g["source"], "url": g["url"], "src": "구글"})
    if not rows:
        return pd.DataFrame(columns=["time", "title", "press", "url", "src"])
    df = pd.DataFrame(rows).sort_values("time", ascending=False)
    df["key"] = df["title"].str.replace(r"\s+", "", regex=True).str[:25]
    return df.drop_duplicates("key").drop(columns="key").reset_index(drop=True)


def tile(label: str, value: str, sub: str | None = None, sub_color: str = GREY, extra_html: str = "") -> str:
    """KPI 타일 HTML 한 칸. (st.metric은 좁은 칸에서 값을 '...'로 자르므로 직접 그린다)"""
    html = f"<div class='kpi-label'>{label}</div><div class='kpi-value'>{value}</div>"
    if sub:
        html += f"<div class='kpi-sub' style='color:{sub_color}'>{sub}</div>"
    return f"<div class='kpi'>{html}{extra_html}</div>"


def guide(text: str):
    """화면 설명 안내문(항상 보이게)."""
    st.markdown(f"<div class='guide'>{text}</div>", unsafe_allow_html=True)


def short_amount(s: str) -> tuple[str, str]:
    """'4조 6,855억'·'4,325,000억' 같은 금액 문자열을 (숫자, 단위)로 줄인다. 예: ('4.7', '조')."""
    try:
        t = s.replace(",", "").replace(" ", "")
        m = re.fullmatch(r"(?:(\d+)조)?(?:(\d+)억)?", t)
        if m and (m.group(1) or m.group(2)):
            v = int(m.group(1) or 0) * 10000 + int(m.group(2) or 0)   # 억 단위
            if v >= 10000:
                return f"{v / 10000:,.1f}", "조"
            return f"{v:,}", "억"
    except ValueError:
        pass
    return s, ""


def unit(v: str, u: str) -> str:
    """KPI 값 + 작은 단위 글자."""
    return f"{v}<span class='unit'>{u}</span>" if u else v


def legend_html(items: list[tuple[str, str, str]]):
    """차트 범례를 HTML로(모바일에서 자연스럽게 줄바꿈). items: (모양, 색, 이름)."""
    st.markdown("<div class='legend'>" + "".join(
        f"<span><span class='sw' style='color:{c}'>{shape}</span>{name}</span>" for shape, c, name in items) + "</div>",
        unsafe_allow_html=True)


st.markdown("""<style>
/* ---- 시니어 기준: 큰 글씨 · 높은 대비 · 큰 버튼 (기본 글자 18px는 테마 baseFontSize) ---- */
html, body, .stMarkdown, .stMarkdown p, .stMarkdown li, label, input, .stCaption {line-height:1.6}
.stTextInput input, .stNumberInput input {font-size:19px !important; min-height:50px; padding:10px 14px}
.stTextInput label p, .stSelectbox label p, .stRadio label p, .stCheckbox label p, .stToggle label p, .stMultiSelect label p {font-size:18px !important}
.stSelectbox div[data-baseweb="select"] > div, .stSelectbox input[role="combobox"], .stMultiSelect input {font-size:18px !important}
.stSelectbox div[role="group"], .stSelectbox div[data-baseweb="select"] > div {min-height:50px}
.stRadio div[role="radiogroup"] label {min-height:44px; padding:4px 8px}
.stRadio div[role="radiogroup"] label p, .stCheckbox label p, .stToggle label p, [data-testid="stCheckbox"] p, [data-testid="stToggle"] p {font-size:18px !important}
.stButton button, .stFormSubmitButton button {min-height:50px; font-size:19px !important; font-weight:700; padding:0 28px}
.stTabs [data-baseweb="tab-list"], .stTabs [role="tablist"] {gap:8px}
.stTabs [data-baseweb="tab"], .stTabs [data-testid="stTab"], .stTabs [role="tab"] {height:52px; min-height:52px; padding:0 22px; border-radius:8px 8px 0 0}
.stTabs [data-baseweb="tab"] p, .stTabs [data-testid="stTab"] p, .stTabs [role="tab"] p {font-size:19px !important; font-weight:600}
.stTabs [data-testid="stTab"][aria-selected="true"] {background:#eef4fb}
@media (max-width: 600px) {
  .stTabs [data-baseweb="tab-list"], .stTabs [role="tablist"] {gap:3px}
  .stTabs [data-baseweb="tab"], .stTabs [data-testid="stTab"], .stTabs [role="tab"] {padding:0 9px}
}
[data-testid="stCaptionContainer"] p, .stCaption p, .stCaption {font-size:16px !important; color:#444 !important}
[data-testid="stExpander"] summary p {font-size:18px !important}
[data-testid="stMetricLabel"] p {font-size:17px !important; color:#333}
[data-testid="stMetricDelta"] {font-size:16px !important}
[data-testid="stAlert"] p {font-size:18px}
h1 {font-size:2.2rem !important} h2 {font-size:1.7rem !important} h3 {font-size:1.4rem !important}
.guide {background:#eef4fb; border-left:6px solid #1565c0; color:#1a1a1a; font-size:18px; line-height:1.6;
        padding:12px 16px; border-radius:6px; margin:4px 0 14px 0}
.kpi-grid {display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:12px; margin:6px 0 10px 0}
@media (max-width: 900px) {.kpi-grid {grid-template-columns:repeat(2, minmax(0,1fr)); gap:8px} .kpi {padding:10px 10px}}
.kpi {background:#f3f5f8; border-radius:10px; padding:12px 14px 12px 14px; min-height:112px}
.kpi-label {font-size:16px; color:#444; margin-bottom:4px; font-weight:600}
.kpi-value {font-size:32px; font-weight:700; line-height:1.2; color:#1a1a1a; overflow-wrap:anywhere;
            font-variant-numeric:tabular-nums}
.kpi-sub {font-size:16px; margin-top:4px; font-weight:600}
.kpi-bar {height:14px; background:#d0d7e2; border-radius:7px; margin-top:12px; position:relative}
.kpi-bar > div {height:14px; background:#1565c0; border-radius:7px}
.badge {background:#ffebee; color:#b71c1c; border-radius:10px; padding:2px 9px; font-size:15px; font-weight:700; margin-left:6px}
.news-src {color:#444; font-size:15px}
.stAppDeployButton {display:none}   /* 고객 화면에서 Deploy 버튼 숨김 */
.unit {font-size:18px; font-weight:600; margin-left:2px}
.legend {display:flex; flex-wrap:wrap; gap:6px 18px; font-size:16px; color:#1a1a1a; margin:2px 0 4px 4px}
.legend .sw {font-size:18px; margin-right:5px; font-weight:700}
.small-note {color:#444; font-size:16px}
.kpi-bar .mark {position:absolute; top:-6px; width:6px; height:26px; background:#ef6c00; border-radius:3px; margin-left:-3px}
.mypos-now {background:#fff8e1; border-left:6px solid #ef6c00; color:#1a1a1a; font-size:18px; line-height:1.6;
            padding:12px 16px; border-radius:6px; margin:4px 0 14px 0}
.mypos-tbl {width:100%; border-collapse:collapse; font-size:17px; line-height:1.45; table-layout:fixed}
.mypos-tbl th {background:#f3f5f8; color:#333; font-weight:700; text-align:left; padding:10px 8px; border-bottom:2px solid #d0d7e2}
.mypos-tbl td {padding:10px 8px; border-bottom:1px solid #e3e7ee; vertical-align:top; overflow-wrap:anywhere}
.mypos-tbl td.num {font-variant-numeric:tabular-nums; font-weight:700; white-space:nowrap}
.mypos-tbl tr.avg td {background:#fff3e0} .mypos-tbl tr.now td {background:#eef4fb}
.mypos-tbl col.c1 {width:22%} .mypos-tbl col.c2 {width:17%} .mypos-tbl col.c3 {width:17%} .mypos-tbl col.c4 {width:44%}
@media (max-width: 600px) {
  .mypos-tbl {font-size:15px} .mypos-tbl th, .mypos-tbl td {padding:8px 4px}
  .mypos-tbl td.num {white-space:normal}
  .mypos-tbl col.c1 {width:24%} .mypos-tbl col.c2 {width:22%} .mypos-tbl col.c3 {width:18%} .mypos-tbl col.c4 {width:36%}
}
</style>""", unsafe_allow_html=True)

# ---------- 상단 컨트롤 ----------
st.title("📈 종목분석기")
guide("이 프로그램은 종목 하나를 골라 <b>차트·지표·수급·뉴스·재무·종합 판단</b>을 한 화면에서 보여줍니다. "
      "아래 칸에 <b>종목 이름이나 6자리 코드</b>를 넣고 <b>검색</b> 버튼을 누르세요.")

if "keyword" not in st.session_state:
    st.session_state["keyword"] = "삼성전자"
with st.form("search_form", border=False):
    f1_, f2_ = st.columns([4, 1])
    typed = f1_.text_input("종목 이름 또는 종목 코드", value=st.session_state["keyword"], placeholder="예: 삼성전자 또는 005930")
    f2_.markdown("<div style='height:30px'></div>", unsafe_allow_html=True)
    submitted = f2_.form_submit_button("🔍 검색", type="primary", width="stretch")
if submitted:
    st.session_state["keyword"] = typed
keyword = st.session_state["keyword"]
results = search(keyword)
if results:
    labels = [f"{r['name']} ({r['code']}) · {r['market']}" for r in results]
    pick = st.selectbox("검색된 종목 (여러 개면 여기서 고르세요)", labels, index=0)
    sel = results[labels.index(pick)]
else:
    sel = None
period = st.radio("차트 기간", list(PERIODS.keys()), index=2, horizontal=True)
with st.expander("자세한 설정"):
    auto = st.toggle("현재가 자동 새로고침 (60초마다)", value=False)
    st.markdown("<p class='small-note'>켜 두면 맨 위 현재가·거래량 숫자가 60초마다 저절로 바뀝니다.</p>", unsafe_allow_html=True)

if sel is None:
    st.warning(f"'{keyword}' 종목을 찾지 못했습니다. 종목 이름(예: 삼성전자) 또는 6자리 코드(예: 005930)를 다시 입력하고 검색을 누르세요.")
    st.stop()

code, name, market = sel["code"], sel["name"], sel["market"]

with st.spinner(f"{name} 데이터 불러오는 중..."):
    df_all = load_daily(code)
    infos = load_infos(code)

if df_all is None or df_all.empty:
    st.error(f"**{name}({code})** 의 일봉 데이터가 없습니다. 상장 직후이거나 거래정지 종목일 수 있습니다.")
    st.caption(DISCLAIMER)
    st.stop()

valid = ind.is_valid(df_all)
df_all = ind.add_ma(df_all)
df_all["ma20_vol"] = ind.sma(df_all["volume"], 20)
df_all["vol_ratio"] = ind.volume_ratio(df_all)
dfw = df_all[df_all.index >= df_all.index[-1] - pd.Timedelta(days=PERIODS[period])]
levels = ind.find_levels(df_all) if valid else []
sig = ind.signals(df_all, levels) if valid else pd.DataFrame(columns=["type", "price", "reason"])
last = df_all.iloc[-1]
today = pd.Timestamp.now(tz=KST).normalize().tz_localize(None)


# ---------- KPI 줄 ----------
def render_kpi():
    basic = load_basic(code)
    price = ind.num(basic.get("closePrice")) if basic else float(last["close"])
    if math.isnan(price):
        price = float(last["close"])
    chg_pct = ind.num(basic.get("fluctuationsRatio")) if basic else float("nan")
    chg = ind.num(basic.get("compareToPreviousClosePrice")) if basic else float("nan")
    status = {"OPEN": "장중", "CLOSE": "장마감", "PREOPEN": "장전"}.get(str(basic.get("marketStatus", "")), basic.get("marketStatus", ""))
    vol_today = ind.num(infos.get("거래량"))
    if math.isnan(vol_today):
        vol_today = float(last["volume"])
    hist = df_all[df_all.index < today] if df_all.index[-1] >= today else df_all
    prev_vol = float(hist["volume"].iloc[-1]) if len(hist) else float("nan")
    avg20 = float(hist["volume"].tail(20).mean()) if len(hist) else float("nan")
    vol_vs_prev = (vol_today / prev_vol - 1) * 100 if prev_vol else float("nan")
    vol_mult = vol_today / avg20 if avg20 else float("nan")
    hi52, lo52 = ind.num(infos.get("52주 최고")), ind.num(infos.get("52주 최저"))
    if math.isnan(hi52) or math.isnan(lo52):
        yr = df_all.tail(252)
        hi52, lo52 = float(yr["high"].max()), float(yr["low"].min())
    pos52 = (price - lo52) / (hi52 - lo52) * 100 if hi52 > lo52 else float("nan")

    up_dn = UP if (not math.isnan(chg) and chg > 0) else (DOWN if (not math.isnan(chg) and chg < 0) else GREY)
    spike = not math.isnan(vol_mult) and vol_mult >= 2
    vol_txt = unit(f"{vol_today / 1e4:,.0f}", "만주") if vol_today >= 1e5 else unit(f"{vol_today:,.0f}", "주")
    if not math.isnan(pos52):
        bar = (f"<div class='kpi-bar'><div style='width:{min(max(pos52, 0), 100):.0f}%'></div></div>"
               f"<div class='kpi-sub' style='color:{GREY}'>최저 {lo52:,.0f} ~ 최고 {hi52:,.0f}</div>")
        pos_txt = f"{pos52:.0f}%"
    else:
        bar, pos_txt = "", "-"
    html = "<div class='kpi-grid'>" + "".join([
        tile(f"{name} ({code}) · {status}", unit(f"{price:,.0f}", "원"),
             f"{'▲' if chg > 0 else ('▼' if chg < 0 else '')} {won(abs(chg)) if not math.isnan(chg) else '-'}원 ({pct(chg_pct)})", up_dn),
        tile("오늘 거래량" + (" <span class='badge'>🔥 급증</span>" if spike else ""), vol_txt,
             (f"어제보다 {pct(vol_vs_prev, 1)} · 평소(20일 평균)의 {vol_mult:.1f}배" if not math.isnan(vol_mult) else "-"),
             UP if spike else GREY),
        tile("오늘 거래대금", unit(*short_amount(infos.get("대금", "-")))),
        tile("시가총액", unit(*short_amount(infos.get("시총", "-")))),
        tile("PER / PBR (배)", f"{infos.get('PER', '-').replace('배', '')} / {infos.get('PBR', '-').replace('배', '')}",
             "주가 ÷ 이익 / 주가 ÷ 자산 (낮을수록 저평가)"),
        tile("외국인 보유비율", infos.get("외인소진율", "-")),
        tile("1년 최저~최고 사이 위치", pos_txt, extra_html=bar),
    ]) + "</div>"
    st.markdown(html, unsafe_allow_html=True)
    if auto:
        st.caption(f"마지막 갱신 {datetime.now(KST).strftime('%H:%M:%S')} · 60초마다 자동 갱신")


if auto:
    st.fragment(run_every=60)(render_kpi)()
else:
    render_kpi()

if not valid:
    st.warning(f"거래일 데이터가 {len(df_all)}일분뿐이라 지표·지지선·매수/매도 표시를 생략합니다(최소 30일 필요). 기본 차트만 보여드립니다.")

tabs = st.tabs(["차트", "지표", "수급", "뉴스", "재무", "종합", "💰 내 평단"])

# ---------- 1. 차트 ----------
with tabs[0]:
    guide("하루 단위 주가 차트입니다. 빨간 막대는 오른 날, 파란 막대는 내린 날입니다. "
          "<b>초록 가로선은 지지선</b>(주가가 내려오다 멈추는 자리), <b>빨간 가로선은 저항선</b>(올라가다 막히는 자리)입니다. "
          "<b>▲ 빨간 세모는 매수 참고 날</b>, <b>▼ 파란 세모는 매도 참고 날</b>이며 마우스를 올리면 이유가 나옵니다. "
          "아래쪽 작은 막대는 거래량입니다.")
    sub_day, sub_min = st.tabs(["일봉 (하루 단위)", "분봉 (오늘 1분 단위)"])
    with sub_day:
        with st.expander("자세한 설정 (차트에 표시할 항목 고르기)"):
            o1, o2 = st.columns(2)
            ma_sel = o1.multiselect("이동평균선 (최근 N일 평균 가격을 이은 선)", [5, 20, 60, 120], default=MA_DEFAULT,
                                    format_func=lambda w: f"{w}일선")
            show_bb = o2.checkbox("볼린저밴드 (가격이 보통 움직이는 범위 띠)", value=False)
            show_levels = o1.checkbox("지지선 / 저항선", value=True, disabled=not valid)
            show_signals = o2.checkbox("매수·매도 참고 표시 (▲▼)", value=True, disabled=not valid)
            all_sig = st.checkbox("매수·매도 표시 전부 보기 (끄면 최근 12개만)", value=False, disabled=not (valid and show_signals))
        lg = [("■", UP, "오른 날"), ("■", DOWN, "내린 날")] + [("━", MA_COLORS[w], f"{w}일선") for w in ma_sel]
        if show_bb:
            lg.append(("┅", "#616161", "볼린저밴드"))
        if show_levels and valid:
            lg += [("━", "#2e7d32", "지지선"), ("━", "#c62828", "저항선")]
        if show_signals and valid:
            lg += [("▲", UP, "매수 참고"), ("▼", DOWN, "매도 참고")]
        legend_html(lg)
        st.plotly_chart(candle_chart(dfw, levels, sig, show_bb, show_levels and valid, show_signals and valid, ma_sel,
                                     max_signals=None if all_sig else 12),
                        width="stretch", config=CHART_CFG)
        if valid:
            lc1, lc2 = st.columns(2)
            with lc1:
                st.markdown("### 지지선 / 저항선")
                st.markdown("<p class='small-note'>최근 120일 동안 주가가 여러 번 멈춘 가격대입니다. 많이 멈춘 순서로 골랐습니다.</p>", unsafe_allow_html=True)
                lv_df = pd.DataFrame([{
                    "구분": "지지" if lv["kind"] == "support" else "저항",
                    "가격": f"{lv['price']:,.0f}",
                    "현재가와 차이": pct((lv["price"] / float(last["close"]) - 1) * 100, 1),
                    "이유": lv["label"].split(" ", 1)[1] if lv["source"] == "pivot" else lv["label"].rsplit(" ", 1)[0],
                } for lv in sorted(levels, key=lambda v: -v["price"])])
                table(lv_df, ["구분", "가격", "현재가와 차이", "이유"])
            with lc2:
                sw = sig[(sig.index >= dfw.index[0])]
                st.markdown("### 매수·매도 참고 날짜")
                st.markdown(f"<p class='small-note'>선택한 기간에 {len(sw)}건, 최근 것이 위입니다. 차트에는 {'전부' if all_sig else '최근 12개만'} 표시됩니다.</p>",
                            unsafe_allow_html=True)
                if sw.empty:
                    st.info("선택한 기간에 해당하는 날이 없습니다.")
                else:
                    sw_df = pd.DataFrame({
                        "날짜": [d.strftime("%Y-%m-%d") for d in sw.index],
                        "매수/매도": ["▲ 매수" if t == "buy" else "▼ 매도" for t in sw["type"]],
                        "가격": [f"{p:,.0f}" for p in sw["price"]],
                        "이유": sw["reason"].values,
                    }).iloc[::-1]
                    table(sw_df, ["날짜", "매수/매도", "이유"], height=min(420, 45 + 42 * len(sw_df)))
        st.caption("매수 표시 규칙: 골든크로스(5일선이 20일선을 위로 뚫음) · RSI 30 아래서 반등하며 거래량 증가 · 지지선 가까이서 양봉 · 저항선 돌파하며 거래량 1.5배  |  "
                   "매도 표시 규칙: 데드크로스(5일선이 20일선 아래로) · RSI 70 위에서 꺾임 · 저항선 가까이서 음봉 · 20일선 아래로 이탈")
    with sub_min:
        mdf = load_minute(code)
        guide("오늘 하루의 1분 단위 움직임입니다. 주황 선은 <b>평균 체결가(VWAP)</b>로, 오늘 거래된 평균 가격입니다. "
              "현재가가 주황 선 위에 있으면 오늘 사는 힘이 더 센 편입니다.")
        if mdf is None or mdf.empty:
            st.info("오늘 분 단위 자료가 아직 없습니다 (장 시작 전이거나 거래가 없는 종목).")
        else:
            st.markdown(f"### {mdf.index[0].strftime('%Y-%m-%d')} 1분봉")
            st.plotly_chart(minute_chart(mdf), width="stretch", config=CHART_CFG)
            v = ind.vwap(mdf).iloc[-1]
            st.caption(f"오늘 평균 체결가 {v:,.0f}원 · 마지막 체결가 {mdf['close'].iloc[-1]:,.0f}원 "
                       f"({'평균보다 높음 → 장중 매수 우위' if mdf['close'].iloc[-1] >= v else '평균보다 낮음 → 장중 매도 우위'})")

# ---------- 2. 지표 ----------
with tabs[1]:
    guide("주가의 상태를 숫자로 보여주는 <b>기술적 지표</b> 화면입니다. 표의 <b>상태·해석</b> 칸만 읽어도 됩니다. "
          "RSI(과열·침체 정도) · MACD(추세의 힘) · 스토캐스틱(최근 가격 위치) · OBV(거래량으로 본 매집) · ATR(하루 변동 폭)을 차트로도 보여줍니다.")
    if not valid:
        st.info("자료가 부족해 지표를 계산할 수 없습니다.")
    else:
        st.markdown("### 지금 지표 상태 한눈에 보기")
        table(ind.interpret(df_all), ["지표", "현재값", "상태", "해석"])
        f1, f2 = indicator_charts(dfw)
        st.plotly_chart(f1, width="stretch", config=CHART_CFG)
        st.plotly_chart(f2, width="stretch", config=CHART_CFG)

# ---------- 3. 거래량·수급 ----------
with tabs[2]:
    guide("<b>거래량</b>(그날 사고판 주식 수)과 <b>수급</b>(외국인·기관·개인이 각각 얼마나 샀는지)을 보여줍니다. "
          "거래량이 평소보다 크게 늘어난 날에는 그날 뉴스도 함께 보여드립니다. 순매수란 산 수량에서 판 수량을 뺀 것입니다.")
    st.markdown("### 최근 60일 거래량")
    st.markdown("<p class='small-note'>빨간 막대는 오른 날, 파란 막대는 내린 날, 검은 선은 20일 평균 거래량입니다.</p>", unsafe_allow_html=True)
    v60 = df_all.tail(60)
    vx = xcat(v60.index)
    vfig = go.Figure()
    vfig.add_trace(go.Bar(x=vx, y=v60["volume"], name="거래량",
                          marker_color=[UP if c >= p else DOWN for c, p in zip(v60["close"], v60["close"].shift(1).fillna(v60["close"]))],
                          hovertemplate="%{y:,.0f}<extra>거래량</extra>"))
    vfig.add_trace(go.Scatter(x=vx, y=v60["ma20_vol"], name="20일 평균", line=dict(color="#212121", width=2.5),
                              hovertemplate="%{y:,.0f}<extra>20일 평균</extra>"))
    base_layout(vfig, 400)
    vfig.update_xaxes(type="category", nticks=6, tickangle=-30, tickfont=dict(size=14))
    vfig.update_yaxes(tickformat=",")
    st.plotly_chart(vfig, width="stretch", config=CHART_CFG)

    st.markdown("### 거래량이 크게 늘었던 날 TOP 5")
    st.markdown("<p class='small-note'>최근 60거래일 중 평소(직전 20일 평균)보다 거래가 많이 몰린 날과 그날의 뉴스입니다.</p>", unsafe_allow_html=True)
    spikes = ind.volume_spikes(df_all)
    if spikes.empty:
        st.info("거래량 자료가 부족합니다.")
    else:
        news_by_day: dict[str, list[str]] = {}
        for n in load_news(code):
            news_by_day.setdefault(n["datetime"][:8], []).append(n["title"])
        rows = []
        for d, r in spikes.iterrows():
            titles = news_by_day.get(d.strftime("%Y%m%d")) or load_day_news(name, d.strftime("%Y-%m-%d"))
            rows.append({"날짜": d.strftime("%Y-%m-%d"), "거래량(주)": f"{r['volume']:,.0f}", "평소 대비": f"{r['ratio']:.1f}배",
                         "그날 등락률": pct(r["change_pct"]), "그날의 뉴스": " | ".join(titles[:2]) if titles else "(수집된 뉴스 없음)"})
        table(pd.DataFrame(rows), ["날짜", "평소 대비", "그날 등락률", "그날의 뉴스"])

    st.markdown("### 외국인 · 기관 · 개인 순매수 (최근 60거래일)")
    trend = load_trend(code)
    if trend is None or trend.empty:
        st.info("투자자별 매매 자료가 없습니다.")
    else:
        tx = xcat(trend.index)
        st.markdown("<p class='small-note'>날마다 얼마나 샀는지(위 0보다 크면 산 것, 아래면 판 것). 단위는 주식 수입니다.</p>", unsafe_allow_html=True)
        tfig = go.Figure()
        for col, label, color in (("foreign", "외국인", "#1565c0"), ("inst", "기관", "#ef6c00"), ("indiv", "개인", "#546e7a")):
            tfig.add_trace(go.Bar(x=tx, y=trend[col], name=label, marker_color=color,
                                  hovertemplate="%{y:,.0f}주<extra>" + label + "</extra>"))
        base_layout(tfig, 400)
        tfig.update_layout(barmode="group", hovermode="x unified")
        tfig.update_xaxes(type="category", nticks=6, tickangle=-30, tickfont=dict(size=14))
        tfig.update_yaxes(tickformat=",")
        st.plotly_chart(tfig, width="stretch", config=CHART_CFG)

        st.markdown("<p class='small-note'>60일 동안 쌓아서 본 누적 순매수입니다. 선이 올라가면 계속 사 모으는 중입니다.</p>", unsafe_allow_html=True)
        cfig = go.Figure()
        for col, label, color in (("foreign", "외국인", "#1565c0"), ("inst", "기관", "#ef6c00"), ("indiv", "개인", "#546e7a")):
            cfig.add_trace(go.Scatter(x=tx, y=trend[col].cumsum(), name=label, line=dict(color=color, width=3),
                                      hovertemplate="%{y:,.0f}주<extra>" + label + " 누적</extra>"))
        base_layout(cfig, 400)
        cfig.update_xaxes(type="category", nticks=6, tickangle=-30, tickfont=dict(size=14))
        cfig.update_yaxes(tickformat=",")
        st.plotly_chart(cfig, width="stretch", config=CHART_CFG)

        m1, m2, m3, m4 = st.columns(2) + st.columns(2)
        for col_, (ccol, label) in zip((m1, m2, m3), (("foreign", "외국인"), ("inst", "기관"), ("indiv", "개인"))):
            s5, s20 = float(trend[ccol].tail(5).sum()), float(trend[ccol].tail(20).sum())
            col_.metric(f"{label} 최근 20일 순매수", shares(s20), f"최근 5일 {shares(s5)}", delta_color="normal")
        fr = trend["foreign_ratio"].dropna()
        if len(fr) >= 2:
            m4.metric("외국인 보유비율", f"{fr.iloc[-1]:.2f}%", f"{fr.iloc[-1] - fr.iloc[0]:+.2f}%p (60일 전보다)")
        st.caption(f"자료 기준일 {trend.index[-1].strftime('%Y-%m-%d')} · 순매수는 주식 수 기준 · 오늘 수치는 장 마감 후 저녁에 반영됩니다")

# ---------- 4. 뉴스 ----------
with tabs[3]:
    guide("이 종목의 <b>최신 뉴스</b>를 날짜별로 모아 보여줍니다(네이버 종목뉴스 + 구글뉴스). "
          "<b>제목을 누르면 기사 원문</b>이 새 창으로 열립니다.")
    news = merge_news(code, name)
    today_news = news[news["time"].dt.normalize() == today] if not news.empty else news
    with st.container(border=True):
        st.markdown(f"### 오늘 무슨 일? <span class='small-note'>({today.strftime('%Y-%m-%d')})</span>", unsafe_allow_html=True)
        if today_news.empty:
            st.write("오늘 나온 뉴스가 아직 없습니다.")
        else:
            st.write(f"오늘 뉴스 **{len(today_news)}건**")
            for _, r in today_news.head(5).iterrows():
                st.markdown(f"- {r['time'].strftime('%H:%M')} [{r['title']}]({r['url']}) · {r['press']}")
    st.markdown(f"### 최신 뉴스 ({len(news)}건)")
    if news.empty:
        st.info("수집된 뉴스가 없습니다.")
    else:
        cur_day = None
        for _, r in news.head(60).iterrows():
            d = r["time"].strftime("%Y-%m-%d") + " (" + "월화수목금토일"[r["time"].weekday()] + ")"
            if d != cur_day:
                cur_day = d
                st.markdown(f"**{d}**")
            st.markdown(f"- {r['time'].strftime('%H:%M')} [{r['title']}]({r['url']}) · {r['press']} <span class='news-src'>({r['src']})</span>",
                        unsafe_allow_html=True)

# ---------- 5. 재무 ----------
with tabs[4]:
    guide("회사가 <b>돈을 얼마나 벌고 있는지</b>(매출·이익)와 <b>주가가 비싼지 싼지</b>(PER·PBR)를 보여줍니다. "
          "PER은 주가를 1주당 이익으로 나눈 값, PBR은 주가를 1주당 자산으로 나눈 값으로, 둘 다 <b>낮을수록 저평가</b>로 봅니다.")
    v1, v2, v3, v4, v5, v6 = st.columns(2) + st.columns(2) + st.columns(2)
    v1.metric("PER (주가 ÷ 1주당 이익)", infos.get("PER", "-"), f"올해 예상 {infos.get('추정PER', '-')}", delta_color="off")
    v2.metric("PBR (주가 ÷ 1주당 자산)", infos.get("PBR", "-"))
    v3.metric("EPS (1주당 이익, 원)", infos.get("EPS", "-"), f"올해 예상 {infos.get('추정EPS', '-')}", delta_color="off")
    v4.metric("BPS (1주당 자산, 원)", infos.get("BPS", "-"))
    v5.metric("배당수익률", infos.get("배당수익률", "-"))
    v6.metric("1주당 배당금 (원)", infos.get("주당배당금", "-"))

    fa, fq = load_finance(code, "annual"), load_finance(code, "quarter")
    if (fa is None or fa.empty) and (fq is None or fq.empty):
        st.info("재무 자료가 없습니다 (새로 상장했거나 아직 집계되지 않은 종목).")
    else:
        for label, fdf in (("연간", fa), ("분기", fq)):
            if fdf is None or fdf.empty:
                continue
            st.markdown(f"### {label} 실적")
            st.markdown("<p class='small-note'>단위: 억원 · % · 원. (E)가 붙은 것은 증권사 예상치입니다.</p>", unsafe_allow_html=True)
            ffig = go.Figure()
            if "매출액" in fdf.index:
                ffig.add_trace(go.Bar(x=list(fdf.columns), y=fdf.loc["매출액"], name="매출액", marker_color="#78909c",
                                      hovertemplate="%{y:,.0f}억<extra>매출액</extra>"))
            if "영업이익" in fdf.index:
                ffig.add_trace(go.Bar(x=list(fdf.columns), y=fdf.loc["영업이익"], name="영업이익", marker_color="#1565c0",
                                      hovertemplate="%{y:,.0f}억<extra>영업이익</extra>"))
            if "영업이익률" in fdf.index:
                ffig.add_trace(go.Scatter(x=list(fdf.columns), y=fdf.loc["영업이익률"], name="영업이익률(%)", yaxis="y2",
                                          line=dict(color="#ef6c00", width=3), marker=dict(size=10), mode="lines+markers",
                                          hovertemplate="%{y:.1f}%<extra>영업이익률</extra>"))
            base_layout(ffig, 400)
            ffig.update_layout(barmode="group", yaxis=dict(tickformat=","), yaxis2=dict(overlaying="y", side="right", ticksuffix="%", showgrid=False))
            st.plotly_chart(ffig, width="stretch", config=CHART_CFG)
            fmt = lambda v: "-" if pd.isna(v) else (f"{v:,.2f}" if abs(v) < 1000 else f"{v:,.0f}")  # noqa: E731
            core_rows = [r_ for r_ in ("매출액", "영업이익", "당기순이익", "영업이익률", "EPS", "PER", "PBR") if r_ in fdf.index]
            st.dataframe(fdf.loc[core_rows].style.format(fmt), width="stretch", height=45 + 42 * len(core_rows))
            with st.expander(f"{label} 전체 항목 보기 ({len(fdf)}개)"):
                st.dataframe(fdf.style.format(fmt), width="stretch", height=45 + 42 * len(fdf))

# ---------- 6. 종합 판단 ----------
with tabs[5]:
    guide("앞의 모든 내용을 <b>0∼100점</b>으로 합친 종합 판단입니다. 추세·수급·모멘텀(상승 탄력)·밸류에이션(싼 정도)·거래량 다섯 가지를 각각 점수 매겨 평균했습니다. "
          "<b>65점 이상 매수 관심 · 45∼64점 관망 · 45점 미만 주의</b>입니다. 아래 <b>핵심 가격대</b>에서 지지·저항·손절·목표 가격을 확인하세요. 참고용이며 투자 권유가 아닙니다.")
    if not valid:
        st.info("자료가 부족해 종합 판단을 제공할 수 없습니다.")
    else:
        trend = load_trend(code)
        sc = ind.score(df_all, trend, infos)
        g1, g2 = st.columns([1, 1.4])
        with g1:
            st.plotly_chart(radar_chart(sc["scores"]), width="stretch", config=CHART_CFG)
        with g2:
            grade = sc["grade"]
            box = {"매수 관심": st.success, "관망": st.warning, "주의": st.error}.get(grade, st.info)
            box(f"## 종합 {sc['total']}점 · {grade}")
            cols = st.columns(2) + st.columns(2) + st.columns(2)
            for c_, (k_, v_) in zip(cols, sc["scores"].items()):
                c_.metric(k_, f"{v_}점")
            st.markdown("### 이렇게 판단한 이유")
            for r in sc["reasons"]:
                st.markdown(f"- {r}")
            st.caption("점수 기준: 65점 이상 매수 관심 · 45∼64점 관망 · 45점 미만 주의 (다섯 항목 각 0∼100점의 단순 평균)")

        st.markdown("### 핵심 가격대")
        st.markdown("<p class='small-note'>지금 가격을 가운데 두고 위로는 저항(목표), 아래로는 지지와 손절 기준 가격을 정리했습니다.</p>", unsafe_allow_html=True)
        kp = ind.key_prices(df_all, levels)
        close = kp["현재가"]

        def row(label, lv, extra=None):
            if lv is None:
                return {"구분": label, "가격": "-", "현재가와 차이": "-", "이유": "해당 없음"}
            if isinstance(lv, dict):
                return {"구분": label, "가격": f"{lv['price']:,.0f}", "현재가와 차이": pct((lv["price"] / close - 1) * 100, 1), "이유": lv["label"]}
            return {"구분": label, "가격": f"{lv:,.0f}", "현재가와 차이": pct((lv / close - 1) * 100, 1), "이유": extra or ""}

        kp_rows = [
            row("2차 저항", kp["2차 저항"]),
            row("1차 저항 (1차 목표가)", kp["1차 저항"]) if kp["1차 저항"] else row("1차 목표가", kp["1차 목표가"], "저항 없음 → 현재가 +10%"),
            {"구분": "현재가", "가격": f"{close:,.0f}", "현재가와 차이": "0.0%", "이유": f"{df_all.index[-1].strftime('%Y-%m-%d')} 종가/현재가"},
            row("1차 지지", kp["1차 지지"]),
            row("2차 지지", kp["2차 지지"]),
            row("손절 기준가", kp["손절 기준가"], kp["손절 근거"]),
        ]
        table(pd.DataFrame(kp_rows), ["구분", "가격", "현재가와 차이", "이유"])
        rr = kp["손익비"]
        if not math.isnan(rr):
            st.caption(f"1차 목표가까지 오르면 {pct((kp['1차 목표가'] / close - 1) * 100, 1)}, 손절 기준까지 내리면 {pct((kp['손절 기준가'] / close - 1) * 100, 1)} "
                       f"→ 기대 이익 대비 감수할 손실 비율(손익비) 약 {rr:.1f} : 1")

# ---------- 7. 내 평단 ----------
def money_unit(v: float) -> tuple[str, str]:
    """평가손익 금액을 (부호 있는 숫자, 단위)로. 예: (-312만 → ('-312', '만원'))."""
    a = abs(v)
    if a >= 1e8:
        return f"{v / 1e8:+,.2f}", "억원"
    if a >= 1e4:
        return f"{v / 1e4:+,.0f}", "만원"
    return f"{v:+,.0f}", "원"


with tabs[6]:
    guide("<b>내 평단</b>(평균 매입가)만 넣으면 <b>내 수익률</b>과 함께 <b>반등 때 확인할 가격</b>, <b>손절을 검토할 가격</b>을 한 화면에 정리해 드립니다. "
          "지금 내 자리와 가격대별 대응 기준(그 가격이 되면 내 수익률이 얼마인지)도 함께 보여주고, 그 가격들을 차트 위에 선으로 그립니다. "
          "<b>참고용이며 투자 권유가 아닙니다.</b>")
    p1, p2 = st.columns(2)
    avg = p1.number_input("내 평단 (평균 매입가, 원)", min_value=0, value=None, step=100, placeholder="예: 200000",
                          key=f"mypos_avg_{code}")
    qty = p2.number_input("보유 주식 수 (선택, 주)", min_value=0, value=None, step=1, placeholder="예: 100",
                          key=f"mypos_qty_{code}")
    if not avg:
        st.info("위 칸에 **내 평단(평균 매입가)** 을 숫자로 넣고 Enter를 누르세요. 예: 200000 (콤마 없이). "
                "보유 주식 수까지 넣으면 평가손익(지금 팔았다고 가정한 이익·손실 금액)도 계산됩니다.")
    else:
        avg = float(avg)
        qty = int(qty) if qty else 0
        kp = ind.key_prices(df_all, levels) if valid else {}
        price = kp["현재가"] if kp else float(last["close"])
        ret = (price / avg - 1) * 100
        ret_color = UP if ret > 0 else (DOWN if ret < 0 else GREY)

        # 1) KPI 타일
        if qty:
            pnl = (price - avg) * qty
            pnl_tile = tile(f"평가손익 ({qty:,}주)", unit(*money_unit(pnl)),
                            f"평가금액 {big_won(price * qty)}원 · 산 금액 {big_won(avg * qty)}원", ret_color)
        else:
            pnl_tile = tile("평가손익", "-", "보유 주식 수를 넣으면 계산됩니다")
        if price < avg:
            need = (avg / price - 1) * 100
            be_tile = tile("본전까지 필요한 상승률", unit(f"+{need:.1f}", "%"), f"지금보다 {avg - price:,.0f}원 올라야 본전", UP)
        else:
            be_tile = tile("본전까지 필요한 상승률", "본전 위", f"평단보다 {price - avg:,.0f}원 위에 있습니다", UP if price > avg else GREY)
        hi52, lo52 = ind.num(infos.get("52주 최고")), ind.num(infos.get("52주 최저"))
        if math.isnan(hi52) or math.isnan(lo52):
            yr = df_all.tail(252)
            hi52, lo52 = float(yr["high"].max()), float(yr["low"].min())
        if hi52 > lo52:
            pos_now = (price - lo52) / (hi52 - lo52) * 100
            pos_avg = (avg - lo52) / (hi52 - lo52) * 100
            clamp = lambda v: min(max(v, 0), 100)  # noqa: E731
            bar = (f"<div class='kpi-bar'><div style='width:{clamp(pos_now):.0f}%'></div>"
                   f"<span class='mark' style='left:{clamp(pos_avg):.0f}%'></span></div>"
                   f"<div class='kpi-sub' style='color:{GREY}'>파랑=지금 · <span style='color:{AVG_COLOR}'>주황=내 평단({pos_avg:.0f}% 자리)</span></div>")
            pos_tile = tile("지금 내 자리 (1년 최저~최고 사이)", unit(f"{pos_now:.0f}", "%"), None, extra_html=bar)
        else:
            pos_tile = tile("지금 내 자리", "-")
        st.markdown("<div class='kpi-grid'>" + "".join([
            tile("내 수익률 (현재가 기준)", unit(f"{ret:+.1f}", "%"), f"현재가 {price:,.0f}원 · 내 평단 {avg:,.0f}원", ret_color),
            pnl_tile, be_tile, pos_tile,
        ]) + "</div>", unsafe_allow_html=True)

        if not kp:
            st.info("거래일 자료가 부족해 반등·손절 가격대는 계산하지 못했습니다. 수익률만 참고하세요.")
        else:
            r1, r2, s1, s2 = kp["1차 저항"], kp["2차 저항"], kp["1차 지지"], kp["2차 지지"]
            stop = kp["손절 기준가"]
            r1p = r1["price"] if r1 else kp["1차 목표가"]
            r2p = r2["price"] if r2 else None

            # 2) 지금 내 자리 한 줄
            if price >= avg:
                where = f"지금 가격(<b>{price:,.0f}원</b>)은 내 평단보다 <b style='color:{UP}'>{ret:+.1f}%</b> 위, 수익 구간입니다."
            else:
                where = f"지금 가격(<b>{price:,.0f}원</b>)은 내 평단보다 <b style='color:{DOWN}'>{ret:.1f}%</b> 아래, 손실 구간입니다."
            if avg > price:
                if avg <= r1p:
                    where += f" 평단이 1차 반등 확인 가격({r1p:,.0f}원)보다 아래라, <b>첫 번째 반등 구간 안에서 본전 회복</b>이 가능한 자리입니다."
                elif r2p and avg <= r2p:
                    where += (f" 평단이 1차 반등 확인 가격({r1p:,.0f}원)보다 위에 있어, <b>1차 가격을 넘고 2차 가격({r2p:,.0f}원) 전에서 본전</b>이 됩니다.")
                else:
                    where += " 평단이 위쪽 저항 가격들보다도 높아, <b>본전까지는 저항을 여러 번 넘어야 하는 자리</b>입니다."
            where += f" 아래로는 <b>{stop:,.0f}원</b>(손절을 검토할 가격, 그때 내 수익률 {pct((stop / avg - 1) * 100, 1)})을 함께 보세요."
            st.markdown("### 지금 내 자리")
            st.markdown(f"<div class='mypos-now'>{where}</div>", unsafe_allow_html=True)

            # 3) 가격대별 대응 기준 표
            def mean_res(p: float, first: bool) -> str:
                base = "반등 때 먼저 확인할 가격 (위에서 막혔던 자리)" if first else "반등 때 두 번째로 확인할 가격"
                if p < avg:
                    return base + " · 여기까지 올라도 아직 본전 아래"
                return base + " · 여기서는 본전 위(수익 구간)"

            items = []
            if r2:
                items.append(("2차 저항", r2p, mean_res(r2p, False) + f" — {r2['label']}", ""))
            items.append(("1차 저항" if r1 else "1차 목표가", r1p,
                          mean_res(r1p, True) + (f" — {r1['label']}" if r1 else " — 위쪽 저항이 없어 현재가 +10%로 잡음"), ""))
            items.append(("현재가", price, "지금 가격", "now"))
            if avg > r1p and (r2p is None or avg <= r2p):
                avg_mean = "본전 가격 · 1차 저항보다 위라 1차 반등만으로는 본전 전 (본전 구간은 1차와 2차 저항 사이)"
            elif r2p and avg > r2p:
                avg_mean = "본전 가격 · 위쪽 저항들보다 높은 자리라 본전까지 시간이 걸릴 수 있는 구간"
            elif avg < price:
                avg_mean = "본전 가격 · 지금은 이 위에 있어 수익 구간"
            else:
                avg_mean = "본전 가격 · 이 가격 위로 올라오면 수익 구간"
            items.append(("내 평단", avg, avg_mean, "avg"))
            if s1:
                items.append(("1차 지지", s1["price"], f"내려올 때 먼저 버티는지 확인할 가격 — {s1['label']}", ""))
            if s2:
                items.append(("2차 지지", s2["price"], f"1차 지지가 깨지면 다음으로 볼 가격 — {s2['label']}", ""))
            items.append(("손절 검토 가격", stop, f"이 아래로 내려가면 손절을 검토할 가격 ({kp['손절 근거']})", ""))
            items.sort(key=lambda t: -t[1])
            body = ""
            for label, p, mean, cls in items:
                r = (p / avg - 1) * 100
                c = UP if r > 0.05 else (DOWN if r < -0.05 else GREY)
                body += (f"<tr class='{cls}'><td><b>{label}</b></td><td class='num'>{p:,.0f}</td>"
                         f"<td class='num' style='color:{c}'>{r:+.1f}%</td><td>{mean}</td></tr>")
            st.markdown("### 가격대별 대응 기준")
            st.markdown("<p class='small-note'>가격이 높은 순서입니다. 각 가격이 되었을 때 <b>내 수익률</b>이 얼마인지와 그 가격의 의미를 정리했습니다.</p>",
                        unsafe_allow_html=True)
            st.markdown("<table class='mypos-tbl'><colgroup><col class='c1'><col class='c2'><col class='c3'><col class='c4'></colgroup>"
                        "<tr><th>구분</th><th>가격(원)</th><th>그 가격일 때 내 수익률</th><th>의미</th></tr>"
                        + body + "</table>", unsafe_allow_html=True)

            # 4) 차트
            st.markdown("### 차트에서 보기")
            side = lambda p: "top right" if p >= avg else "bottom right"  # noqa: E731  평단 선과 라벨이 겹치지 않게
            lines = [(r1p, f"반등 때 확인할 가격 ① {r1p:,.0f}원", REBOUND_COLOR, "dash", side(r1p))]
            if r2p:
                lines.append((r2p, f"반등 때 확인할 가격 ② {r2p:,.0f}원", REBOUND_COLOR, "dot", side(r2p)))
            lines.append((stop, f"손절 검토 가격 {stop:,.0f}원", STOP_COLOR, "dash", "bottom right"))
            legend_html([("■", UP, "오른 날"), ("■", DOWN, "내린 날"), ("━", AVG_COLOR, "내 평단"),
                         ("┅", REBOUND_COLOR, "반등 때 확인할 가격"), ("┅", STOP_COLOR, "손절 검토 가격")])
            st.plotly_chart(mypos_chart(dfw, avg, lines), width="stretch", config=CHART_CFG)
            st.caption("반등 때 확인할 가격 = 위쪽 저항(주가가 올라가다 막혔던 자리), 손절 검토 가격 = 2차 지지 1% 아래 또는 현재가 -7% 중 가까운 값. "
                       "규칙으로 계산한 참고용 가격이며 투자 권유가 아닙니다.")

st.divider()
st.markdown(f"<p class='small-note'>자료 출처: 네이버 증권 (기준일 {df_all.index[-1].strftime('%Y-%m-%d')})<br><b>{DISCLAIMER}</b></p>", unsafe_allow_html=True)
