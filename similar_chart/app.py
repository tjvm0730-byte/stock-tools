"""닮은꼴 차트 — 지금 차트와 닮은 과거 차트를 찾아 그 뒤 결과를 통계로 보여 주고,
추세선을 자동으로 그려 '추세 신호등'으로 지금 상태를 알려 준다.
(규칙 계산만 사용 · 매수/매도 지시 없음)"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import naver_data as nd
import pattern as P
import universe

st.set_page_config(page_title="닮은꼴 차트", page_icon="🔍", layout="wide")

DISCLAIMER = ("본 프로그램은 과거 차트 사례를 통계로 보여 주는 참고 자료이며, 앞으로의 주가를 예측하거나 "
              "특정 종목의 매수·매도를 권유하지 않습니다. 투자 판단과 책임은 투자자 본인에게 있습니다.")
UP, DOWN, GREY = "#d32f2f", "#1565c0", "#444444"
CHART_CFG = {"displaylogo": False, "locale": "ko", "displayModeBar": False}
LIGHTS = {"red": ("🔴", "#ffebee", "#c62828"), "yellow": ("🟡", "#fff8e1", "#b26a00"),
          "green": ("🟢", "#e8f5e9", "#1b5e20"), "blue": ("🔵", "#e3f2fd", "#0d47a1")}
WINDOWS = {"최근 3개월 모양": 60, "최근 6개월 모양": 120}
HORIZONS = {"1개월 뒤": 20, "3개월 뒤": 60}
# 물린 주식 계산기 프로그램 주소 (배포 후 실제 주소로 바꾸기)
CALC_URL = "https://loss-calc-kr.streamlit.app"


# ---------- 데이터 ----------
@st.cache_data(ttl=6 * 3600, show_spinner=False)
def load_universe() -> pd.DataFrame:
    return universe.load(max_age_hours=20)


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def load_base(h: int) -> dict:
    return P.base_rate(load_universe(), h)


@st.cache_data(ttl=300, show_spinner=False)
def search(keyword: str) -> list[dict]:
    kw = keyword.strip()
    return nd.search_stock(kw) if kw else []


@st.cache_data(ttl=300, show_spinner=False)
def load_daily(code: str) -> pd.DataFrame:
    d = nd.get_daily(code, days=1100)
    return P.clean_daily(d) if d is not None and not d.empty else d


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def theme_choices(code: str) -> list[str]:
    try:
        own = load_daily(code)["close"]
        return universe.themes_of(code, load_universe(), own)
    except Exception:
        return []


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def load_pool(code: str, theme: str | None) -> pd.DataFrame:
    """비교 대상 묶음. 테마가 있으면 그 테마 시총 상위 40종목, 없으면 전체 대형주."""
    uni = load_universe()
    if not theme:
        return uni
    try:
        pool = universe.theme_universe(code, theme, uni)
    except Exception:
        return uni
    return pool if pool["code"].nunique() >= 3 else uni


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def pool_base(code: str, theme: str | None, h: int) -> dict:
    return P.base_rate(load_pool(code, theme), h)


@st.cache_data(ttl=1800, show_spinner=False)
def analogs(code: str, theme: str | None, w: int, h: int, q: tuple) -> pd.DataFrame:
    return P.find_analogs(load_pool(code, theme), np.array(q), code, h, per_stock=3 if theme else 2)


# ---------- 화면 도우미 ----------
def guide(text: str):
    st.markdown(f"<div class='guide'>{text}</div>", unsafe_allow_html=True)


def tile(label: str, value: str, sub: str = "", color: str = "#1a1a1a") -> str:
    return (f"<div class='kpi'><div class='kpi-label'>{label}</div>"
            f"<div class='kpi-value' style='color:{color}'>{value}</div>"
            + (f"<div class='kpi-sub'>{sub}</div>" if sub else "") + "</div>")


def pct(v: float, d: int = 1) -> str:
    return f"{'+' if v > 0 else ''}{v * 100:.{d}f}%"


def layout(fig: go.Figure, height: int, show_y: bool = True):
    fig.update_layout(
        height=height, margin=dict(l=8, r=8, t=24, b=8), template="plotly_white", hovermode="x unified",
        font=dict(family="Malgun Gothic, Noto Sans KR, sans-serif", size=15, color="#1a1a1a"),
        hoverlabel=dict(font_size=15), showlegend=False, dragmode=False)
    fig.update_xaxes(showgrid=False, tickfont=dict(size=14), fixedrange=True)
    fig.update_yaxes(tickfont=dict(size=14), showticklabels=show_y, gridcolor="#eceff3", fixedrange=True)
    return fig


def verdict(s: dict) -> str:
    r = s["up"] / s["n"]
    if r >= 0.6:
        return "오른 경우가 더 많았습니다."
    if r <= 0.4:
        return "내린 경우가 더 많았습니다."
    return "오른 경우와 내린 경우가 비슷해 방향이 뚜렷하지 않았습니다."


def when(days: float) -> str:
    """거래일 수를 쉬운 말로."""
    if days <= 7:
        return "약 1주 뒤"
    if days <= 15:
        return "약 2~3주 뒤"
    m = round(days / 21 * 2) / 2
    return f"약 {m:g}개월 뒤"


st.markdown("""<style>
html, body, .stMarkdown p, .stMarkdown li, label {line-height:1.6}
h1, h2, h3, .big, .tile, .guide, .warnbox, .legend4 div, .say {word-break:keep-all; overflow-wrap:anywhere}
.stTextInput input {font-size:19px !important; min-height:50px; padding:10px 14px}
.stTextInput label p, .stSelectbox label p, .stRadio label p, .stCheckbox label p {font-size:17px !important; font-weight:700}
.stSelectbox div[data-baseweb="select"] > div {font-size:18px !important; min-height:50px}
.stRadio div[role="radiogroup"] {gap:8px}
.stRadio div[role="radiogroup"] label {min-height:44px; padding:4px 12px; border:2px solid #d0d7e2; border-radius:12px; background:#fff}
.stRadio div[role="radiogroup"] label:has(input:checked) {border-color:#1565c0; background:#eef4fb}
.stRadio div[role="radiogroup"] label p {font-size:17px !important; font-weight:700}
.stButton button, .stFormSubmitButton button {min-height:50px; font-size:19px !important; font-weight:800; padding:0 28px}
[data-testid="stCaptionContainer"] p {font-size:15px !important; color:#444 !important}
[data-testid="stExpander"] summary p {font-size:17px !important; font-weight:700}
h1 {font-size:2rem !important} h2 {font-size:1.45rem !important; margin-top:14px !important}
.stAppDeployButton {display:none}
.guide {background:#eef4fb; border-left:6px solid #1565c0; color:#1a1a1a; font-size:17px; line-height:1.6; padding:12px 16px; border-radius:8px; margin:4px 0 12px 0}
.big {border-radius:14px; padding:10px 18px; margin:6px 0 12px 0; border:2px solid}
.big .row {display:flex; gap:12px; align-items:flex-start; padding:10px 0}
.big .row + .row {border-top:2px dashed rgba(0,0,0,.12)}
.big .ic {font-size:26px; line-height:1.2; flex-shrink:0; width:32px; text-align:center}
.big .h {font-size:20px; font-weight:800; line-height:1.4}
.big .s {font-size:16px; line-height:1.55; margin-top:2px; color:#333}
.legend4 {display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:8px; margin:0 0 8px 0}
.legend4 div {border:2px solid #e0e4ea; border-radius:12px; padding:8px 6px; font-size:15px; font-weight:700; color:#666; text-align:center; line-height:1.4; background:#fff}
.legend4 div.on {border-width:2px; color:#1a1a1a; box-shadow:0 3px 10px rgba(0,0,0,.1)}
.dots {display:grid; grid-template-columns:repeat(10, minmax(0,1fr)); gap:5px; margin:10px 0 6px 0; max-width:560px}
.dots div {aspect-ratio:1; border-radius:6px; color:#fff; font-size:15px; font-weight:800; display:flex; align-items:center; justify-content:center}
.dotleg {font-size:16px; font-weight:700; margin:4px 0 14px 0} .dotleg span {margin-right:18px}
.tiles {display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:12px; margin:8px 0 12px 0}
.tile {background:#f3f5f8; border-radius:12px; padding:12px 14px}
.tile .k {font-size:16px; font-weight:700; color:#333}
.tile .v {font-size:28px; font-weight:800; line-height:1.25; font-variant-numeric:tabular-nums}
.tile .c {font-size:15px; color:#444; margin-top:4px; font-weight:600}
.say {font-size:17px; line-height:1.6; background:#fafafa; border:2px solid #e3e7ee; border-radius:14px; padding:12px 16px; margin:6px 0 10px 0}
.warnbox {background:#fff8e1; border-left:6px solid #ef6c00; font-size:16px; line-height:1.6; padding:14px 18px; border-radius:8px; margin:10px 0 14px 0}
.split {display:flex; height:52px; border-radius:12px; overflow:hidden; margin:8px 0 10px 0; max-width:760px}
.split div {color:#fff; font-size:18px; font-weight:800; display:flex; align-items:center; justify-content:center; white-space:nowrap; overflow:hidden}
.verdict {font-size:19px; font-weight:800; line-height:1.5; margin:4px 0 12px 0; word-break:keep-all}
.facts {max-width:760px; border:2px solid #e3e7ee; border-radius:12px; overflow:hidden; margin-bottom:8px}
.facts div {display:flex; justify-content:space-between; align-items:center; gap:10px; padding:12px 16px; font-size:17px; font-weight:600; word-break:keep-all}
.facts div + div {border-top:1px solid #e3e7ee}
.facts b {font-size:22px; white-space:nowrap; font-variant-numeric:tabular-nums}
.wc {padding:2px 0 4px 12px}
.wc-h {font-size:19px; line-height:1.5} .wc-p {font-size:16px; color:#333; white-space:nowrap}
.wc-t {font-size:18px; font-weight:800; margin:2px 0}
.wc-l {font-size:16px; line-height:1.6; color:#222}
.wgrid {display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:10px; margin:6px 0 8px 0}
.wt {border-radius:14px; padding:12px 12px; border:1px solid #e3e7ee}
.wt-e {font-size:30px; line-height:1.1} .wt-n {font-size:17px; font-weight:800; margin-top:4px; word-break:keep-all; overflow-wrap:anywhere}
.wt-w {font-size:15px; font-weight:700; color:#444} .wt-c {font-size:14px; margin-top:4px; color:#333} .wt-c span {color:#777; white-space:nowrap}
.ctable {width:100%; border-collapse:collapse; font-size:16px}
.ctable th {background:#f3f5f8; text-align:left; padding:10px 8px; border-bottom:2px solid #d0d7e2; font-size:17px}
.ctable td {padding:10px 8px; border-bottom:1px solid #e3e7ee}
.ctable td.n {text-align:right; font-weight:800; font-variant-numeric:tabular-nums; white-space:nowrap}
@media (max-width: 700px) {
  h1 {font-size:1.7rem !important} h2 {font-size:1.3rem !important}
  .big {padding:6px 12px} .big .h {font-size:18px} .big .s {font-size:15px} .big .ic {font-size:22px; width:26px}
  .legend4 {grid-template-columns:repeat(2, minmax(0,1fr))}
  .dots {gap:4px} .dots div {font-size:11px; border-radius:5px}
  .tiles {grid-template-columns:1fr} .tile .v {font-size:26px}
  .wgrid {grid-template-columns:repeat(2, minmax(0,1fr))}
  .st-key-thchips [data-testid="stHorizontalBlock"] {flex-wrap:wrap !important; flex-direction:row !important; gap:6px !important}
  .st-key-thchips [data-testid="stColumn"] {min-width:calc(33% - 6px) !important; width:calc(33% - 6px) !important; flex:0 0 calc(33% - 6px) !important}
  .st-key-pop [data-testid="stHorizontalBlock"] {flex-wrap:wrap !important; flex-direction:row !important; gap:6px !important}
  .st-key-pop [data-testid="stColumn"] {min-width:calc(50% - 6px) !important; width:calc(50% - 6px) !important; flex:0 0 calc(50% - 6px) !important}
  .ctable {font-size:15px} .ctable th, .ctable td {padding:8px 4px} .ctable .hide-m {display:none}
}
</style>""", unsafe_allow_html=True)

# ---------- 탭(화면 고르기) ----------
PAGES = ["🔍 닮은꼴 차트", "🚦 내 관심종목", "🌦️ 테마 날씨"]


def goto(code: str):
    """관심종목·테마 화면에서 종목을 누르면 닮은꼴 차트로 이동."""
    st.session_state["kw"] = code
    st.session_state["page"] = PAGES[0]


def light_of(df: pd.DataFrame) -> dict:
    """종목 하나의 신호등·지지선·추세선 요약."""
    view = df.iloc[-180:]
    down, sup = P.trend_lines(view)
    stt_ = P.trend_state(view, down, sup)
    if P.halted_days(view) >= 3:
        stt_ = dict(light="yellow", title="거래가 멈춘 상태", text="", gap=None, line_now=None, bk=None)
    c = view["close"].to_numpy(float)
    return dict(state=stt_, keys=P.key_supports(view), last=float(c[-1]),
                chg=float(c[-1] / c[-2] - 1) if len(c) > 1 else 0.0,
                down_now=float(down.at(len(view) - 1)) if down is not None else None,
                sup_now=float(sup.at(len(view) - 1)) if sup is not None else None)


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def theme_weather() -> tuple[pd.DataFrame, pd.DataFrame]:
    """테마별 날씨. (테마 표, 종목별 신호등 표). 대형주 + 이미 받아 둔 테마 종목의 종가로 계산."""
    uni = load_universe()
    allp = uni
    if universe.EXTRA.exists():
        allp = pd.concat([uni, pd.read_parquet(universe.EXTRA)], ignore_index=True).drop_duplicates(["code", "date"])
    rows = []
    for (c, n), g in allp.groupby(["code", "name"], sort=False):
        g = g.sort_values("date").tail(200)
        if len(g) < 120 or g["date"].iloc[-1] < allp["date"].max() - pd.Timedelta(days=10):
            continue
        d = pd.DataFrame({"open": g["close"].values, "high": g["close"].values, "low": g["close"].values,
                          "close": g["close"].values, "volume": g["volume"].values}, index=g["date"].values)
        dn, sp = P.trend_lines(d.iloc[-180:])
        rows.append((c, n, P.trend_state(d.iloc[-180:], dn, sp)["light"]))
    lt = pd.DataFrame(rows, columns=["code", "name", "light"])
    tm = universe.theme_map()
    tm = tm[~tm["theme"].str.contains("밸류업|지수", regex=True)]
    j = tm.merge(lt[["code", "light"]], on="code")
    g = j.groupby("theme")["light"].agg(
        n="size", up=lambda s: int(s.isin(["blue", "green"]).sum()), mid=lambda s: int((s == "yellow").sum()),
        dn=lambda s: int((s == "red").sum())).reset_index()
    g = g[g["n"] >= 4].copy()
    g["score"] = (g["up"] + 0.3 * g["mid"]) / g["n"]
    return g.sort_values("score", ascending=False).reset_index(drop=True), j


def weather(s: float) -> tuple[str, str, str]:
    if s >= 0.45:
        return "☀️", "맑음", "#fff6d6"
    if s >= 0.3:
        return "⛅", "구름 조금", "#f3f6ea"
    if s >= 0.15:
        return "☁️", "흐림", "#eef1f5"
    return "🌧️", "비", "#e8eef8"


POPULAR = ["삼성전자", "SK하이닉스", "현대차", "LG전자", "카카오", "NAVER", "기아", "셀트리온"]


def _wl_sync():
    """관심종목을 주소창에 적어 둔다 → 새로고침·즐겨찾기 해도 남는다."""
    st.query_params["w"] = ",".join(f"{x['code']}:{int(x['avg'])}" if x["avg"] else x["code"] for x in st.session_state["wl"])


def _wl_init():
    if "wl" in st.session_state:
        return
    wl = []
    for tok in st.query_params.get("w", "005930,000660").split(","):
        c, _, a = tok.partition(":")
        r = search(c) if c else []
        if r:
            wl.append(dict(code=r[0]["code"], name=r[0]["name"], avg=float(a) if a.isdigit() else 0))
    st.session_state["wl"] = wl[:10]


def wl_add(kw: str, avg: float = 0):
    kw = (kw or "").strip()
    if not kw:
        return
    res = search(kw)
    if not res:
        st.session_state["wl_msg"] = f"'{kw}' 종목을 찾지 못했습니다. 이름을 다시 확인해 주세요."
        return
    r = next((x for x in res if x["name"] == kw), res[0])
    wl = st.session_state["wl"]
    if any(x["code"] == r["code"] for x in wl):
        st.session_state["wl_msg"] = f"{r['name']}은(는) 이미 들어 있습니다."
        return
    if len(wl) >= 10:
        st.session_state["wl_msg"] = "관심종목은 10개까지 넣을 수 있습니다. 하나를 빼고 넣어 주세요."
        return
    wl.append(dict(code=r["code"], name=r["name"], avg=float(avg or 0)))
    st.session_state["wl_msg"] = f"✅ {r['name']}을(를) 넣었습니다."
    _wl_sync()


def wl_del(code: str):
    st.session_state["wl"] = [x for x in st.session_state["wl"] if x["code"] != code]
    _wl_sync()


def wl_set_avg(code: str):
    v = st.session_state.get(f"wa_{code}", 0) or 0
    for x in st.session_state["wl"]:
        if x["code"] == code:
            x["avg"] = float(v)
    _wl_sync()


def page_watch():
    _wl_init()
    st.title("🚦 내 관심종목")
    guide("종목 이름을 넣고 <b>➕ 넣기</b>를 누르세요. 최대 10개까지 넣을 수 있습니다.<br>⭐ 종목을 다 넣은 뒤 이 화면을 <b>즐겨찾기(북마크)</b> 해 두시면 다음에도 그대로 나옵니다.")
    with st.form("wf", clear_on_submit=True, border=False):
        a, b = st.columns([4, 1])
        kw = a.text_input("종목 이름", placeholder="예: 삼성전자")
        b.markdown("<div style='height:32px'></div>", unsafe_allow_html=True)
        if b.form_submit_button("➕ 넣기", type="primary", width="stretch"):
            wl_add(kw)
    st.markdown("<div style='font-size:16px;font-weight:700;margin:2px 0 4px 0'>자주 찾는 종목 (누르면 바로 들어갑니다)</div>", unsafe_allow_html=True)
    have = {x["name"] for x in st.session_state["wl"]}
    pc = st.container(key="pop").columns(4)
    for i, nm in enumerate(POPULAR):
        pc[i % 4].button(("✔ " if nm in have else "＋ ") + nm, key=f"pop_{nm}", on_click=wl_add, args=(nm,),
                         disabled=nm in have, width="stretch")
    if st.session_state.get("wl_msg"):
        st.info(st.session_state.pop("wl_msg"))

    wl = st.session_state["wl"]
    if not wl:
        st.info("아직 넣은 종목이 없습니다. 위에서 종목을 넣어 주세요.")
        return
    cards = []
    with st.spinner("신호등을 확인하는 중입니다..."):
        for x in wl:
            d = load_daily(x["code"])
            if d is not None and len(d) >= 60:
                cards.append((x, light_of(d)))
    cnt = {k: sum(1 for c in cards if c[1]["state"]["light"] == k) for k in LIGHTS}
    st.header(f"내 관심종목 {len(cards)}개")
    st.markdown("<div class='verdict'>" + " &nbsp; ".join(f"{LIGHTS[k][0]} {t} {cnt[k]}개" for k, t in
                [("red", "내려가는 흐름"), ("yellow", "갈림길"), ("green", "하락 추세선 돌파"), ("blue", "오르는 흐름")]) + "</div>",
                unsafe_allow_html=True)
    cols = None
    for i, (x, L) in enumerate(cards):
        if i % 2 == 0:
            cols = st.columns(2)
        emo, bg, fg = LIGHTS[L["state"]["light"]]
        lines = [f"<div class='wc-h'>{emo} <b>{x['name']}</b> <span class='wc-p'>{L['last']:,.0f}원 "
                 f"<span style='color:{UP if L['chg'] > 0 else DOWN}'>{pct(L['chg'])}</span></span></div>",
                 f"<div class='wc-t' style='color:{fg}'>{L['state']['title']}</div>"]
        if L["keys"]:
            k0 = L["keys"][0]
            lines.append(f"<div class='wc-l'>🛡️ 중요 지지선 {k0['price']:,.0f}원 · 지금보다 {abs(k0['gap']) * 100:.1f}% 아래</div>")
        if x["avg"]:
            p = L["last"] / x["avg"] - 1
            lines.append(f"<div class='wc-l'>💰 내 평단 {x['avg']:,.0f}원 → <b style='color:{UP if p > 0 else DOWN}'>{pct(p)}</b></div>")
        with cols[i % 2].container(border=True):
            st.markdown(f"<div class='wc' style='border-left:6px solid {fg}'>{''.join(lines)}</div>", unsafe_allow_html=True)
            with st.expander("💰 내 평단 넣기 (몰라도 됩니다)"):
                st.number_input("평단가 (원)", min_value=0, value=int(x["avg"]), step=100, key=f"wa_{x['code']}",
                                on_change=wl_set_avg, args=(x["code"],))
            b1, b2 = st.columns([3, 1])
            b1.button("🔍 닮은꼴 차트 보기", key=f"go_{x['code']}", on_click=goto, args=(x["code"],), width="stretch")
            b2.button("✖ 빼기", key=f"del_{x['code']}", on_click=wl_del, args=(x["code"],), width="stretch")
    st.markdown(f"<div class='warnbox'>⚠ {DISCLAIMER}</div>", unsafe_allow_html=True)


def page_weather():
    st.title("🌦️ 테마 날씨")
    guide("테마마다 대표 종목들의 <b>추세 신호등</b>을 모아 날씨로 보여 드립니다.<br>"
          "☀️ 맑음 = 오르는 흐름인 종목이 많음 · ⛅ 구름 조금 · ☁️ 흐림 · 🌧️ 비 = 내려가는 흐름인 종목이 많음")
    with st.spinner("테마 날씨를 계산하는 중입니다... (처음 한 번은 1분쯤 걸립니다)"):
        tw, j = theme_weather()
    if tw.empty:
        st.info("테마 정보를 불러오지 못했습니다. 잠시 뒤 다시 열어 주세요.")
        return
    cnt = {w: 0 for w in ["맑음", "구름 조금", "흐림", "비"]}
    for s in tw["score"]:
        cnt[weather(s)[1]] += 1
    st.markdown("<div class='verdict'>오늘 테마 " + f"{len(tw)}개: " +
                " &nbsp; ".join(f"{weather(v)[0]} {k} {cnt[k]}개" for k, v in
                                [("맑음", .6), ("구름 조금", .35), ("흐림", .2), ("비", 0)]) + "</div>", unsafe_allow_html=True)
    order = st.radio("순서", ["☀️ 맑은 테마부터", "🌧️ 비 오는 테마부터"], horizontal=True, label_visibility="collapsed")
    show = tw if order.startswith("☀️") else tw.iloc[::-1]
    n_show = 12 if not st.session_state.get("wall") else len(show)

    def card(r):
        e, w, bg = weather(r.score)
        return (f"<div class='wt' style='background:{bg}'><div class='wt-e'>{e}</div><div class='wt-n'>{r.theme}</div>"
                f"<div class='wt-w'>{w}</div><div class='wt-c'>🔵 {r.up} · 🟡 {r.mid} · 🔴 {r.dn} <span>/ {r.n}종목</span></div></div>")
    st.markdown("<div class='wgrid'>" + "".join(card(r) for r in show.head(n_show).itertuples()) + "</div>", unsafe_allow_html=True)
    st.checkbox(f"테마 {len(show)}개 모두 보기", key="wall")
    st.caption("🔵 오르는 흐름(하락 추세선 돌파 포함) · 🟡 갈림길 · 🔴 내려가는 흐름. 종목 수는 대형주와 이미 받아 둔 종목 기준입니다.")

    st.header("테마 속 종목 보기")
    guide("찾는 테마나 종목 이름을 넣거나, 아래 분야 버튼을 누르세요. 맞는 테마가 나오면 눌러서 종목 신호등을 보시면 됩니다.")

    def set_q(v: str):
        st.session_state["th_q"] = v
        st.session_state.pop("th_sel", None)

    q = st.text_input("테마 또는 종목 이름으로 찾기", key="th_q", placeholder="예: 반도체, 방산, 삼성전자").strip()
    chips = ["반도체", "2차전지", "방위산업", "바이오", "자동차", "AI", "로봇", "조선", "원자력", "게임", "엔터", "화장품"]
    cc = st.container(key="thchips").columns(6)
    for i, c in enumerate(chips):
        cc[i % 6].button(c, key=f"chip_{c}", on_click=set_q, args=(c,), width="stretch",
                         type="primary" if q == c else "secondary")
    if q:
        by_name = [x for x in show["theme"] if q.lower() in x.lower()]
        stock_th = j[j["name"].str.contains(q, case=False, regex=False)]["theme"].unique().tolist()
        found = by_name + [x for x in show["theme"] if x in stock_th and x not in by_name]
        if not found:
            st.info(f"'{q}'(이)가 들어간 테마나 종목을 찾지 못했습니다. 다른 말로 찾아보세요.")
            st.markdown(f"<div class='warnbox'>⚠ {DISCLAIMER}</div>", unsafe_allow_html=True)
            return
        st.markdown(f"<div style='font-size:17px;font-weight:700;margin:8px 0 4px 0'>'{q}' 관련 테마 {len(found)}개 · 눌러서 고르세요</div>",
                    unsafe_allow_html=True)
    else:
        found = show["theme"].head(12).tolist()
        st.markdown("<div style='font-size:17px;font-weight:700;margin:8px 0 4px 0'>위 순서대로 12개 · 눌러서 고르세요</div>", unsafe_allow_html=True)
    sc = tw.set_index("theme")["score"]
    if st.session_state.get("th_sel") not in found:
        st.session_state["th_sel"] = found[0]
    tc = None
    for i, x in enumerate(found[:24]):
        if i % 3 == 0:
            tc = st.columns(3)
        tc[i % 3].button(f"{weather(sc[x])[0]} {x}", key=f"ths_{x}", width="stretch",
                         type="primary" if x == st.session_state["th_sel"] else "secondary",
                         on_click=lambda v=x: st.session_state.__setitem__("th_sel", v))
    th = st.session_state["th_sel"]
    e_, w_, _ = weather(sc[th])
    st.markdown(f"<div class='verdict' style='margin-top:14px'>{e_} '{th}' 테마 종목 · {w_}</div>", unsafe_allow_html=True)
    sub = j[j["theme"] == th]
    rank = {"blue": 0, "green": 1, "yellow": 2, "red": 3}
    sub = sub.assign(r=sub["light"].map(rank)).sort_values(["r", "mcap_bil"], ascending=[True, False])
    cols = None
    for i, x in enumerate(sub.itertuples()):
        if i % 3 == 0:
            cols = st.columns(3)
        cols[i % 3].button(f"{LIGHTS[x.light][0]} {x.name}", key=f"tw_{x.code}", on_click=goto, args=(x.code,), width="stretch")
    st.caption("🔵 오르는 흐름 · 🟡 갈림길 · 🔴 내려가는 흐름 · 종목을 누르면 닮은꼴 차트로 넘어갑니다.")
    st.markdown(f"<div class='warnbox'>⚠ {DISCLAIMER}</div>", unsafe_allow_html=True)


if "page" not in st.session_state:
    st.session_state["page"] = PAGES[0]
    if st.query_params.get("code"):                 # 물린 주식 계산기 등에서 ?code=005930 으로 들어온 경우
        st.session_state["kw"] = st.query_params["code"]
st.radio("화면", PAGES, key="page", horizontal=True, label_visibility="collapsed")
if st.session_state["page"] == PAGES[1]:
    page_watch()
    st.stop()
if st.session_state["page"] == PAGES[2]:
    page_weather()
    st.stop()

# ---------- 상단 ----------
st.title("🔍 닮은꼴 차트")
guide("종목을 넣으면 <b>① 지금 추세가 어떤지</b>, <b>② 지금과 닮았던 과거 차트들은 그 뒤에 어떻게 됐는지</b>를 쉽게 보여 드립니다.")

if "kw" not in st.session_state:
    st.session_state["kw"] = "삼성전자"
with st.form("f", border=False):
    a, b = st.columns([4, 1])
    typed = a.text_input("종목 이름 또는 종목 코드", value=st.session_state["kw"], placeholder="예: 삼성전자 또는 005930")
    b.markdown("<div style='height:32px'></div>", unsafe_allow_html=True)
    if b.form_submit_button("🔍 검색", type="primary", width="stretch"):
        st.session_state["kw"] = typed
res = search(st.session_state["kw"])
if not res:
    st.warning(f"'{st.session_state['kw']}' 종목을 찾지 못했습니다. 이름(예: 삼성전자)이나 6자리 코드를 다시 넣어 주세요.")
    st.stop()
if len(res) > 1:
    labels = [f"{r['name']} ({r['code']})" for r in res]
    sel = res[labels.index(st.selectbox("검색된 종목이 여러 개입니다. 하나를 고르세요", labels))]
else:
    sel = res[0]
code, name = sel["code"], sel["name"]
c0, c1, c2 = st.columns(3)
SAME = c0.radio("비교 대상", ["같은 테마", "전체 대형주"], horizontal=True) == "같은 테마"
W = WINDOWS[c1.radio("비교할 차트 길이", list(WINDOWS), horizontal=True)]
H = HORIZONS[c2.radio("과거 사례 결과를 볼 기간", list(HORIZONS), horizontal=True)]
theme = None
if SAME:
    with st.spinner("테마를 찾는 중입니다..."):
        ths = theme_choices(code)
    if ths:
        theme = st.selectbox(f"어떤 테마와 비교할까요? ({name}이 들어 있는 테마 {len(ths)}개, 최근 1년 같이 많이 움직인 순서)", ths)
    else:
        st.info(f"{name}은(는) 네이버 테마에 들어 있지 않아 전체 대형주와 비교합니다.")
hname = "1개월" if H == 20 else "3개월"

with st.spinner("과거 10년 차트에서 닮은꼴을 찾는 중입니다... (처음 한 번은 30초쯤 걸립니다)"):
    df = load_daily(code)
    if df is None or len(df) < W + 30:
        st.error(f"{name}은(는) 상장한 지 얼마 안 돼 비교할 차트가 부족합니다.")
        st.stop()
    uni = load_pool(code, theme)
    base = pool_base(code, theme, H)
    an = analogs(code, theme, W, H, tuple(df["close"].to_numpy(float)[-W:]))
    group = f"'{theme}' 테마" if theme else "국내 대형주"
    stt = P.summarize(an)

view = df.iloc[-180:].copy()
halt = P.halted_days(view)
down, sup = P.trend_lines(view)
state = P.trend_state(view, down, sup)
if halt >= 3:
    st.warning(f"⚠ {name}은(는) 최근 {halt}거래일 동안 거래가 없었습니다(거래정지 등). 추세와 닮은꼴 결과를 정확히 볼 수 없으니 참고만 하세요.")
    state = dict(light="yellow", title="거래가 멈춘 상태", text=f"최근 {halt}거래일 동안 거래가 없어 지금 추세를 판단할 수 없습니다.",
                 gap=None, line_now=None, bk=None)
keys = P.key_supports(view)
emo, bg, fg = LIGHTS[state["light"]]
last = view["close"].iloc[-1]

# ---------- 한눈에 보기 ----------
st.header(f"📋 {name} 한눈에 보기")
rows = [f"<div class='row'><div class='ic'>{emo}</div><div><div class='h' style='color:{fg}'>{state['title']}</div>"
        f"<div class='s'>{state['text']}</div></div></div>"]
if keys:
    k0 = keys[0]
    tt = f"{k0['touches']}번 버텨 낸 가격" if k0["touches"] >= 2 else "최근 9개월 최저가"
    rows.append(f"<div class='row'><div class='ic'>🛡️</div><div><div class='h'>중요 지지선 <span style='color:#6a1b9a'>{k0['price']:,.0f}원</span></div>"
                f"<div class='s'>{tt}입니다. 지금 주가보다 {abs(k0['gap']) * 100:.1f}% 아래에 있습니다.</div></div></div>")
if not an.empty:
    rows.append(f"<div class='row'><div class='ic'>📊</div><div><div class='h'>닮은 과거 {stt['n']}번 중 <span style='color:{UP}'>{stt['up']}번</span> 올랐습니다</div>"
                f"<div class='s'>{group}에서 찾은 과거 사례, {hname} 뒤 기준입니다. {verdict(stt)}</div></div></div>")
    if stt["peak_day"] is not None:
        rows.append(f"<div class='row'><div class='ic'>📅</div><div><div class='h'>오른 경우, {when(stt['peak_day'])}가 가장 높았습니다</div>"
                    f"<div class='s'>과거 사례의 가운데 값일 뿐, 이번에도 같다는 뜻은 아닙니다.</div></div></div>")
st.markdown(f"<div class='big' style='background:{bg};border-color:{fg}'>{''.join(rows)}</div>", unsafe_allow_html=True)

# ---------- ① 추세선 ----------
st.header("① 지금 추세는? (추세선)")
names4 = [("red", "🔴 내려가는 흐름"), ("yellow", "🟡 갈림길"), ("green", "🟢 하락 추세선 돌파"), ("blue", "🔵 오르는 흐름")]
st.markdown("<div class='legend4'>" + "".join(
    f"<div class='{'on' if k == state['light'] else ''}' style='{'border-color:' + fg if k == state['light'] else ''}'>{t}</div>" for k, t in names4) + "</div>",
    unsafe_allow_html=True)
candle = st.checkbox("봉 차트로 보기 (익숙하신 분만)", value=False)

idx = view.index
fut = pd.bdate_range(idx[-1] + pd.Timedelta(days=1), periods=15)
allx = idx.append(fut)
fig = go.Figure()
if candle:
    fig.add_trace(go.Candlestick(x=idx, open=view["open"], high=view["high"], low=view["low"], close=view["close"],
                                 increasing=dict(line=dict(color=UP), fillcolor=UP), decreasing=dict(line=dict(color=DOWN), fillcolor=DOWN)))
else:
    fig.add_trace(go.Scatter(x=idx, y=view["close"], mode="lines", line=dict(color="#1a1a1a", width=2.5),
                             hovertemplate="%{x|%Y-%m-%d} %{y:,.0f}원<extra></extra>"))


def draw_line(ln, color, label, above=True):
    xs = np.arange(ln.i0, len(allx))
    ys = ln.at(xs)
    fig.add_trace(go.Scatter(x=allx[xs], y=ys, mode="lines", line=dict(color=color, width=3.5, dash="dash"), hoverinfo="skip"))
    j = min(len(xs) - 1, max(3, len(xs) // 6))          # 선의 앞쪽(왼쪽)에 이름표 → 오른쪽 '오늘' 표시와 겹치지 않게
    right_side = xs[j] > len(allx) * 0.55
    fig.add_annotation(x=allx[xs[j]], y=ys[j], text=f"<b>{label}</b>", showarrow=False, xanchor="right" if right_side else "left",
                       yanchor="bottom" if (above and not right_side) else "top", yshift=8 if (above and not right_side) else -8,
                       font=dict(size=15, color=color), bgcolor="rgba(255,255,255,.9)")


if down is not None:
    draw_line(down, "#e65100", "하락 추세선")
if sup is not None:
    draw_line(sup, "#2e7d32", "상승 추세선", above=False)
for kk in keys:
    fig.add_hline(y=kk["price"], line=dict(color="#6a1b9a", width=2.5))
    tt = f"{kk['touches']}번 버팀" if kk["touches"] >= 2 else "최근 최저"
    fig.add_annotation(x=idx[len(idx) // 3], y=kk["price"], text=f"<b>중요 지지선 {kk['price']:,.0f}원 ({tt})</b>", showarrow=False,
                       xanchor="center", yanchor="top", yshift=-4, font=dict(size=14, color="#6a1b9a"), bgcolor="rgba(255,255,255,.85)")
if state.get("bk") is not None:
    d = state["bk"]
    fig.add_trace(go.Scatter(x=[idx[d]], y=[view["close"].iloc[d]], mode="markers", marker=dict(symbol="star", size=20, color="#1b5e20",
                             line=dict(color="#fff", width=2)), hoverinfo="skip"))
    fig.add_annotation(x=idx[d], y=view["close"].iloc[d], text="<b>여기서 돌파</b>", showarrow=True, arrowhead=0, ay=45, ax=-40, xanchor="right",
                       font=dict(size=15, color="#1b5e20"), bgcolor="#fff")
fig.add_trace(go.Scatter(x=[idx[-1]], y=[last], mode="markers", marker=dict(size=14, color="#1a1a1a"), hoverinfo="skip"))
fig.add_annotation(x=idx[-1], y=last, text=f"<b>오늘 {last:,.0f}원</b>", showarrow=True, arrowhead=0, ax=-90, ay=-70,
                   font=dict(size=15), bgcolor="#fff", bordercolor="#1a1a1a", borderwidth=1)
fig.add_vrect(x0=fut[0], x1=fut[-1], fillcolor="#f3f5f8", line_width=0, layer="below")
fig.update_xaxes(tickformat="%-m월", dtick="M2", tickangle=0, rangeslider_visible=False, range=[idx[0] - pd.Timedelta(days=3), fut[-1]])
fig.update_yaxes(tickformat=",")
layout(fig, 430)
st.plotly_chart(fig, config=CHART_CFG, width="stretch")
st.caption("검은 선이 주가(종가), 주황 점선이 고점을 이은 하락 추세선, 초록 점선이 저점을 이은 상승 추세선, 보라 가로선이 여러 번 반등했던 중요 지지선입니다. "
           "오른쪽 회색 부분은 추세선을 앞으로 3주 늘려 그린 것입니다.")

# ---------- ② 닮은 과거 결과 ----------
st.header(f"② 지금과 닮았던 과거, {hname} 뒤에는?")
if an.empty:
    st.info("비슷한 모양의 과거 차트를 찾지 못했습니다. 위에서 '전체 대형주'나 다른 차트 길이를 골라 보세요.")
    st.markdown(f"<div class='warnbox'>⚠ {DISCLAIMER}</div>", unsafe_allow_html=True)
    st.stop()
note = ""
if stt["n"] < 15:
    note = "<br>⚠ 비교할 사례가 적습니다. 위에서 다른 테마나 '전체 대형주'를 고르면 더 많은 사례를 볼 수 있습니다."
elif stt["corr"] < 0.8:
    note = "<br>⚠ 아주 닮은 과거가 많지 않습니다. 가볍게 참고하세요."
guide(f"{group} {uni['code'].nunique()}종목의 10년 차트에서 지금 {name}과 <b>모양이 비슷했던 때를 {stt['n']}번</b> 찾았습니다. "
      f"그때마다 {hname} 뒤에 어떻게 됐는지 세어 봤습니다.{note}")
if theme:
    mem = uni.drop_duplicates("code")["name"].tolist()
    with st.expander(f"🔎 비교한 {group} {len(mem)}종목 보기"):
        st.markdown(f"<div style='font-size:17px;line-height:1.8'>{' · '.join(mem)}</div>"
                    "<div style='font-size:15px;color:#555;margin-top:6px'>네이버 증권의 테마 분류에서 시가총액이 큰 순서로 최대 40종목을 골랐습니다.</div>",
                    unsafe_allow_html=True)
st.markdown(
    f"<div class='split'><div style='flex:{max(stt['up'], 0.001)};background:{UP}'>{'오름 ' + str(stt['up']) + '번' if stt['up'] else ''}</div>"
    f"<div style='flex:{max(stt['down'], 0.001)};background:{DOWN}'>{'내림 ' + str(stt['down']) + '번' if stt['down'] else ''}</div></div>"
    f"<div class='verdict'>👉 {stt['n']}번 중 {stt['up']}번 오르고 {stt['down']}번 내렸습니다. {verdict(stt)}</div>"
    "<div class='facts'>"
    f"<div><span>📈 그중 크게 오른 적 (20% 넘게)</span><b style='color:{UP}'>{stt['big']}번</b></div>"
    f"<div><span>📉 그중 크게 내린 적 (10% 넘게)</span><b style='color:{DOWN}'>{stt['crash']}번</b></div>"
    f"<div><span>➗ {hname} 뒤 평균</span><b style='color:{UP if stt['avg'] > 0 else DOWN}'>{pct(stt['avg'])}</b></div>"
    "</div>", unsafe_allow_html=True)
st.caption(f"참고: {group}에서 아무 날이나 골랐을 때는 100번 중 {base['up'] * 100:.0f}번이 {hname} 뒤에 올랐습니다. "
           "'크게 오른 적·내린 적'은 그 기간 중간에 한 번이라도 그만큼 움직인 경우입니다.")

# ---------- ③ 가장 닮은 과거 차트 ----------
st.header("③ 가장 닮은 과거 차트 크게 보기")
uni_g = {c: g for c, g in uni.groupby("code")}
ups, downs = an[an["ret"] > 0], an[an["ret"] <= 0]
kinds = [f"📈 오른 사례 ({len(ups)}번)", f"📉 내린 사례 ({len(downs)}번)"]
kind = st.radio("어떤 사례를 볼까요?", kinds, index=0 if len(ups) else 1, horizontal=True)
sub = ups if kind == kinds[0] else downs
if sub.empty:
    st.info("이쪽 사례는 없어서 다른 쪽 사례를 보여 드립니다.")
    sub = downs if sub is ups else ups
st.caption(f"닮은 과거 {stt['n']}번 중 {'오른' if sub is ups else '내린'} {len(sub)}번을 닮은 순서로 보여 드립니다. "
           f"전체로는 오른 경우 {stt['up']}번, 내린 경우 {stt['down']}번이었습니다(② 참고).")
top5 = sub.head(5)
opts = [f"{k + 1}. {r.name} ({r.start:%Y}년)" for k, r in enumerate(top5.itertuples())]
pick = st.radio("볼 차트를 고르세요", opts, horizontal=True, label_visibility="visible")
r = top5.iloc[opts.index(pick)]
px = uni_g[r["code"]]["close"].to_numpy(float)
seg = np.log(px[int(r["s"]): int(r["e"]) + H + 1])
m_, s_ = seg[:W].mean(), seg[:W].std()
pz = (seg - m_) / s_
qz = P._z(np.log(df["close"].to_numpy(float)[-W:]))
xs = np.arange(-W + 1, H + 1)
col = UP if r["ret"] > 0 else DOWN
f = go.Figure()
f.add_vrect(x0=0, x1=H, fillcolor="#f3f5f8", line_width=0, layer="below")
f.add_trace(go.Scatter(x=xs[:W], y=pz[:W], mode="lines", line=dict(color="#9aa7b4", width=5), hoverinfo="skip"))
f.add_trace(go.Scatter(x=xs[W - 1:], y=pz[W - 1:], mode="lines", line=dict(color=col, width=5), hoverinfo="skip"))
f.add_trace(go.Scatter(x=xs[:W], y=qz, mode="lines", line=dict(color="#1a1a1a", width=4), hoverinfo="skip"))
f.add_vline(x=0, line=dict(color="#333", dash="dot", width=2))
ytop = max(np.nanmax(pz), np.nanmax(qz)) + .4
f.add_annotation(x=-W / 2, y=ytop, text="<b>여기까지 닮은 모양</b>", showarrow=False, font=dict(size=15, color="#333"))
f.add_annotation(x=H / 2, y=ytop, text=f"<b>그 뒤 {hname}</b>", showarrow=False, font=dict(size=15, color="#333"))
f.add_annotation(x=xs[-1], y=pz[-1], text=f"<b>{pct(r['ret'])}</b>", showarrow=False, xanchor="right", yanchor="bottom", yshift=10,
                 font=dict(size=20, color=col), bgcolor="rgba(255,255,255,.85)")
f.update_xaxes(tickvals=[-W + 1, 0, H], ticktext=[f"{'3' if W == 60 else '6'}개월 전", "오늘", f"{hname} 뒤"])
layout(f, 380, show_y=False)
f.update_yaxes(range=[min(np.nanmin(pz), np.nanmin(qz)) - .3, ytop + .4], showgrid=False)
st.plotly_chart(f, config=CHART_CFG, width="stretch")
st.markdown(f"<div class='legend' style='font-size:16px;font-weight:700;display:flex;gap:18px;flex-wrap:wrap'>"
            f"<span>━ 검은 선: 지금 {name}</span><span style='color:#7d8b98'>━ 회색 선: 과거 {r['name']}</span>"
            f"<span style='color:{col}'>━ {'빨간' if col == UP else '파란'} 선: 과거 {r['name']}의 그 뒤 움직임</span></div>", unsafe_allow_html=True)
st.markdown(f"<div class='say'><b>{r['name']}</b>의 {r['start']:%Y년 %m월}~{r['end']:%m월} 차트는 지금 {name} 차트와 "
            f"<b>{r['corr'] * 100:.0f}%</b> 닮았습니다. 그 뒤 {hname} 동안 <b style='color:{col}'>{pct(r['ret'])}</b> 움직였고, "
            f"중간에 가장 높았을 때는 <b style='color:{UP}'>{pct(r['max_ret'])}</b>, 가장 낮았을 때는 <b style='color:{DOWN}'>{pct(r['min_ret'])}</b>였습니다.</div>",
            unsafe_allow_html=True)
st.caption("두 종목은 가격이 달라서 모양만 겹쳐 그렸습니다.")

# ---------- ④ 내 평단 ----------
st.header("④ 내 평단으로 보기")
guide("가지고 계신 종목이면 <b>평단가</b>를 넣어 보세요. 지금 수익률과, 내 평단이 추세선·지지선과 비교해 어디쯤인지 보여 드립니다. (넣지 않으셔도 됩니다)")
a1, a2 = st.columns(2)
avg = a1.number_input("내 평단가 (원)", min_value=0, value=0, step=100, key=f"avg_{code}")
qty = a2.number_input("가진 수량 (주) · 몰라도 됩니다", min_value=0, value=0, step=1, key=f"qty_{code}")
if avg > 0:
    p = last / avg - 1
    money = f" · 평가손익 <b style='color:{UP if p > 0 else DOWN}'>{(last - avg) * qty:+,.0f}원</b>" if qty else ""
    st.markdown(f"<div class='verdict' style='font-size:22px'>💰 지금 <span style='color:{UP if p > 0 else DOWN}'>{pct(p)}</span>"
                f"<span style='font-size:17px;font-weight:600'> (평단 {avg:,.0f}원 → 오늘 {last:,.0f}원){money}</span></div>",
                unsafe_allow_html=True)
    # 가격 사다리: 높은 가격부터
    lad = [(avg, "💰 내 평단", "#6d4c41"), (last, "📍 오늘 주가", "#1a1a1a")]
    if down is not None:
        lad.append((float(down.at(len(view) - 1)), "하락 추세선 (오늘 위치)", "#e65100"))
    if sup is not None:
        lad.append((float(sup.at(len(view) - 1)), "상승 추세선 (오늘 위치)", "#2e7d32"))
    for kk in keys:
        lad.append((kk["price"], "중요 지지선", "#6a1b9a"))
    lad.sort(key=lambda x: -x[0])
    st.markdown("<div class='facts'>" + "".join(
        f"<div style='{'background:#fff8e1' if t.startswith('💰') else ''}'><span style='color:{c}'>{t}</span><b style='color:{c}'>{v:,.0f}원</b></div>"
        for v, t, c in lad) + "</div>", unsafe_allow_html=True)
    st.caption("가격이 높은 것부터 위에서 아래로 늘어놓았습니다.")
    req = avg / last - 1
    if p < 0:
        k = int((an["max_ret"] >= req).sum())
        st.markdown(f"<div class='say'>📊 지금과 닮은 과거 {stt['n']}번 중, {hname} 안에 <b>내 평단 가격({pct(req)} 위)까지 올라온 적이 있는 경우는 "
                    f"<span style='color:{UP}'>{k}번</span></b>이었습니다.</div>", unsafe_allow_html=True)
    else:
        k = int((an["min_ret"] <= req).sum())
        st.markdown(f"<div class='say'>📊 지금과 닮은 과거 {stt['n']}번 중, {hname} 안에 <b>내 평단 가격({pct(req)} 아래)까지 내려간 적이 있는 경우는 "
                    f"<span style='color:{DOWN}'>{k}번</span></b>이었습니다.</div>", unsafe_allow_html=True)
    with st.expander("🧮 더 사면 평단이 얼마가 될까? (계산만 해 드립니다)"):
        if not qty:
            st.info("위에 '가진 수량'을 넣으면 계산할 수 있습니다.")
        else:
            b1, b2 = st.columns(2)
            bp = b1.number_input("더 살 가격 (원)", min_value=0, value=int(last), step=100, key=f"bp_{code}")
            bq = b2.number_input("더 살 수량 (주)", min_value=0, value=0, step=1, key=f"bq_{code}")
            if bq:
                na = (avg * qty + bp * bq) / (qty + bq)
                st.markdown(f"<div class='say'>새 평단 <b>{na:,.0f}원</b> (지금보다 {pct(na / last - 1)}) · 총 {qty + bq:,}주 · "
                            f"추가로 드는 돈 {bp * bq:,.0f}원</div>", unsafe_allow_html=True)
            st.caption("단순 계산 결과이며, 더 사라는 뜻이 아닙니다.")
    if p < 0:
        st.link_button("🩹 물린 주식 계산기에서 더 자세히 계산해 보기", CALC_URL)

# ---------- 전체 목록 ----------
with st.expander(f"📄 닮은 과거 {stt['n']}번 전체 목록 보기"):
    trs = "".join(
        f"<tr><td>{x.name}</td><td class='hide-m'>{x.start:%Y.%m}~{x.end:%Y.%m}</td><td class='n'>{x.corr * 100:.0f}%</td>"
        f"<td class='n' style='color:{UP if x.ret > 0 else DOWN}'>{pct(x.ret)}</td><td class='n hide-m'>{pct(x.max_ret)}</td><td class='n hide-m'>{pct(x.min_ret)}</td></tr>"
        for x in an.itertuples())
    st.markdown(f"<table class='ctable'><tr><th>종목</th><th class='hide-m'>닮은 기간</th><th>닮음</th><th>{hname} 뒤</th>"
                f"<th class='hide-m'>중간 최고</th><th class='hide-m'>중간 최저</th></tr>{trs}</table>", unsafe_allow_html=True)

st.markdown(f"<div class='warnbox'>⚠ {DISCLAIMER}</div>", unsafe_allow_html=True)
st.caption(f"데이터: 네이버 증권 일봉(수정주가) · 비교 대상: {group} {uni['code'].nunique()}종목, "
           f"{uni['date'].min():%Y년 %m월}~{uni['date'].max():%Y년 %m월 %d일}")
