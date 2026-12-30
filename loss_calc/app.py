"""물린 주식 계산기 — 평단·수량을 넣으면 본전까지 필요한 상승률, 과거 닮은꼴의 회복 사례,
평단 낮추기 역산, 나눠 사기 표를 계산해 준다. (계산만 · 매수/매도 권유 없음)"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import naver_data as nd
import pattern as P
import universe

st.set_page_config(page_title="물린 주식 계산기", page_icon="🩹", layout="wide")

DISCLAIMER = ("본 프로그램은 과거 차트 사례를 통계로 보여 주는 참고 자료이며, 앞으로의 주가를 예측하거나 "
              "특정 종목의 매수·매도를 권유하지 않습니다. 투자 판단과 책임은 투자자 본인에게 있습니다.")
UP, DOWN, GREY = "#d32f2f", "#1565c0", "#444444"
CHART_CFG = {"displaylogo": False, "locale": "ko", "displayModeBar": False}
LIGHTS = {"red": ("🔴", "#ffebee", "#c62828"), "yellow": ("🟡", "#fff8e1", "#b26a00"),
          "green": ("🟢", "#e8f5e9", "#1b5e20"), "blue": ("🔵", "#e3f2fd", "#0d47a1")}
WINDOWS = {"최근 3개월 모양": 60, "최근 6개월 모양": 120}
HORIZONS = {"1개월 뒤": 20, "3개월 뒤": 60}
# 닮은꼴 차트 프로그램 주소 (배포 후 실제 주소로 바꾸기)
CHART_URL = "https://similar-chart-kr.streamlit.app"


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


def page_bag():
    st.title("🩹 물린 주식 계산기")
    guide("손실 중인 종목의 <b>이름·평단가·수량</b>을 넣으면 본전까지 얼마나 올라야 하는지, 더 사면 평단이 어떻게 바뀌는지 계산해 드립니다.<br>"
          "모든 결과는 <b>계산</b>일 뿐이며, 더 사거나 파는 것을 권하지 않습니다.")
    bag = st.session_state.setdefault("bag", dict(kw="", avg=0, qty=0))
    with st.form("bagf", border=False):
        c1, c2, c3 = st.columns([2, 1.5, 1])
        kw = c1.text_input("종목 이름", value=bag["kw"], placeholder="예: 삼성전자")
        avg = c2.number_input("내 평단가 (원)", min_value=0, value=int(bag["avg"]), step=100)
        qty = c3.number_input("가진 수량 (주)", min_value=0, value=int(bag["qty"]), step=1)
        if st.form_submit_button("🧮 계산하기", type="primary"):
            st.session_state["bag"] = bag = dict(kw=kw, avg=avg, qty=qty)
    if not bag["kw"] or not bag["avg"] or not bag["qty"]:
        st.info("종목 이름, 평단가, 수량을 모두 넣고 '계산하기'를 눌러 주세요.")
        return
    res = search(bag["kw"])
    if not res:
        st.warning(f"'{bag['kw']}' 종목을 찾지 못했습니다. 이름을 다시 확인해 주세요.")
        return
    s = next((x for x in res if x["name"] == bag["kw"].strip()), res[0])
    df = load_daily(s["code"])
    if df is None or len(df) < 80:
        st.warning("이 종목은 데이터가 부족해 계산할 수 없습니다.")
        return
    avg, qty = float(bag["avg"]), int(bag["qty"])
    last = float(df["close"].iloc[-1])
    p = last / avg - 1
    need = avg / last - 1
    L = light_of(df)

    # ① 지금 상태
    st.header(f"① {s['name']} 지금 상태")
    col = UP if p > 0 else DOWN
    rows = [f"<div class='row'><div class='ic'>💰</div><div><div class='h'>지금 <span style='color:{col}'>{pct(p)}</span> · "
            f"<span style='color:{col}'>{(last - avg) * qty:+,.0f}원</span></div>"
            f"<div class='s'>평단 {avg:,.0f}원 → 오늘 {last:,.0f}원 · {qty:,}주 (산 돈 {avg * qty:,.0f}원 → 지금 {last * qty:,.0f}원)</div></div></div>"]
    if p < 0:
        rows.append(f"<div class='row'><div class='ic'>🎯</div><div><div class='h'>본전이 되려면 지금보다 <span style='color:{UP}'>{pct(need)}</span> 올라야 합니다</div>"
                    f"<div class='s'>떨어진 폭({pct(p)})보다 더 많이 올라야 본전입니다. 손실이 클수록 이 차이가 커집니다.</div></div></div>")
    emo, bg, fg = LIGHTS[L["state"]["light"]]
    rows.append(f"<div class='row'><div class='ic'>{emo}</div><div><div class='h' style='color:{fg}'>지금 추세: {L['state']['title']}</div>"
                + (f"<div class='s'>중요 지지선 {L['keys'][0]['price']:,.0f}원 (지금보다 {abs(L['keys'][0]['gap']) * 100:.1f}% 아래)</div>" if L["keys"] else "")
                + "</div></div>")
    st.markdown(f"<div class='big' style='background:#fafafa;border-color:#cfd6df'>{''.join(rows)}</div>", unsafe_allow_html=True)
    if p >= 0:
        st.success("지금은 손실 중이 아닙니다. 아래 계산은 참고로만 보세요.")

    # ② 과거 닮은꼴로 보면
    st.header("② 지금과 닮은 과거에서는?")
    with st.spinner("과거 닮은꼴을 찾는 중입니다..."):
        q = tuple(df["close"].to_numpy(float)[-60:])
        a1, a3 = analogs(s["code"], None, 60, 20, q), analogs(s["code"], None, 60, 60, q)
    if a1.empty or a3.empty:
        st.info("비슷한 모양의 과거 차트를 찾지 못했습니다.")
    else:
        if p < 0:
            k1, k3 = int((a1["max_ret"] >= need).sum()), int((a3["max_ret"] >= need).sum())
            txt = "내 평단까지 올라온 적이 있는 경우"
        else:
            k1, k3 = int((a1["min_ret"] <= need).sum()), int((a3["min_ret"] <= need).sum())
            txt = "내 평단 아래로 내려간 적이 있는 경우"
        st.markdown("<div class='facts'>"
                    f"<div><span>1개월 안에 {txt}</span><b>{len(a1)}번 중 {k1}번</b></div>"
                    f"<div><span>3개월 안에 {txt}</span><b>{len(a3)}번 중 {k3}번</b></div></div>", unsafe_allow_html=True)
        st.caption("국내 대형주 10년 차트에서 지금 차트(최근 3개월)와 모양이 닮은 때를 찾아 센 것입니다. 앞으로도 같다는 뜻은 아닙니다.")
    st.link_button("🔍 닮은꼴 차트 프로그램에서 자세히 보기", f"{CHART_URL}/?code={s['code']}")

    # ③ 평단 낮추기 역산
    st.header("③ 평단을 얼마까지 낮추고 싶으세요?")
    guide("원하는 평단과 살 가격을 넣으면 <b>몇 주를 더 사야 하는지, 돈이 얼마 드는지</b> 계산해 드립니다.")
    t1, t2 = st.columns(2)
    dflt = int(round((avg + last) / 2, -2)) if p < 0 else int(avg)
    target = t1.number_input("원하는 평단 (원)", min_value=0, value=dflt, step=100, key=f"tg_{s['code']}")
    bp = t2.number_input("더 살 가격 (원)", min_value=0, value=int(last), step=100, key=f"tbp_{s['code']}")
    if bp >= target:
        st.warning(f"더 살 가격({bp:,.0f}원)이 원하는 평단({target:,.0f}원)보다 낮아야 평단을 그만큼 낮출 수 있습니다.")
    elif target >= avg:
        st.warning(f"원하는 평단은 지금 평단({avg:,.0f}원)보다 낮게 넣어 주세요.")
    else:
        n = int(np.ceil(qty * (avg - target) / (target - bp)))
        st.markdown(f"<div class='say'>📌 {bp:,.0f}원에 <b>{n:,}주</b>를 더 사면 평단이 약 <b>{(avg * qty + bp * n) / (qty + n):,.0f}원</b>이 됩니다.<br>"
                    f"추가로 드는 돈 <b>{bp * n:,.0f}원</b> · 전체 {qty + n:,}주 · 전체 들어간 돈 {avg * qty + bp * n:,.0f}원<br>"
                    f"그때 본전이 되려면 {bp:,.0f}원에서 <b style='color:{UP}'>{pct(((avg * qty + bp * n) / (qty + n)) / bp - 1)}</b> 올라야 합니다.</div>",
                    unsafe_allow_html=True)
        if n > qty * 3:
            st.warning(f"⚠ 지금 가진 수량의 {n / qty:.1f}배를 더 사야 합니다. 그만큼 이 종목에 들어간 돈이 커진다는 점도 함께 보세요.")

    # ④ 나눠 사기 표
    st.header("④ 나눠서 사면 평단은?")
    guide("같은 수량을 <b>지금 가격 → 10% 더 내렸을 때 → 20% 더 내렸을 때</b> 세 번 나눠 산다고 가정한 계산입니다.")
    each = st.number_input("한 번에 살 수량 (주)", min_value=1, value=max(1, qty // 3), step=1, key=f"each_{s['code']}")
    q_, cost = qty, avg * qty
    nb = "style='font-weight:500'"
    trs = [f"<tr><td style='word-break:keep-all'>지금 (산 것 없음)</td><td class='n' {nb}>-</td><td class='n' style='color:{UP}'>{avg:,.0f}원</td>"
           f"<td class='n hide-m' {nb}>{q_:,}주</td><td class='n' {nb}>{cost:,.0f}원</td></tr>"]
    for lab, px in [("지금 가격에", last), ("10% 더 내리면", last * 0.9), ("20% 더 내리면", last * 0.8)]:
        q_ += each
        cost += px * each
        trs.append(f"<tr><td style='word-break:keep-all'>{lab}</td><td class='n' {nb}>{px:,.0f}원</td><td class='n' style='color:{UP}'>{cost / q_:,.0f}원</td>"
                   f"<td class='n hide-m' {nb}>{q_:,}주</td><td class='n' {nb}>{cost:,.0f}원</td></tr>")
    st.markdown("<table class='ctable'><tr><th>언제</th><th>살 가격</th><th>새 평단</th><th class='hide-m'>수량</th><th>들어간 돈</th></tr>"
                + "".join(trs) + "</table>", unsafe_allow_html=True)
    st.caption("값이 더 내릴지는 아무도 모릅니다. 가격이 내려가면 평단은 낮아지지만, 들어간 돈과 손실 위험도 함께 커집니다.")
    st.markdown(f"<div class='warnbox'>⚠ 이 계산기는 단순 계산 결과를 보여 줄 뿐, 추가 매수나 손절을 권하지 않습니다. {DISCLAIMER}</div>",
                unsafe_allow_html=True)


page_bag()
