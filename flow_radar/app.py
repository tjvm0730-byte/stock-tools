"""외국인·기관 수급 레이더 (Streamlit). 네이버 증권 공개 데이터 기반, 무료. 시니어(50~60대) 기준 큰 글씨·고대비 UI."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import naver_data as nd

BASE = Path(__file__).resolve().parent
CACHE = BASE / "data_cache"
CACHE.mkdir(exist_ok=True)
# 고대비 색: 상승·순매수 빨강, 하락·순매도 파랑, 기관 진한 주황, 보조 글자 진회색
UP, DOWN, GRAY, INST, GREEN, INK = "#d32f2f", "#1565c0", "#555555", "#ef6c00", "#2e7d32", "#212121"
EOK = 1e8
DISCLAIMER = "본 자료는 투자 참고용이며 특정 종목의 매수·매도 권유가 아닙니다. 투자 판단과 책임은 투자자 본인에게 있습니다."
PERIODS = {"1일": 1, "3일": 3, "5일": 5, "10일": 10, "20일": 20}
PAGES = ["📡 수급 레이더", "🔍 연속 순매수", "📈 종목 상세", "🌐 시장 흐름"]
DEFAULT_KOSPI, DEFAULT_KOSDAQ = 200, 100
ROW_H = 41  # 표 한 줄 높이(px) — 큰 글씨 기준

st.set_page_config(page_title="외국인·기관 수급 레이더", page_icon="📡", layout="wide", initial_sidebar_state="auto")
st.markdown(
    """<style>
    .block-container{padding-top:3.6rem;padding-bottom:2rem;max-width:1500px}
    html, body, p, li, label, input, textarea, .stMarkdown{line-height:1.6}
    /* 보조 글자: 연회색 금지, 진회색 + 본문과 같은 크기 */
    div[data-testid="stCaptionContainer"], div[data-testid="stCaptionContainer"] p, small{color:#444444 !important;font-size:1rem !important;line-height:1.6}
    /* 숫자 카드(KPI) */
    [data-testid="stMetricLabel"] p{font-size:1rem !important;color:#333333 !important;font-weight:600;white-space:normal !important;line-height:1.35}
    [data-testid="stMetricLabel"] .stMarkdownEllipsis, [data-testid="stMetricLabel"] div{overflow:visible !important;white-space:normal !important;text-overflow:clip !important}
    [data-testid="stMetricValue"] > div{font-size:1.9rem !important;font-weight:700;color:#212121;white-space:normal !important;overflow:visible !important;text-overflow:clip !important;line-height:1.25}
    [data-testid="stMetricDelta"] > div{white-space:normal !important;overflow:visible !important;text-overflow:clip !important}
    /* 창이 좁을 때(노트북·사이드바 열림): 숫자 카드 한 줄에 2개 */
    @media (max-width:1400px){
      [class*="st-key-kpi"] div[data-testid="stHorizontalBlock"]{flex-wrap:wrap}
      [class*="st-key-kpi"] div[data-testid="stColumn"]{min-width:calc(50% - .5rem) !important;flex:1 1 calc(50% - .5rem) !important}
    }
    [data-testid="stMetricDelta"] > div{font-size:1rem !important}
    div[data-testid="stMetric"]{background:#f6f7f9;border:1px solid #cfd4da;border-radius:12px;padding:.6rem .9rem}
    /* 버튼·탭·입력: 높이 48px 이상, 글자 크게 */
    div[data-testid="stButton"] button, div[data-testid="stDownloadButton"] button, div[data-testid="stFormSubmitButton"] button{min-height:48px;font-size:1rem;font-weight:600;padding:.4rem 1.4rem}
    div[data-testid="stButtonGroup"] button, div[data-testid="stSegmentedControl"] button{min-height:48px;font-size:1rem !important;font-weight:600;padding:.4rem 1.1rem}
    div[data-testid="stButtonGroup"] button p, div[data-testid="stSegmentedControl"] button p{font-size:1rem !important}
    div[data-baseweb="select"] > div, div[data-testid="stNumberInputContainer"], div[data-testid="stTextInputRootElement"]{min-height:48px;font-size:1rem}
    div[data-baseweb="select"] *{font-size:1rem !important}
    input{font-size:1rem !important}
    div[data-testid="stRadio"] label p, div[data-testid="stCheckbox"] label p, div[data-testid="stToggle"] label p{font-size:1rem !important}
    div[data-testid="stRadio"] div[role="radiogroup"] label{min-height:44px;align-items:center}
    div[data-testid="stWidgetLabel"] p{font-size:1rem !important;font-weight:600;color:#212121}
    details summary p, details summary span{font-size:1rem !important;font-weight:600}
    div[data-testid="stAlert"] p{font-size:1rem !important}
    /* 화면 설명 상자: 항상 보이는 도움말 */
    .guide{background:#eef4fb;border-left:7px solid #1565c0;border-radius:10px;padding:.75rem 1.1rem;margin:.1rem 0 1rem;font-size:1rem;line-height:1.65;color:#212121}
    .guide b{color:#1565c0}
    div[data-testid="stElementToolbar"]{display:none}
    .news a{font-size:1rem;line-height:1.6}
    .news span{color:#444444;font-size:.95rem}
    /* 모바일(375px): 숫자 카드는 한 줄에 2개, 제목 축소 */
    @media (max-width:640px){
      .block-container{padding-left:.5rem;padding-right:.5rem}
      h1{font-size:1.5rem !important}
      h2{font-size:1.4rem !important}
      h3, h4{font-size:1.25rem !important}
      [data-testid="stMetricValue"] > div{font-size:1.45rem !important}
      [class*="st-key-kpi"] div[data-testid="stHorizontalBlock"]{flex-wrap:wrap;gap:.5rem}
      [class*="st-key-kpi"] div[data-testid="stColumn"]{min-width:calc(50% - .3rem) !important;flex:1 1 calc(50% - .3rem) !important}
      div[data-testid="stMetric"]{padding:.5rem .6rem}
    }
    </style>""",
    unsafe_allow_html=True,
)


# ---------------- 데이터 수집 / 캐시 ----------------
@st.cache_data(ttl=1800, show_spinner=False)
def load_universe(n_kospi: int, n_kosdaq: int) -> pd.DataFrame:
    a = nd.list_market("KOSPI", n_kospi)
    b = nd.list_market("KOSDAQ", n_kosdaq)
    return pd.concat([a, b], ignore_index=True).drop_duplicates("code")


def _fetch_one(code: str):
    try:
        df = nd.get_investor_trend(code, pages=1)
    except Exception:
        return code, None
    time.sleep(0.1)
    if df.empty:
        return code, None
    df = df.reset_index()
    df["code"] = code
    return code, df


def collect(universe: pd.DataFrame, workers: int = 4) -> None:
    codes = universe["code"].tolist()
    total = len(codes)
    bar = st.progress(0.0, text="수집 준비 중…")
    frames, failed, t0 = [], 0, time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_fetch_one, c) for c in codes]
        for i, f in enumerate(as_completed(futs), 1):
            _, df = f.result()
            if df is None:
                failed += 1
            else:
                frames.append(df)
            el = time.time() - t0
            eta = el / i * (total - i)
            bar.progress(i / total, text=f"수급 데이터 수집 중 {i}/{total}종목 · 경과 {el:.0f}초 · 남은 예상 {eta:.0f}초")
    bar.empty()
    if not frames:
        st.error("수집된 데이터가 없습니다. 네트워크 상태를 확인한 뒤 다시 시도하세요.")
        return
    inv = pd.concat(frames, ignore_index=True)
    inv["date"] = pd.to_datetime(inv["date"])
    today = datetime.now().strftime("%Y%m%d")
    CACHE.mkdir(exist_ok=True)
    inv.to_parquet(CACHE / f"investor_{today}.parquet", index=False)
    universe.to_parquet(CACHE / f"universe_{today}.parquet", index=False)
    meta = {
        "collected_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "n_kospi": int((universe["market"] == "KOSPI").sum()),
        "n_kosdaq": int((universe["market"] == "KOSDAQ").sum()),
        "total": total,
        "failed": failed,
        "latest_date": inv["date"].max().strftime("%Y-%m-%d"),
    }
    (CACHE / f"meta_{today}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    st.success(f"수집 완료: {total - failed}종목 저장, 실패 {failed}종목 건너뜀 (소요 {time.time() - t0:.0f}초)")


def latest_cache_path() -> Path | None:
    files = sorted(CACHE.glob("investor_*.parquet"))
    return files[-1] if files else None


@st.cache_data(ttl=3600, show_spinner=False)
def load_cache(path_str: str, mtime: float):
    path = Path(path_str)
    tag = path.stem.split("_")[1]
    inv = pd.read_parquet(path)
    inv["date"] = pd.to_datetime(inv["date"])
    uni_p = CACHE / f"universe_{tag}.parquet"
    uni = pd.read_parquet(uni_p) if uni_p.exists() else pd.DataFrame()
    meta_p = CACHE / f"meta_{tag}.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    return inv, uni, meta


def get_data():
    p = latest_cache_path()
    if p is None:
        return None, None, {}
    return load_cache(str(p), p.stat().st_mtime)


# ---------------- 계산 ----------------
@st.cache_data(ttl=3600, show_spinner=False)
def summarize(inv: pd.DataFrame, uni: pd.DataFrame, days: int) -> pd.DataFrame:
    dates = sorted(inv["date"].unique())[-days:]
    sub = inv[inv["date"].isin(dates)]
    g = sub.groupby("code").agg(
        foreign_qty=("foreign", "sum"), inst_qty=("inst", "sum"),
        foreign_amt=("foreign_value", "sum"), inst_amt=("inst_value", "sum"),
    )
    g["foreign_amt"] = (g["foreign_amt"] / EOK).round(1)
    g["inst_amt"] = (g["inst_amt"] / EOK).round(1)
    spark = inv.sort_values("date").groupby("code")["close"].apply(list).rename("spark")
    out = uni.set_index("code").join(g, how="inner").join(spark)
    return out.reset_index()


@st.cache_data(ttl=3600, show_spinner=False)
def daily_total(inv: pd.DataFrame) -> pd.DataFrame:
    d = inv.groupby("date")[["foreign_value", "inst_value"]].sum() / EOK
    d["both_buy"] = inv[(inv["foreign"] > 0) & (inv["inst"] > 0)].groupby("date").size()
    d["both_sell"] = inv[(inv["foreign"] < 0) & (inv["inst"] < 0)].groupby("date").size()
    return d.fillna(0).sort_index()


def _streak(vals) -> int:
    n = 0
    for v in reversed(list(vals)):
        if v > 0:
            n += 1
        else:
            break
    return n


@st.cache_data(ttl=3600, show_spinner=False)
def scan_table(inv: pd.DataFrame, uni: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for code, g in inv.sort_values("date").groupby("code"):
        f, i = g["foreign"].values, g["inst"].values
        sf, si = _streak(f), _streak(i)
        sb = _streak([(a > 0) and (b > 0) for a, b in zip(f, i)])
        ratio = g["foreign_ratio"].values
        r_now = ratio[-1] if len(ratio) else float("nan")
        r_prev = ratio[-6] if len(ratio) >= 6 else ratio[0]
        rows.append({
            "code": code, "f_streak": sf, "i_streak": si, "both_streak": sb,
            "f_cum": g["foreign_value"].values[-sf:].sum() / EOK if sf else 0.0,
            "i_cum": g["inst_value"].values[-si:].sum() / EOK if si else 0.0,
            "ratio": r_now, "ratio_chg": r_now - r_prev,
        })
    t = pd.DataFrame(rows).set_index("code")
    return uni.set_index("code").join(t, how="inner").reset_index()


@st.cache_data(ttl=7 * 86400, show_spinner=False)
def industry_map() -> pd.DataFrame:
    path = CACHE / "industry_map.parquet"
    if path.exists() and time.time() - path.stat().st_mtime < 7 * 86400:
        return pd.read_parquet(path)
    ind = nd.list_industries()
    frames = []
    for _, r in ind.iterrows():
        codes, page = [], 1
        while page <= 20:
            j = nd._get(f"{nd._M}/stocks/industry/{int(r['no'])}", {"page": page, "pageSize": 100}) or {}
            stocks = j.get("stocks", [])
            codes.extend(x["itemCode"] for x in stocks)
            if len(stocks) < 100:
                break
            page += 1
            time.sleep(0.1)
        if codes:
            frames.append(pd.DataFrame({"code": codes, "industry": r["name"]}))
        time.sleep(0.1)
    m = pd.concat(frames, ignore_index=True).drop_duplicates("code") if frames else pd.DataFrame(columns=["code", "industry"])
    CACHE.mkdir(exist_ok=True)
    m.to_parquet(path, index=False)
    return m


@st.cache_data(ttl=600, show_spinner=False)
def stock_trend(code: str) -> pd.DataFrame:
    return nd.get_investor_trend(code, pages=3)


@st.cache_data(ttl=600, show_spinner=False)
def stock_basic(code: str) -> dict:
    return nd.get_basic(code)


@st.cache_data(ttl=600, show_spinner=False)
def stock_news(code: str) -> list[dict]:
    return nd.get_news(code, 10)


@st.cache_data(ttl=3600, show_spinner=False)
def search(keyword: str) -> list[dict]:
    return nd.search_stock(keyword)


@st.cache_data(ttl=1800, show_spinner=False)
def index_daily(name: str) -> pd.DataFrame:
    return nd.get_index_daily(name, days=120).tail(60)


# ---------------- 표 / 차트 공통 ----------------
def guide(text: str):
    """화면 제목 아래에 항상 보이는 설명 상자(마우스 올리기 없이 바로 읽힘)."""
    st.markdown(f'<div class="guide">{text}</div>', unsafe_allow_html=True)


def color_sign(v):
    try:
        if v > 0:
            return f"color:{UP};font-weight:700"
        if v < 0:
            return f"color:{DOWN};font-weight:700"
    except TypeError:
        pass
    return ""


def csv_button(df: pd.DataFrame, name: str, key: str):
    out = df.drop(columns=["spark"], errors="ignore")
    st.download_button("⬇ 엑셀(CSV)로 저장", out.to_csv(index=False).encode("utf-8-sig"), file_name=name, mime="text/csv", key=key)


NUM = {"현재가(원)": st.column_config.NumberColumn(format="localized", width=100),
       "등락률(%)": st.column_config.NumberColumn(format="%.2f", width=78),
       "종목명": st.column_config.TextColumn(width=108), "시장": st.column_config.TextColumn(width=75),
       "_index": st.column_config.NumberColumn(width=34)}


def table_height(n: int, cap: int = 560) -> int:
    return min(ROW_H + 4 + ROW_H * n, cap)


def styled_table(view: pd.DataFrame, color_cols: list[str], extra_cfg: dict | None = None, height: int = 500, key: str = "", hide_index: bool = False):
    cfg = {k: v for k, v in NUM.items() if k in view.columns or k == "_index"}
    for c in view.columns:
        if c not in cfg and c != "주가 흐름(20일)" and pd.api.types.is_numeric_dtype(view[c]):
            cfg[c] = st.column_config.NumberColumn(format="localized", width=145)
    if "주가 흐름(20일)" in view.columns:
        cfg["주가 흐름(20일)"] = st.column_config.LineChartColumn(width=118)
    if extra_cfg:
        cfg.update(extra_cfg)
    st.dataframe(view.style.map(color_sign, subset=[c for c in color_cols if c in view.columns]),
                 column_config=cfg, width="stretch", height=height, row_height=ROW_H, key=key or None, hide_index=hide_index)


def radar_table(df: pd.DataFrame, sort_col: str, ascending: bool, by_amount: bool, main: str, title: str, key: str):
    st.markdown(f"### {title}")
    d = df.sort_values(sort_col, ascending=ascending).head(20).reset_index(drop=True)
    d.index = d.index + 1
    unit = "억원" if by_amount else "주"
    suf = "_amt" if by_amount else "_qty"
    cols = {f"foreign{suf}": f"외국인 순매수({unit})", f"inst{suf}": f"기관 순매수({unit})"}
    full = d[["name", "market", "close", "change_pct", *cols.keys(), "spark"]].rename(
        columns={"name": "종목명", "market": "시장", "close": "현재가(원)", "change_pct": "등락률(%)", "spark": "주가 흐름(20일)", **cols})
    h = table_height(len(full))
    if full.empty:
        st.info("해당하는 종목이 없습니다.")
        return
    # 핵심 표(모바일 375px에서도 가로 스크롤 없이, 긴 종목명도 안 잘리게 종목명 열을 넓게)
    if main in ("foreign", "inst"):
        core = full[["종목명", cols[f"{main}{suf}"]]].rename(columns={cols[f"{main}{suf}"]: f"순매수({unit})"})
        core_cfg = {"종목명": st.column_config.TextColumn(width=196),
                    f"순매수({unit})": st.column_config.NumberColumn(format="localized", width=118)}
        styled_table(core, list(core.columns), core_cfg, height=h, key=f"{key}_core")
    else:
        short = "억" if by_amount else "주"
        core = full[["종목명", *cols.values()]].rename(columns={cols[f"foreign{suf}"]: f"외국인({short})", cols[f"inst{suf}"]: f"기관({short})"})
        core_cfg = {"종목명": st.column_config.TextColumn(width=182),
                    f"외국인({short})": st.column_config.NumberColumn(format="localized", width=92),
                    f"기관({short})": st.column_config.NumberColumn(format="localized", width=80)}
        styled_table(core, list(core.columns), core_cfg, height=h, key=f"{key}_core", hide_index=True)
    with st.expander("더 많은 항목 보기 (등락률 · 시장 · 현재가 · 주가 흐름)"):
        styled_table(full, ["등락률(%)", *cols.values()], height=h, key=f"{key}_full")
        csv_button(full, f"{title}.csv", key)


def bar_color(vals):
    return [UP if v > 0 else DOWN for v in vals]


def chart(fig, height: int, title: str = "", date_x: bool = True):
    """공통 차트 스타일: 제목은 차트 위 글(모바일에서 줄바꿈됨), 글자 15 이상, 범례 14 이상, 축 글자 크게."""
    if title:
        st.markdown(f"##### {title}")
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=58, b=8), hovermode="x unified",
                      font=dict(size=15, color=INK), title=None,
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, font=dict(size=14), itemwidth=30),
                      hoverlabel=dict(font_size=15), plot_bgcolor="#ffffff", paper_bgcolor="#ffffff")
    fig.update_xaxes(tickfont=dict(size=14), gridcolor="#e3e6ea")
    if date_x:
        fig.update_xaxes(tickformat="%m/%d")
    fig.update_yaxes(tickfont=dict(size=14), title_font=dict(size=14), gridcolor="#e3e6ea")
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def footer(meta: dict):
    st.divider()
    if meta:
        st.caption(f"마지막 데이터 수집: {meta.get('collected_at', '-')} · 최근 거래일 {meta.get('latest_date', '-')} · "
                   f"수집 {meta.get('total', 0) - meta.get('failed', 0)}종목 (실패 {meta.get('failed', 0)}) · 출처: 네이버 증권")
    st.caption(DISCLAIMER)


def need_data_notice():
    st.info(f"아직 수집된 데이터가 없습니다. 아래 빨간 버튼을 한 번 눌러 주세요. "
            f"(코스피 {DEFAULT_KOSPI}종목 + 코스닥 {DEFAULT_KOSDAQ}종목, 약 1분 걸립니다)")
    if st.button("📥 데이터 수집 시작", type="primary", width="stretch"):
        st.session_state["do_collect"] = True
        st.rerun()


def kpi_row(items: list[tuple], key: str):
    """숫자 카드 4개(모바일은 2개씩 두 줄). items: (라벨, 값, 보조값|None)"""
    with st.container(key=f"kpi_{key}"):
        cols = st.columns(len(items))
        for col, it in zip(cols, items):
            label, value = it[0], it[1]
            delta = it[2] if len(it) > 2 else None
            kw = {"delta_color": it[3]} if len(it) > 3 else {}
            col.metric(label, value, delta, **kw)


# ---------------- 화면 1: 수급 레이더 ----------------
def page_radar(inv, uni, meta, by_amount):
    st.title("📡 외국인·기관 수급 레이더")
    guide("이 화면은 <b>외국인과 기관이 최근 어떤 종목을 많이 샀고 많이 팔았는지</b> 보여줍니다. "
          "아래 기간 버튼(1일~20일)을 누르면 며칠 치를 합산할지 바뀝니다. "
          "<b>순매수</b>는 산 금액이 판 금액보다 많다는 뜻이고, <b>쌍끌이</b>는 외국인과 기관이 함께 순매수한 종목입니다.")
    if inv is None:
        need_data_notice()
        return
    period = st.radio("기간 선택 (며칠 치를 합산할지)", list(PERIODS.keys()), horizontal=True, key="radar_period")
    days = PERIODS[period]
    s = summarize(inv, uni, days)
    today = summarize(inv, uni, 1)
    kpi_row([("외국인 순매수 합계 (최근 1일)", f"{today['foreign_amt'].sum():,.0f}억원"),
             ("기관 순매수 합계 (최근 1일)", f"{today['inst_amt'].sum():,.0f}억원"),
             ("쌍끌이 종목 수 (함께 순매수)", f"{int(((today['foreign_amt'] > 0) & (today['inst_amt'] > 0)).sum())}개"),
             ("동시 순매도 종목 수 (함께 매도)", f"{int(((today['foreign_amt'] < 0) & (today['inst_amt'] < 0)).sum())}개")], "radar")
    st.caption(f"수집 대상 {len(s)}종목 · 아래 표는 최근 {period} 누적 기준 · 금액은 순매수 수량 × 종가로 계산한 추정치(억원)")

    fcol, icol = ("foreign_amt", "inst_amt") if by_amount else ("foreign_qty", "inst_qty")
    s["both"] = s[fcol] + s[icol]
    c1, c2 = st.columns(2)
    with c1:
        radar_table(s, fcol, False, by_amount, "foreign", "🔴 외국인이 많이 산 종목 TOP 20", "csv_f")
    with c2:
        radar_table(s, icol, False, by_amount, "inst", "🟠 기관이 많이 산 종목 TOP 20", "csv_i")
    c3, c4 = st.columns(2)
    with c3:
        both = s[(s[fcol] > 0) & (s[icol] > 0)]
        radar_table(both, "both", False, by_amount, "both", f"🔥 쌍끌이(외국인+기관 함께 매수) TOP 20 · {len(both)}종목", "csv_b")
    with c4:
        sell = s[(s[fcol] < 0) & (s[icol] < 0)]
        radar_table(sell, "both", True, by_amount, "both", f"🧊 동시 순매도(함께 매도) TOP 20 · {len(sell)}종목", "csv_s")
    footer(meta)


# ---------------- 화면 2: 연속 순매수 스캐너 ----------------
def page_scanner(inv, uni, meta):
    st.title("🔍 연속 순매수 스캐너")
    guide("이 화면은 <b>외국인이나 기관이 며칠째 계속 사고 있는 종목</b>을 찾아 줍니다. "
          "아래에서 조건과 며칠 이상인지(N일)를 고르면 표가 바로 바뀝니다. "
          "금액·시장 조건을 바꾸려면 <b>'자세한 설정'</b>을 누르세요.")
    if inv is None:
        need_data_notice()
        return
    t = scan_table(inv, uni)
    with st.container(border=True):
        a, b = st.columns([1.6, 1])
        cond = a.selectbox("어떤 조건으로 찾을까요?", ["외국인이 N일 연속 순매수", "기관이 N일 연속 순매수", "외국인과 기관 모두 N일 연속 순매수"])
        n = b.number_input("N일 이상 (며칠째인지)", 1, 20, 3)
        with st.expander("자세한 설정 (최소 금액 · 시장 · 보유비율)"):
            c, d, e = st.columns([1, 1.2, 1])
            min_amt = c.number_input("최소 누적 순매수 금액(억원)", 0, 100000, 10, step=10)
            mkts = d.multiselect("시장", ["KOSPI", "KOSDAQ"], default=["KOSPI", "KOSDAQ"])
            ratio_up = e.checkbox("외국인 보유비율이 오르는 종목만", value=False)
    m = t["market"].isin(mkts)
    if cond.startswith("외국인이"):
        m &= (t["f_streak"] >= n) & (t["f_cum"] >= min_amt)
        sort_cols = ["f_streak", "f_cum"]
    elif cond.startswith("기관"):
        m &= (t["i_streak"] >= n) & (t["i_cum"] >= min_amt)
        sort_cols = ["i_streak", "i_cum"]
    else:
        m &= (t["both_streak"] >= n) & ((t["f_cum"] + t["i_cum"]) >= min_amt)
        sort_cols = ["both_streak", "f_cum"]
    if ratio_up:
        m &= t["ratio_chg"] > 0
    r = t[m].sort_values(sort_cols, ascending=False).reset_index(drop=True)

    def badges(row):
        out = []
        if row["f_streak"] >= 3:
            out.append(f"외국인 {row['f_streak']}일 연속")
        if row["i_streak"] >= 3:
            out.append(f"기관 {row['i_streak']}일 연속")
        if row["both_streak"] >= 2:
            out.append(f"쌍끌이 {row['both_streak']}일")
        if row["ratio_chg"] > 0:
            out.append("보유비율 상승")
        return " · ".join(out)

    st.markdown(f"### 조건에 맞는 종목: {len(r)}개")
    if r.empty:
        st.warning("조건에 맞는 종목이 없습니다. N일 숫자를 줄이거나 '자세한 설정'에서 최소 금액을 낮춰 보세요.")
    else:
        r["신호"] = r.apply(badges, axis=1)
        r.index = r.index + 1
        full = r[["name", "market", "close", "change_pct", "f_streak", "i_streak", "both_streak",
                  "f_cum", "i_cum", "ratio", "ratio_chg", "신호"]].rename(columns={
            "name": "종목명", "market": "시장", "close": "현재가(원)", "change_pct": "등락률(%)",
            "f_streak": "외국인 연속매수(일)", "i_streak": "기관 연속매수(일)", "both_streak": "쌍끌이 연속(일)",
            "f_cum": "외국인 순매수 누적(억원)", "i_cum": "기관 순매수 누적(억원)", "ratio": "외국인 보유비율(%)", "ratio_chg": "보유비율 변화(5일, %p)"})
        for cc in ["외국인 순매수 누적(억원)", "기관 순매수 누적(억원)", "보유비율 변화(5일, %p)"]:
            full[cc] = full[cc].round(1)
        color_cols = ["등락률(%)", "외국인 순매수 누적(억원)", "기관 순매수 누적(억원)", "보유비율 변화(5일, %p)"]
        cfg = {"신호": st.column_config.TextColumn(width="large"),
               "외국인 연속매수(일)": st.column_config.NumberColumn(format="%d일", width=120),
               "기관 연속매수(일)": st.column_config.NumberColumn(format="%d일", width=120),
               "쌍끌이 연속(일)": st.column_config.NumberColumn(format="%d일", width=110),
               "외국인 순매수 누적(억원)": st.column_config.NumberColumn(format="localized", width=185),
               "기관 순매수 누적(억원)": st.column_config.NumberColumn(format="localized", width=175)}
        h = table_height(len(full), 600)
        if cond.startswith("외국인이"):
            core = full[["종목명", "외국인 연속매수(일)", "외국인 순매수 누적(억원)"]].rename(columns={"외국인 연속매수(일)": "연속(일)", "외국인 순매수 누적(억원)": "누적(억원)"})
            st.caption("외국인 기준 · 연속(일)=며칠째 계속 샀는지 · 누적(억원)=그 기간 동안 산 금액")
        elif cond.startswith("기관"):
            core = full[["종목명", "기관 연속매수(일)", "기관 순매수 누적(억원)"]].rename(columns={"기관 연속매수(일)": "연속(일)", "기관 순매수 누적(억원)": "누적(억원)"})
            st.caption("기관 기준 · 연속(일)=며칠째 계속 샀는지 · 누적(억원)=그 기간 동안 산 금액")
        else:
            core = full[["종목명", "쌍끌이 연속(일)", "외국인 순매수 누적(억원)"]].rename(columns={"쌍끌이 연속(일)": "연속(일)", "외국인 순매수 누적(억원)": "누적(억원)"})
            st.caption("외국인+기관 기준 · 연속(일)=둘이 함께 며칠째 샀는지 · 누적(억원)=외국인이 그 기간 동안 산 금액")
        core_cfg = {"종목명": st.column_config.TextColumn(width=178),
                    "연속(일)": st.column_config.NumberColumn(format="%d일", width=84),
                    "누적(억원)": st.column_config.NumberColumn(format="localized", width=92)}
        styled_table(core, ["누적(억원)"], core_cfg, height=h, key="scan_core", hide_index=True)
        with st.expander("더 많은 항목 보기 (신호 · 시장 · 현재가 · 등락률 · 기관 누적 · 보유비율)"):
            styled_table(full, color_cols, cfg, height=h, key="scan_full")
            csv_button(full, "연속순매수_스캐너.csv", "csv_scan")
    footer(meta)


# ---------------- 화면 3: 종목 상세 ----------------
def page_detail(meta):
    st.title("📈 종목 상세 수급")
    guide("이 화면은 <b>한 종목의 외국인·기관 매매 흐름</b>을 자세히 보여줍니다. "
          "검색창에 종목 이름(예: 삼성전자)이나 종목코드를 넣고 <b>빨간 '검색' 버튼</b>을 누른 뒤, 아래 목록에서 종목을 고르세요.")
    st.session_state.setdefault("detail_kw", "삼성전자")
    with st.form("search_form", border=False):
        a, b = st.columns([3, 1])
        typed = a.text_input("종목 이름 또는 코드", value=st.session_state["detail_kw"], placeholder="예) 삼성전자, 005930")
        if b.form_submit_button("🔍 검색", type="primary", width="stretch"):
            st.session_state["detail_kw"] = typed.strip()
    kw = st.session_state["detail_kw"]
    cands = search(kw) if kw else []
    if not cands:
        st.warning("검색 결과가 없습니다. 종목 이름을 다시 확인해 주세요.")
        footer(meta)
        return
    labels = [f"{c['name']} ({c['code']}, {c['market']})" for c in cands]
    pick = st.selectbox("종목 선택 (여러 개가 나오면 여기서 고르세요)", labels, key="detail_pick")
    code = cands[labels.index(pick)]["code"]
    name = cands[labels.index(pick)]["name"]
    basic = stock_basic(code)
    df = stock_trend(code)
    if df.empty:
        st.error("수급 데이터를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.")
        footer(meta)
        return
    chg = nd._num(basic.get("fluctuationsRatio"))
    kpi_row([(f"{name} 현재가", f"{nd._num(basic.get('closePrice')):,.0f}원", f"{chg:+.2f}%"),
             ("외국인 순매수 (최근 거래일)", f"{df['foreign_value'].iloc[-1] / EOK:,.0f}억원", f"20일 {df['foreign_value'].tail(20).sum() / EOK:,.0f}억", "off"),
             ("기관 순매수 (최근 거래일)", f"{df['inst_value'].iloc[-1] / EOK:,.0f}억원", f"20일 {df['inst_value'].tail(20).sum() / EOK:,.0f}억", "off"),
             ("외국인 보유비율 (지분율)", f"{df['foreign_ratio'].iloc[-1]:.2f}%", f"60일 전보다 {df['foreign_ratio'].iloc[-1] - df['foreign_ratio'].iloc[0]:+.2f}%p")], "detail")

    x = df.index
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_bar(x=x, y=df["foreign_value"] / EOK, name="외국인", marker_color=UP, opacity=0.9)
    fig.add_bar(x=x, y=df["inst_value"] / EOK, name="기관", marker_color=INST, opacity=0.9)
    fig.add_bar(x=x, y=df["indiv"] * df["close"] / EOK, name="개인", marker_color=GRAY, opacity=0.6)
    fig.add_scatter(x=x, y=df["close"], name="주가", line=dict(color=INK, width=3), secondary_y=True)
    fig.update_layout(barmode="group")
    fig.update_yaxes(title_text="억원", secondary_y=False, tickformat=",.0f")
    fig.update_yaxes(title_text="주가(원)", secondary_y=True, showgrid=False, tickformat=",.0f")
    chart(fig, 430, "하루하루 누가 얼마나 샀나 (억원, 추정) · 검은 선은 주가")

    a, b = st.columns(2)
    with a:
        fig2 = go.Figure()
        fig2.add_scatter(x=x, y=(df["foreign_value"].cumsum() / EOK), name="외국인 누적", line=dict(color=UP, width=3))
        fig2.add_scatter(x=x, y=(df["inst_value"].cumsum() / EOK), name="기관 누적", line=dict(color=INST, width=3))
        fig2.add_scatter(x=x, y=((df["indiv"] * df["close"]).cumsum() / EOK), name="개인 누적", line=dict(color=GRAY, width=2.5, dash="dot"))
        fig2.add_hline(y=0, line_color="#9e9e9e", line_width=1.5)
        fig2.update_layout(yaxis=dict(tickformat=",.0f"))
        chart(fig2, 380, "60일 동안 쌓인 순매수 금액(억원)")
    with b:
        fig3 = make_subplots(specs=[[{"secondary_y": True}]])
        fig3.add_scatter(x=x, y=df["foreign_ratio"], name="보유비율(%)", line=dict(color=GREEN, width=3), fill="tozeroy", fillcolor="rgba(46,125,50,.10)")
        fig3.add_scatter(x=x, y=df["close"], name="주가", line=dict(color=INK, width=2.5, dash="dot"), secondary_y=True)
        lo, hi = df["foreign_ratio"].min(), df["foreign_ratio"].max()
        fig3.update_yaxes(range=[lo - (hi - lo) * 0.5 - 0.01, hi + (hi - lo) * 0.3 + 0.01], secondary_y=False)
        fig3.update_yaxes(tickformat=",.0f", secondary_y=True)
        chart(fig3, 380, "외국인 보유비율(지분율) 변화")

    st.markdown("### 최근 20거래일 매매 내역")
    t20 = df.tail(20).sort_index(ascending=False).copy()
    full = pd.DataFrame({
        "날짜": t20.index.strftime("%m/%d"), "종가(원)": t20["close"].values,
        "외국인 순매수(억원)": (t20["foreign_value"] / EOK).round(1).values, "기관 순매수(억원)": (t20["inst_value"] / EOK).round(1).values,
        "외국인(주)": t20["foreign"].values, "기관(주)": t20["inst"].values, "개인(주)": t20["indiv"].values,
        "외국인 보유비율(%)": t20["foreign_ratio"].values, "거래량(주)": t20["volume"].values,
    })
    color_cols = ["외국인(주)", "기관(주)", "개인(주)", "외국인 순매수(억원)", "기관 순매수(억원)"]
    cfg = {"종가(원)": st.column_config.NumberColumn(format="localized", width=92), "날짜": st.column_config.TextColumn(width=62),
           "외국인 보유비율(%)": st.column_config.NumberColumn(format="%.2f")}
    core = full[["날짜", "종가(원)", "외국인 순매수(억원)", "기관 순매수(억원)"]].rename(columns={"외국인 순매수(억원)": "외국인(억원)", "기관 순매수(억원)": "기관(억원)"})
    core_cfg = {**cfg, "외국인(억원)": st.column_config.NumberColumn(format="localized", width=98), "기관(억원)": st.column_config.NumberColumn(format="localized", width=98)}
    st.caption("외국인(억원)·기관(억원)은 그날의 순매수 금액입니다. 빨강은 샀다는 뜻, 파랑은 팔았다는 뜻입니다.")
    styled_table(core.reset_index(drop=True), ["외국인(억원)", "기관(억원)"], core_cfg, height=table_height(20, 460), key="det_core", hide_index=True)
    with st.expander("더 많은 항목 보기 (주식 수 · 개인 · 보유비율 · 거래량)"):
        styled_table(full.reset_index(drop=True), color_cols, cfg, height=table_height(20, 460), key="det_full", hide_index=True)
        csv_button(full, f"{name}_수급_60일.csv", "csv_detail")

    st.markdown(f"### 📰 {name} 최근 뉴스")
    news = stock_news(code)
    if not news:
        st.caption("뉴스를 불러오지 못했습니다.")
    for n in news[:10]:
        dt = n["datetime"]
        dts = f"{dt[4:6]}/{dt[6:8]} {dt[8:10]}:{dt[10:12]}" if len(dt) >= 12 else dt
        st.markdown(f"<div class='news'>• <a href='{n['url']}' target='_blank'>{n['title']}</a> <span>· {n['press']} · {dts}</span></div>", unsafe_allow_html=True)
    footer(meta)


# ---------------- 화면 4: 시장 전체 흐름 ----------------
def page_market(inv, uni, meta):
    st.title("🌐 시장 전체 수급 흐름")
    guide("이 화면은 <b>코스피·코스닥 지수</b>와 <b>시장 전체의 외국인·기관 돈 흐름</b>을 보여줍니다. "
          "아래로 내리면 어느 업종(산업 분야)을 외국인이 많이 샀는지 나옵니다.")
    a, b = st.columns(2)
    for col, idx in ((a, "KOSPI"), (b, "KOSDAQ")):
        d = index_daily(idx)
        with col:
            if d.empty:
                st.warning(f"{idx} 지수를 불러오지 못했습니다.")
                continue
            chg = (d["close"].iloc[-1] / d["close"].iloc[-2] - 1) * 100 if len(d) > 1 else 0
            st.metric(f"{'코스피' if idx == 'KOSPI' else '코스닥'} 지수 ({d.index[-1]:%m/%d})", f"{d['close'].iloc[-1]:,.2f}", f"{chg:+.2f}%")
            fig = go.Figure(go.Candlestick(x=d.index, open=d["open"], high=d["high"], low=d["low"], close=d["close"],
                                           increasing_line_color=UP, decreasing_line_color=DOWN, name=idx, line=dict(width=2)))
            fig.update_layout(xaxis_rangeslider_visible=False, showlegend=False, yaxis=dict(tickformat=",.0f"))
            chart(fig, 360, f"{'코스피' if idx == 'KOSPI' else '코스닥'} 최근 60거래일 (빨강 오름 · 파랑 내림)")

    if inv is None:
        need_data_notice()
        footer(meta)
        return
    st.markdown("### 🌡️ 시장 수급 체온계 — 수집 종목 전체를 합한 하루 순매수(억원)")
    dt = daily_total(inv)
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_bar(x=dt.index, y=dt["foreign_value"], name="외국인", marker_color=UP, opacity=0.9)
    fig.add_bar(x=dt.index, y=dt["inst_value"], name="기관", marker_color=INST, opacity=0.9)
    fig.add_scatter(x=dt.index, y=dt["both_buy"], name="쌍끌이 종목수", line=dict(color=GREEN, width=3), marker=dict(size=8), mode="lines+markers", secondary_y=True)
    fig.add_scatter(x=dt.index, y=-dt["both_sell"], name="동시매도 종목수(−)", line=dict(color=DOWN, width=3, dash="dot"), secondary_y=True)
    fig.update_layout(barmode="group")
    fig.update_yaxes(title_text="억원", secondary_y=False, tickformat=",.0f")
    fig.update_yaxes(title_text="종목 수", secondary_y=True, showgrid=False, tickformat=".0f")
    chart(fig, 400)

    kpi_row([("외국인 20일 합계", f"{dt['foreign_value'].sum():,.0f}억원"),
             ("기관 20일 합계", f"{dt['inst_value'].sum():,.0f}억원"),
             ("외국인 5일 합계", f"{dt['foreign_value'].tail(5).sum():,.0f}억원"),
             ("기관 5일 합계", f"{dt['inst_value'].tail(5).sum():,.0f}억원")], "market")

    st.markdown("### 🏭 외국인이 많이 산 업종")
    period = st.radio("기간 선택 (며칠 치를 합산할지)", list(PERIODS.keys()), horizontal=True, index=2, key="mkt_period")
    with st.spinner("업종 정보를 불러오는 중… (처음 한 번만 약 1분)"):
        imap = industry_map()
    s = summarize(inv, uni, PERIODS[period]).merge(imap, on="code", how="left")
    s["industry"] = s["industry"].fillna("기타")
    ind = s.groupby("industry").agg(외국인=("foreign_amt", "sum"), 기관=("inst_amt", "sum"), 종목수=("code", "count")).sort_values("외국인", ascending=False)
    top, bot = ind.head(15), ind.tail(10).sort_values("외국인")
    c1, c2 = st.columns([1.3, 1])
    with c1:
        fig = go.Figure()
        fig.add_bar(y=top.index[::-1], x=top["외국인"][::-1], orientation="h", name="외국인", marker_color=bar_color(top["외국인"][::-1]))
        fig.add_bar(y=top.index[::-1], x=top["기관"][::-1], orientation="h", name="기관", marker_color=INST, opacity=0.75)
        fig.update_layout(barmode="group", xaxis=dict(tickformat=",.0f"))
        chart(fig, 520, f"업종별 순매수 상위 15개 ({period} 누적, 억원)", date_x=False)
    with c2:
        view = ind.reset_index().rename(columns={"industry": "업종", "외국인": "외국인(억원)", "기관": "기관(억원)", "종목수": "종목 수"})
        view[["외국인(억원)", "기관(억원)"]] = view[["외국인(억원)", "기관(억원)"]].round(1)
        view.index = view.index + 1
        st.caption("업종별 순매수 금액(억원). 빨강은 샀다는 뜻, 파랑은 팔았다는 뜻입니다.")
        styled_table(view[["업종", "외국인(억원)", "기관(억원)"]].rename(columns={"외국인(억원)": "외국인(억)", "기관(억원)": "기관(억)"}), ["외국인(억)", "기관(억)"],
                     {"업종": st.column_config.TextColumn(width=182), "외국인(억)": st.column_config.NumberColumn(format="localized", width=92),
                      "기관(억)": st.column_config.NumberColumn(format="localized", width=80)}, height=520, key="ind_tbl", hide_index=True)
        csv_button(view, f"업종별_수급_{period}.csv", "csv_ind")
    st.caption("외국인이 많이 판 업종: " + ", ".join(f"{k} {v:,.0f}억원" for k, v in bot["외국인"].items()))
    footer(meta)


# ---------------- 메인 ----------------
def _sync(src: str, dst: str):
    v = st.session_state.get(src)
    if v in PAGES:
        st.session_state[dst] = v
    else:
        st.session_state[src] = st.session_state.get(dst, PAGES[0])


def main():
    st.session_state.setdefault("page_side", PAGES[0])
    st.session_state.setdefault("page_top", PAGES[0])
    with st.sidebar:
        st.markdown("## 📡 수급 레이더")
        st.radio("화면 선택", PAGES, key="page_side", on_change=_sync, args=("page_side", "page_top"))
        st.divider()
        refresh = st.button("🔄 최신 데이터 받기", width="stretch", type="primary")
        inv, uni, meta = get_data()
        if meta:
            st.caption(f"마지막 수집: {meta.get('collected_at')}\n\n종목 {meta.get('total', 0) - meta.get('failed', 0)}개 (코스피 {meta.get('n_kospi')} · 코스닥 {meta.get('n_kosdaq')})")
            if meta.get("latest_date", "")[:10] != datetime.now().strftime("%Y-%m-%d") and datetime.now().hour >= 18:
                st.warning("오늘 장 마감 데이터가 아직 반영되지 않았습니다. 위 버튼을 눌러 최신 데이터를 받으세요.", icon="⚠️")
        else:
            st.caption("아직 받은 데이터가 없습니다.")
        with st.expander("자세한 설정"):
            n_kospi = st.number_input("코스피 시가총액 상위 몇 종목", 10, 1000, DEFAULT_KOSPI, step=10)
            n_kosdaq = st.number_input("코스닥 시가총액 상위 몇 종목", 10, 1000, DEFAULT_KOSDAQ, step=10)
            by_amount = st.toggle("금액(억원)으로 보기 (끄면 주식 수)", value=True)
        st.divider()
        st.caption("출처: 네이버 증권 공개 데이터 · 무료 · 금액은 순매수 수량 × 종가 추정치")

    st.segmented_control("화면 선택", PAGES, key="page_top", on_change=_sync, args=("page_top", "page_side"), label_visibility="collapsed")
    page = st.session_state.get("page_side", PAGES[0])

    if refresh or st.session_state.pop("do_collect", False):
        with st.spinner("종목 목록을 불러오는 중…"):
            universe = load_universe(int(n_kospi), int(n_kosdaq))
        if universe.empty:
            st.error("종목 목록을 가져오지 못했습니다. 인터넷 연결을 확인해 주세요.")
        else:
            collect(universe)
            st.cache_data.clear()
            time.sleep(1)
            st.rerun()

    if inv is not None and uni is not None and uni.empty:
        uni = load_universe(int(n_kospi), int(n_kosdaq))

    if page == PAGES[0]:
        page_radar(inv, uni, meta, by_amount)
    elif page == PAGES[1]:
        page_scanner(inv, uni, meta)
    elif page == PAGES[2]:
        page_detail(meta)
    else:
        page_market(inv, uni, meta)


main()
