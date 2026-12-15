"""종목분석기 — 네이버 증권 데이터 기반 국내 주식 분석 Streamlit 앱.

실행: python -m streamlit run app.py --server.port 8503 --server.headless true
"""
from __future__ import annotations

import math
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
UP, DOWN = "#e53935", "#1e88e5"          # 상승 빨강 / 하락 파랑 (국내 관행)
PERIODS = {"3개월": 90, "6개월": 180, "1년": 365, "2년": 730}
MA_COLORS = {5: "#ff9800", 20: "#43a047", 60: "#8e24aa", 120: "#546e7a"}
CHART_CFG = {"displaylogo": False, "locale": "ko"}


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
        with st.expander("전체 컬럼 보기"):
            st.dataframe(df, hide_index=True, width="stretch")


def xcat(idx: pd.DatetimeIndex) -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in idx]


def base_layout(fig: go.Figure, height: int, title: str | None = None):
    fig.update_layout(
        height=height, title=title, margin=dict(l=10, r=10, t=40 if title else 20, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, font=dict(size=10), itemwidth=30),
        hovermode="x unified", template="plotly_white", font=dict(family="Malgun Gothic, Noto Sans KR, sans-serif"),
    )
    fig.update_xaxes(showgrid=False)
    return fig


# ---------- 차트 ----------
def candle_chart(dfw: pd.DataFrame, levels: list[dict], sig: pd.DataFrame,
                 show_bb: bool, show_levels: bool, show_signals: bool, show_ma: bool,
                 max_signals: int | None = 12) -> go.Figure:
    """max_signals: 차트에 표시할 최근 시그널 개수(None이면 전체). 표에는 영향 없음."""
    x = xcat(dfw.index)
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.74, 0.26], vertical_spacing=0.02)
    fig.add_trace(go.Candlestick(
        x=x, open=dfw["open"], high=dfw["high"], low=dfw["low"], close=dfw["close"], name="일봉",
        increasing_line_color=UP, increasing_fillcolor=UP, decreasing_line_color=DOWN, decreasing_fillcolor=DOWN,
        whiskerwidth=0.3, line_width=1,
    ), row=1, col=1)
    if show_ma:
        for w, c in MA_COLORS.items():
            col = f"ma{w}"
            if col in dfw and dfw[col].notna().any():
                fig.add_trace(go.Scatter(x=x, y=dfw[col], name=f"MA{w}", line=dict(color=c, width=1.2),
                                         hovertemplate=f"MA{w} %{{y:,.0f}}<extra></extra>"), row=1, col=1)
    if show_bb:
        bb = ind.bollinger(dfw)
        fig.add_trace(go.Scatter(x=x, y=bb["upper"], name="BB 상단", line=dict(color="#9e9e9e", width=1, dash="dot"),
                                 hovertemplate="BB상단 %{y:,.0f}<extra></extra>"), row=1, col=1)
        fig.add_trace(go.Scatter(x=x, y=bb["lower"], name="BB 하단", line=dict(color="#9e9e9e", width=1, dash="dot"),
                                 fill="tonexty", fillcolor="rgba(158,158,158,0.08)",
                                 hovertemplate="BB하단 %{y:,.0f}<extra></extra>"), row=1, col=1)
    if show_levels:
        lo, hi = float(dfw["low"].min()) * 0.97, float(dfw["high"].max()) * 1.03
        for lv in levels:
            if not (lo <= lv["price"] <= hi):
                continue
            if lv["source"] == "pivot":
                color = "#2e7d32" if lv["kind"] == "support" else "#c62828"
                dash, width = "solid", 1.6
            elif lv["source"].startswith("ma"):
                color, dash, width = MA_COLORS[int(lv["source"][2:])], "dash", 1
            else:
                color, dash, width = "#6a1b9a", "dot", 1
            pos = "top right" if lv["source"] == "pivot" else ("bottom left" if lv["source"].startswith("52w") else "top left")
            fig.add_hline(y=lv["price"], line=dict(color=color, dash=dash, width=width), row=1, col=1,
                          annotation_text=lv["label"], annotation_position=pos,
                          annotation_font=dict(size=11, color=color), annotation_bgcolor="rgba(255,255,255,0.75)")
    if show_signals and sig is not None and not sig.empty:
        s = sig[(sig.index >= dfw.index[0]) & (sig.index <= dfw.index[-1])]
        if max_signals:
            s = s.tail(max_signals)
        b, sl = s[s["type"] == "buy"], s[s["type"] == "sell"]
        if not b.empty:
            fig.add_trace(go.Scatter(
                x=xcat(b.index), y=b["price"] * 0.985, mode="markers", name="매수 포인트",
                marker=dict(symbol="triangle-up", size=14, color="#ff1744", line=dict(color="#7f0000", width=1)),
                customdata=b["reason"], hovertemplate="<b>매수 포인트</b> %{x}<br>%{customdata}<extra></extra>",
            ), row=1, col=1)
        if not sl.empty:
            fig.add_trace(go.Scatter(
                x=xcat(sl.index), y=sl["price"] * 1.015, mode="markers", name="매도 포인트",
                marker=dict(symbol="triangle-down", size=14, color="#2979ff", line=dict(color="#0d47a1", width=1)),
                customdata=sl["reason"], hovertemplate="<b>매도 포인트</b> %{x}<br>%{customdata}<extra></extra>",
            ), row=1, col=1)
    colors = [UP if c >= p else DOWN for c, p in zip(dfw["close"], dfw["close"].shift(1).fillna(dfw["close"]))]
    fig.add_trace(go.Bar(x=x, y=dfw["volume"], name="거래량", marker_color=colors, opacity=0.8, showlegend=False,
                         hovertemplate="거래량 %{y:,.0f}<extra></extra>"), row=2, col=1)
    if "ma20_vol" in dfw:
        fig.add_trace(go.Scatter(x=x, y=dfw["ma20_vol"], name="거래량 20일평균", line=dict(color="#424242", width=1),
                                 showlegend=False, hovertemplate="20일평균 %{y:,.0f}<extra></extra>"), row=2, col=1)
    base_layout(fig, 500)
    fig.update_layout(xaxis_rangeslider_visible=False, hovermode="x")
    fig.update_xaxes(type="category", nticks=8, tickangle=-30, tickfont=dict(size=10))
    fig.update_yaxes(tickformat=",", row=1, col=1)
    fig.update_yaxes(tickformat=",", row=2, col=1)
    return fig


def minute_chart(m: pd.DataFrame) -> go.Figure:
    x = [d.strftime("%H:%M") for d in m.index]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.75, 0.25], vertical_spacing=0.02)
    fig.add_trace(go.Candlestick(x=x, open=m["open"], high=m["high"], low=m["low"], close=m["close"], name="1분봉",
                                 increasing_line_color=UP, increasing_fillcolor=UP,
                                 decreasing_line_color=DOWN, decreasing_fillcolor=DOWN), row=1, col=1)
    fig.add_trace(go.Scatter(x=x, y=ind.vwap(m), name="VWAP", line=dict(color="#ff6f00", width=1.5),
                             hovertemplate="VWAP %{y:,.0f}<extra></extra>"), row=1, col=1)
    colors = [UP if c >= p else DOWN for c, p in zip(m["close"], m["close"].shift(1).fillna(m["close"]))]
    fig.add_trace(go.Bar(x=x, y=m["volume"], name="거래량", marker_color=colors, showlegend=False), row=2, col=1)
    base_layout(fig, 450)
    fig.update_layout(xaxis_rangeslider_visible=False, hovermode="x")
    fig.update_xaxes(type="category", nticks=10, tickfont=dict(size=10))
    fig.update_yaxes(tickformat=",")
    return fig


def indicator_charts(dfw: pd.DataFrame) -> tuple[go.Figure, go.Figure]:
    """(RSI·MACD·스토캐스틱 500px, OBV·ATR 400px) 두 개의 차트."""
    x = xcat(dfw.index)
    f1 = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.07,
                       subplot_titles=("RSI(14)", "MACD(12,26,9)", "스토캐스틱(14,3,3)"))
    r = ind.rsi(dfw["close"])
    f1.add_trace(go.Scatter(x=x, y=r, name="RSI", line=dict(color="#6a1b9a")), row=1, col=1)
    f1.add_hline(y=70, line=dict(color=UP, dash="dot", width=1), row=1, col=1)
    f1.add_hline(y=30, line=dict(color=DOWN, dash="dot", width=1), row=1, col=1)
    m = ind.macd(dfw["close"])
    f1.add_trace(go.Bar(x=x, y=m["hist"], name="히스토그램",
                        marker_color=[UP if v >= 0 else DOWN for v in m["hist"].fillna(0)]), row=2, col=1)
    f1.add_trace(go.Scatter(x=x, y=m["macd"], name="MACD", line=dict(color="#1565c0")), row=2, col=1)
    f1.add_trace(go.Scatter(x=x, y=m["signal"], name="시그널", line=dict(color="#ef6c00")), row=2, col=1)
    st_ = ind.stochastic(dfw)
    f1.add_trace(go.Scatter(x=x, y=st_["k"], name="%K", line=dict(color="#1565c0")), row=3, col=1)
    f1.add_trace(go.Scatter(x=x, y=st_["d"], name="%D", line=dict(color="#ef6c00")), row=3, col=1)
    f1.add_hline(y=80, line=dict(color=UP, dash="dot", width=1), row=3, col=1)
    f1.add_hline(y=20, line=dict(color=DOWN, dash="dot", width=1), row=3, col=1)
    base_layout(f1, 500)
    f2 = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.1, subplot_titles=("OBV", "ATR(14)"))
    o = ind.obv(dfw)
    f2.add_trace(go.Scatter(x=x, y=o, name="OBV", line=dict(color="#2e7d32")), row=1, col=1)
    f2.add_trace(go.Scatter(x=x, y=ind.sma(o, 20), name="OBV 20일평균", line=dict(color="#9e9e9e", dash="dash")), row=1, col=1)
    f2.add_trace(go.Scatter(x=x, y=ind.atr(dfw), name="ATR", line=dict(color="#5d4037")), row=2, col=1)
    base_layout(f2, 400)
    for f in (f1, f2):
        f.update_layout(showlegend=False, hovermode="x", margin=dict(l=10, r=10, t=30, b=10))
        f.update_xaxes(type="category", nticks=8, tickangle=-30, tickfont=dict(size=10))
        f.update_yaxes(tickformat=",")
    return f1, f2


def radar_chart(scores: dict) -> go.Figure:
    cats = list(scores.keys())
    vals = list(scores.values())
    fig = go.Figure(go.Scatterpolar(r=vals + vals[:1], theta=cats + cats[:1], fill="toself",
                                    line=dict(color="#1565c0"), fillcolor="rgba(21,101,192,0.25)",
                                    hovertemplate="%{theta}: %{r}점<extra></extra>"))
    fig.update_layout(polar=dict(radialaxis=dict(range=[0, 100], tickvals=[25, 50, 75, 100])),
                      height=400, margin=dict(l=40, r=40, t=30, b=30), showlegend=False,
                      font=dict(family="Malgun Gothic, Noto Sans KR, sans-serif"))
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


def tile(col, label: str, value: str, sub: str | None = None, sub_color: str = "#555"):
    """KPI 타일(HTML). st.metric은 좁은 칸에서 값을 '...'로 자르므로 직접 그린다."""
    html = f"<div class='kpi-label'>{label}</div><div class='kpi-value'>{value}</div>"
    if sub:
        html += f"<div class='kpi-sub' style='color:{sub_color}'>{sub}</div>"
    col.markdown(f"<div class='kpi'>{html}</div>", unsafe_allow_html=True)


st.markdown("""<style>
.kpi {padding:6px 4px 10px 4px}
.kpi-label {font-size:13px;color:#666;margin-bottom:2px;white-space:nowrap}
.kpi-value {font-size:26px;font-weight:600;line-height:1.25;word-break:keep-all}
.kpi-sub {font-size:13px;margin-top:2px}
.badge {background:#ffebee;color:#c62828;border-radius:10px;padding:1px 7px;font-size:12px;font-weight:600;margin-left:4px}
</style>""", unsafe_allow_html=True)

# ---------- 상단 컨트롤 ----------
st.title("📈 종목분석기")
st.caption("네이버 증권 데이터 기반 · 거래량 / 수급 / 뉴스 / 기술적 지표 / 지지·저항 / 매수·매도 포인트를 한 화면에")

keyword = st.text_input("종목명 또는 종목코드", value="삼성전자", placeholder="예: 삼성전자, 005930")
results = search(keyword)
if results:
    labels = [f"{r['name']} ({r['code']}) · {r['market']}" for r in results]
    pick = st.selectbox("검색 결과", labels, index=0)
    sel = results[labels.index(pick)]
else:
    st.selectbox("검색 결과", ["검색 결과 없음"], disabled=True)
    sel = None
c3, c4 = st.columns([3, 2])
with c3:
    period = st.radio("기간", list(PERIODS.keys()), index=2, horizontal=True)
with c4:
    auto = st.toggle("자동 새로고침(60초)", value=False, help="현재가·등락률 KPI를 60초마다 갱신합니다.")

if sel is None:
    st.warning("종목을 찾지 못했습니다. 종목명(예: 삼성전자) 또는 6자리 코드(예: 005930)를 입력하세요.")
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

    up_dn = UP if (not math.isnan(chg) and chg > 0) else (DOWN if (not math.isnan(chg) and chg < 0) else "#555")
    spike = not math.isnan(vol_mult) and vol_mult >= 2
    k = st.columns(4) + st.columns(3)   # 모바일 대응: 4개 + 3개 두 줄
    tile(k[0], f"{name} ({code}) · {status}", f"{price:,.0f}원",
         f"{'▲' if chg > 0 else ('▼' if chg < 0 else '')} {won(abs(chg)) if not math.isnan(chg) else '-'}원 ({pct(chg_pct)})", up_dn)
    tile(k[1], "거래량" + (" <span class='badge'>🔥 거래량 급증</span>" if spike else ""), f"{vol_today:,.0f}",
         (f"전일 대비 {pct(vol_vs_prev, 1)} · 20일 평균 {vol_mult:.1f}배" if not math.isnan(vol_mult) else "-"),
         UP if spike else "#555")
    tile(k[2], "거래대금", infos.get("대금", "-"))
    tile(k[3], "시가총액", infos.get("시총", "-"))
    tile(k[4], "PER / PBR", f"{infos.get('PER', '-')} / {infos.get('PBR', '-')}")
    tile(k[5], "외국인 보유비율", infos.get("외인소진율", "-"))
    with k[6]:
        st.markdown("<div class='kpi-label'>52주 고저 대비 위치</div>", unsafe_allow_html=True)
        if not math.isnan(pos52):
            st.progress(min(max(pos52 / 100, 0.0), 1.0), text=f"{pos52:.0f}%")
            st.caption(f"저 {lo52:,.0f} ~ 고 {hi52:,.0f}")
    if auto:
        st.caption(f"마지막 갱신 {datetime.now(KST).strftime('%H:%M:%S')} · 60초마다 자동 갱신")


if auto:
    st.fragment(run_every=60)(render_kpi)()
else:
    render_kpi()

if not valid:
    st.warning(f"일봉 데이터가 {len(df_all)}일분뿐이라 지표·지지저항·시그널 분석을 생략합니다(최소 30일 필요). 기본 차트만 표시합니다.")

tabs = st.tabs(["차트", "지표", "수급", "뉴스", "재무", "종합"])

# ---------- 1. 차트 ----------
with tabs[0]:
    sub_day, sub_min = st.tabs(["일봉", "분봉"])
    with sub_day:
        o1, o2, o3, o4 = st.columns(4)
        show_ma = o1.checkbox("이동평균", value=True, help="MA 5/20/60/120")
        show_bb = o2.checkbox("볼린저밴드", value=False, help="20일, 2σ")
        show_levels = o3.checkbox("지지선/저항선", value=True, disabled=not valid)
        show_signals = o4.checkbox("매수·매도 포인트", value=True, disabled=not valid)
        all_sig = st.checkbox("전체 시그널 표시", value=False, disabled=not (valid and show_signals),
                              help="끄면 차트에 최근 12개 시그널만 표시합니다(아래 표는 항상 전체).")
        st.plotly_chart(candle_chart(dfw, levels, sig, show_bb, show_levels and valid, show_signals and valid, show_ma,
                                     max_signals=None if all_sig else 12),
                        width="stretch", config=CHART_CFG)
        if valid:
            lc1, lc2 = st.columns(2)
            with lc1:
                st.markdown("**지지선 / 저항선** (최근 120일 스윙 고·저점을 1.5% 이내로 묶어 터치 횟수 순)")
                lv_df = pd.DataFrame([{
                    "구분": "지지" if lv["kind"] == "support" else "저항",
                    "가격": f"{lv['price']:,.0f}",
                    "현재가 대비": pct((lv["price"] / float(last["close"]) - 1) * 100, 1),
                    "근거": lv["label"].split(" ", 1)[1] if lv["source"] == "pivot" else lv["label"].rsplit(" ", 1)[0],
                } for lv in sorted(levels, key=lambda v: -v["price"])])
                table(lv_df, ["구분", "가격", "근거"])
            with lc2:
                sw = sig[(sig.index >= dfw.index[0])]
                st.markdown(f"**매수·매도 포인트** (표시 기간 내 {len(sw)}건, 최근순 · 차트에는 {'전체' if all_sig else '최근 12개'} 표시)")
                if sw.empty:
                    st.info("표시 기간에 발생한 시그널이 없습니다.")
                else:
                    sw_df = pd.DataFrame({
                        "날짜": [d.strftime("%Y-%m-%d") for d in sw.index],
                        "구분": ["🔺 매수" if t == "buy" else "🔻 매도" for t in sw["type"]],
                        "가격": [f"{p:,.0f}" for p in sw["price"]],
                        "사유": sw["reason"].values,
                    }).iloc[::-1]
                    table(sw_df, ["날짜", "구분", "사유"], height=min(400, 38 + 35 * len(sw_df)))
        st.caption("매수 규칙: 골든크로스(5/20) · RSI 30 이하 반등+거래량 증가 · 지지선 1% 근접 후 양봉 · 저항선 돌파+거래량 1.5배  |  "
                   "매도 규칙: 데드크로스 · RSI 70 이상에서 꺾임 · 저항선 근접 후 음봉 · 20일선 이탈")
    with sub_min:
        mdf = load_minute(code)
        if mdf is None or mdf.empty:
            st.info("분봉 데이터가 없습니다 (장 시작 전이거나 거래가 없는 종목).")
        else:
            st.markdown(f"**{mdf.index[0].strftime('%Y-%m-%d')} 1분봉 + VWAP**")
            st.plotly_chart(minute_chart(mdf), width="stretch", config=CHART_CFG)
            v = ind.vwap(mdf).iloc[-1]
            st.caption(f"현재 VWAP {v:,.0f}원 · 마지막 체결 {mdf['close'].iloc[-1]:,.0f}원 "
                       f"({'VWAP 위, 장중 매수 우위' if mdf['close'].iloc[-1] >= v else 'VWAP 아래, 장중 매도 우위'})")

# ---------- 2. 지표 ----------
with tabs[1]:
    if not valid:
        st.info("데이터가 부족해 지표를 계산할 수 없습니다.")
    else:
        st.markdown("**현재 지표 상태 해석**")
        table(ind.interpret(df_all), ["지표", "상태", "해석"])
        f1, f2 = indicator_charts(dfw)
        st.plotly_chart(f1, width="stretch", config=CHART_CFG)
        st.plotly_chart(f2, width="stretch", config=CHART_CFG)

# ---------- 3. 거래량·수급 ----------
with tabs[2]:
    st.markdown("**최근 60일 거래량** (빨강 상승일 / 파랑 하락일, 검정선 20일 평균)")
    v60 = df_all.tail(60)
    vx = xcat(v60.index)
    vfig = go.Figure()
    vfig.add_trace(go.Bar(x=vx, y=v60["volume"], name="거래량",
                          marker_color=[UP if c >= p else DOWN for c, p in zip(v60["close"], v60["close"].shift(1).fillna(v60["close"]))],
                          hovertemplate="%{y:,.0f}<extra>거래량</extra>"))
    vfig.add_trace(go.Scatter(x=vx, y=v60["ma20_vol"], name="20일 평균", line=dict(color="#424242", width=1.5),
                              hovertemplate="%{y:,.0f}<extra>20일 평균</extra>"))
    base_layout(vfig, 400)
    vfig.update_xaxes(type="category", nticks=8, tickangle=-30, tickfont=dict(size=10))
    vfig.update_yaxes(tickformat=",")
    st.plotly_chart(vfig, width="stretch", config=CHART_CFG)

    st.markdown("**거래량 급증일 TOP 5** (직전 20일 평균 대비 배수, 최근 60거래일)")
    spikes = ind.volume_spikes(df_all)
    if spikes.empty:
        st.info("거래량 데이터가 부족합니다.")
    else:
        news_by_day: dict[str, list[str]] = {}
        for n in load_news(code):
            news_by_day.setdefault(n["datetime"][:8], []).append(n["title"])
        rows = []
        for d, r in spikes.iterrows():
            titles = news_by_day.get(d.strftime("%Y%m%d")) or load_day_news(name, d.strftime("%Y-%m-%d"))
            rows.append({"날짜": d.strftime("%Y-%m-%d"), "거래량": f"{r['volume']:,.0f}", "20일 평균 대비": f"{r['ratio']:.1f}배",
                         "등락률": pct(r["change_pct"]), "그날의 뉴스": " | ".join(titles[:2]) if titles else "(수집된 뉴스 없음)"})
        table(pd.DataFrame(rows), ["날짜", "20일 평균 대비", "등락률", "그날의 뉴스"])

    st.markdown("**투자자별 순매수 (최근 60거래일, 주식 수)**")
    trend = load_trend(code)
    if trend is None or trend.empty:
        st.info("투자자별 매매 동향 데이터가 없습니다.")
    else:
        tx = xcat(trend.index)
        st.markdown("일별 순매수")
        tfig = go.Figure()
        for col, label, color in (("foreign", "외국인", "#1565c0"), ("inst", "기관", "#ef6c00"), ("indiv", "개인", "#757575")):
            tfig.add_trace(go.Bar(x=tx, y=trend[col], name=label, marker_color=color,
                                  hovertemplate="%{y:,.0f}주<extra>" + label + "</extra>"))
        base_layout(tfig, 400)
        tfig.update_layout(barmode="group", hovermode="x unified")
        tfig.update_xaxes(type="category", nticks=8, tickangle=-30, tickfont=dict(size=10))
        tfig.update_yaxes(tickformat=",")
        st.plotly_chart(tfig, width="stretch", config=CHART_CFG)

        st.markdown("누적 순매수 (기간 시작 = 0)")
        cfig = go.Figure()
        for col, label, color in (("foreign", "외국인", "#1565c0"), ("inst", "기관", "#ef6c00"), ("indiv", "개인", "#757575")):
            cfig.add_trace(go.Scatter(x=tx, y=trend[col].cumsum(), name=label, line=dict(color=color, width=2),
                                      hovertemplate="%{y:,.0f}주<extra>" + label + " 누적</extra>"))
        base_layout(cfig, 400)
        cfig.update_xaxes(type="category", nticks=8, tickangle=-30, tickfont=dict(size=10))
        cfig.update_yaxes(tickformat=",")
        st.plotly_chart(cfig, width="stretch", config=CHART_CFG)

        m1, m2, m3, m4 = st.columns(4)
        for col_, (ccol, label) in zip((m1, m2, m3), (("foreign", "외국인"), ("inst", "기관"), ("indiv", "개인"))):
            s5, s20 = float(trend[ccol].tail(5).sum()), float(trend[ccol].tail(20).sum())
            col_.metric(f"{label} 20일 누적", shares(s20), f"최근 5일 {shares(s5)}", delta_color="normal")
        fr = trend["foreign_ratio"].dropna()
        if len(fr) >= 2:
            m4.metric("외국인 보유비율", f"{fr.iloc[-1]:.2f}%", f"{fr.iloc[-1] - fr.iloc[0]:+.2f}%p (기간 내 변화)")
        st.caption(f"데이터 기준일 {trend.index[-1].strftime('%Y-%m-%d')} · 순매수 주식 수 기준 · 당일 수치는 장 마감 후 반영")

# ---------- 4. 뉴스 ----------
with tabs[3]:
    news = merge_news(code, name)
    today_news = news[news["time"].dt.normalize() == today] if not news.empty else news
    with st.container(border=True):
        st.markdown(f"### 오늘 무슨 일? <span style='font-size:15px;color:#666'>({today.strftime('%Y-%m-%d')})</span>", unsafe_allow_html=True)
        if today_news.empty:
            st.write("오늘 특이 뉴스 없음")
        else:
            st.write(f"오늘 뉴스 **{len(today_news)}건**")
            for _, r in today_news.head(5).iterrows():
                st.markdown(f"- {r['time'].strftime('%H:%M')} [{r['title']}]({r['url']}) · {r['press']}")
    st.markdown(f"**최신 뉴스** (네이버 종목뉴스 + 구글뉴스, {len(news)}건)")
    if news.empty:
        st.info("수집된 뉴스가 없습니다.")
    else:
        cur_day = None
        for _, r in news.head(60).iterrows():
            d = r["time"].strftime("%Y-%m-%d (%a)")
            if d != cur_day:
                cur_day = d
                st.markdown(f"**{d}**")
            st.markdown(f"- `{r['time'].strftime('%H:%M')}` [{r['title']}]({r['url']}) · {r['press']} <span style='color:#999;font-size:12px'>{r['src']}</span>",
                        unsafe_allow_html=True)

# ---------- 5. 재무 ----------
with tabs[4]:
    v1, v2, v3, v4, v5, v6 = st.columns(3) + st.columns(3)
    v1.metric("PER", infos.get("PER", "-"), f"추정 {infos.get('추정PER', '-')}", delta_color="off")
    v2.metric("PBR", infos.get("PBR", "-"))
    v3.metric("EPS", infos.get("EPS", "-"), f"추정 {infos.get('추정EPS', '-')}", delta_color="off")
    v4.metric("BPS", infos.get("BPS", "-"))
    v5.metric("배당수익률", infos.get("배당수익률", "-"))
    v6.metric("주당배당금", infos.get("주당배당금", "-"))

    fa, fq = load_finance(code, "annual"), load_finance(code, "quarter")
    if (fa is None or fa.empty) and (fq is None or fq.empty):
        st.info("재무 데이터가 없습니다 (신규 상장 또는 미집계 종목).")
    else:
        for label, fdf in (("연간", fa), ("분기", fq)):
            if fdf is None or fdf.empty:
                continue
            st.markdown(f"**{label} 실적** (단위: 억원, %, 원 · (E)는 컨센서스)")
            ffig = go.Figure()
            if "매출액" in fdf.index:
                ffig.add_trace(go.Bar(x=list(fdf.columns), y=fdf.loc["매출액"], name="매출액", marker_color="#90a4ae",
                                      hovertemplate="%{y:,.0f}억<extra>매출액</extra>"))
            if "영업이익" in fdf.index:
                ffig.add_trace(go.Bar(x=list(fdf.columns), y=fdf.loc["영업이익"], name="영업이익", marker_color="#1565c0",
                                      hovertemplate="%{y:,.0f}억<extra>영업이익</extra>"))
            if "영업이익률" in fdf.index:
                ffig.add_trace(go.Scatter(x=list(fdf.columns), y=fdf.loc["영업이익률"], name="영업이익률(%)", yaxis="y2",
                                          line=dict(color="#ef6c00", width=2), mode="lines+markers",
                                          hovertemplate="%{y:.1f}%<extra>영업이익률</extra>"))
            base_layout(ffig, 400)
            ffig.update_layout(barmode="group", yaxis=dict(tickformat=","), yaxis2=dict(overlaying="y", side="right", ticksuffix="%", showgrid=False))
            st.plotly_chart(ffig, width="stretch", config=CHART_CFG)
            fmt = lambda v: "-" if pd.isna(v) else (f"{v:,.2f}" if abs(v) < 1000 else f"{v:,.0f}")  # noqa: E731
            core_rows = [r_ for r_ in ("매출액", "영업이익", "당기순이익", "영업이익률", "EPS", "PER", "PBR") if r_ in fdf.index]
            st.dataframe(fdf.loc[core_rows].style.format(fmt), width="stretch", height=38 + 35 * len(core_rows))
            with st.expander(f"{label} 전체 항목 보기 ({len(fdf)}개)"):
                st.dataframe(fdf.style.format(fmt), width="stretch", height=38 + 35 * len(fdf))

# ---------- 6. 종합 판단 ----------
with tabs[5]:
    if not valid:
        st.info("데이터가 부족해 종합 판단을 제공할 수 없습니다.")
    else:
        trend = load_trend(code)
        sc = ind.score(df_all, trend, infos)
        g1, g2 = st.columns([1, 1.4])
        with g1:
            st.plotly_chart(radar_chart(sc["scores"]), width="stretch", config=CHART_CFG)
        with g2:
            grade = sc["grade"]
            box = {"매수 관심": st.success, "관망": st.warning, "주의": st.error}.get(grade, st.info)
            box(f"### 종합 {sc['total']}점 · **{grade}**")
            cols = st.columns(3) + st.columns(2)
            for c_, (k_, v_) in zip(cols, sc["scores"].items()):
                c_.metric(k_, f"{v_}점")
            st.markdown("**근거**")
            for r in sc["reasons"]:
                st.markdown(f"- {r}")
            st.caption("점수 기준: 65점 이상 매수 관심 · 45~64점 관망 · 45점 미만 주의 (각 축 0~100, 단순 평균)")

        st.markdown("**핵심 가격대**")
        kp = ind.key_prices(df_all, levels)
        close = kp["현재가"]

        def row(label, lv, extra=None):
            if lv is None:
                return {"구분": label, "가격": "-", "현재가 대비": "-", "근거": "해당 없음"}
            if isinstance(lv, dict):
                return {"구분": label, "가격": f"{lv['price']:,.0f}", "현재가 대비": pct((lv["price"] / close - 1) * 100, 1), "근거": lv["label"]}
            return {"구분": label, "가격": f"{lv:,.0f}", "현재가 대비": pct((lv / close - 1) * 100, 1), "근거": extra or ""}

        kp_rows = [
            row("2차 저항", kp["2차 저항"]),
            row("1차 저항 (1차 목표가)", kp["1차 저항"]) if kp["1차 저항"] else row("1차 목표가", kp["1차 목표가"], "저항 없음 → 현재가 +10%"),
            {"구분": "현재가", "가격": f"{close:,.0f}", "현재가 대비": "0.0%", "근거": f"{df_all.index[-1].strftime('%Y-%m-%d')} 종가/현재가"},
            row("1차 지지", kp["1차 지지"]),
            row("2차 지지", kp["2차 지지"]),
            row("손절 기준가", kp["손절 기준가"], kp["손절 근거"]),
        ]
        table(pd.DataFrame(kp_rows), ["구분", "가격", "근거"])
        rr = kp["손익비"]
        if not math.isnan(rr):
            st.caption(f"1차 목표가까지 기대수익 {pct((kp['1차 목표가'] / close - 1) * 100, 1)} vs 손절까지 {pct((kp['손절 기준가'] / close - 1) * 100, 1)} → 손익비 약 {rr:.1f} : 1")

st.divider()
st.caption(f"데이터: 네이버 증권 (일봉 기준일 {df_all.index[-1].strftime('%Y-%m-%d')}) · {DISCLAIMER}")
