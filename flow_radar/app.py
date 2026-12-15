"""외국인·기관 수급 레이더 (Streamlit). 네이버 증권 공개 데이터 기반, 무료."""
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
UP, DOWN, GRAY, INST = "#e03131", "#1c7ed6", "#868e96", "#f59f00"
EOK = 1e8
DISCLAIMER = "본 자료는 투자 참고용이며 특정 종목의 매수·매도 권유가 아닙니다. 투자 판단과 책임은 투자자 본인에게 있습니다."
PERIODS = {"1일": 1, "3일": 3, "5일": 5, "10일": 10, "20일": 20}
PAGES = ["📡 수급 레이더", "🔍 연속 순매수", "📈 종목 상세", "🌐 시장 흐름"]
DEFAULT_KOSPI, DEFAULT_KOSDAQ = 200, 100

st.set_page_config(page_title="외국인·기관 수급 레이더", page_icon="📡", layout="wide", initial_sidebar_state="auto")

st.markdown(
    """<style>
    .block-container{padding-top:3.6rem;padding-bottom:2rem}
    div[data-testid="stMetricValue"]{font-size:1.45rem}
    div[data-testid="stMetricLabel"]{font-size:.8rem}
    h1{font-size:1.7rem !important}
    @media (max-width:640px){
      h1{font-size:1.3rem !important}
      div[data-testid="stMetricValue"]{font-size:1.2rem}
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
def color_sign(v):
    try:
        if v > 0:
            return f"color:{UP};font-weight:600"
        if v < 0:
            return f"color:{DOWN};font-weight:600"
    except TypeError:
        pass
    return ""


def csv_button(df: pd.DataFrame, name: str, key: str):
    out = df.drop(columns=["spark"], errors="ignore")
    st.download_button("⬇ CSV 다운로드", out.to_csv(index=False).encode("utf-8-sig"), file_name=name, mime="text/csv", key=key)


NUM = {"현재가": st.column_config.NumberColumn(format="localized", width=80),
       "등락률(%)": st.column_config.NumberColumn(format="%.2f", width=68),
       "종목명": st.column_config.TextColumn(width=105), "시장": st.column_config.TextColumn(width=62)}


def styled_table(view: pd.DataFrame, color_cols: list[str], extra_cfg: dict | None = None, height: int = 500, key: str = ""):
    cfg = {k: v for k, v in NUM.items() if k in view.columns}
    for c in view.columns:
        if c not in cfg and c != "주가(20일)" and pd.api.types.is_numeric_dtype(view[c]):
            cfg[c] = st.column_config.NumberColumn(format="localized", width=95)
    if "주가(20일)" in view.columns:
        cfg["주가(20일)"] = st.column_config.LineChartColumn(width=85)
    if extra_cfg:
        cfg.update(extra_cfg)
    st.dataframe(view.style.map(color_sign, subset=[c for c in color_cols if c in view.columns]),
                 column_config=cfg, width="stretch", height=height, key=key or None)


def radar_table(df: pd.DataFrame, sort_col: str, ascending: bool, by_amount: bool, main: str, title: str, key: str):
    st.markdown(f"#### {title}")
    d = df.sort_values(sort_col, ascending=ascending).head(20).reset_index(drop=True)
    d.index = d.index + 1
    unit = "억" if by_amount else "주"
    suf = "_amt" if by_amount else "_qty"
    cols = {f"foreign{suf}": f"외국인({unit})", f"inst{suf}": f"기관({unit})"}
    full = d[["name", "market", "close", "change_pct", *cols.keys(), "spark"]].rename(
        columns={"name": "종목명", "market": "시장", "close": "현재가", "change_pct": "등락률(%)", "spark": "주가(20일)", **cols})
    main_col = cols[f"{main}{suf}"] if main in ("foreign", "inst") else None
    core = ["종목명", "등락률(%)"] + ([main_col] if main_col else list(cols.values())) + ["주가(20일)"]
    h = min(60 + 35 * len(full), 500)
    styled_table(full[core], ["등락률(%)", *cols.values()], height=h, key=f"{key}_core")
    with st.expander("전체 컬럼 보기 (시장·현재가·외국인·기관)"):
        styled_table(full, ["등락률(%)", *cols.values()], height=h, key=f"{key}_full")
        csv_button(full, f"{title}.csv", key)


def bar_color(vals):
    return [UP if v > 0 else DOWN for v in vals]


def chart(fig, height: int):
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=72, b=8), hovermode="x unified",
                      title=dict(y=0.98, yanchor="top", x=0, font=dict(size=14)),
                      legend=dict(orientation="h", y=1.0, yanchor="bottom", x=0, font=dict(size=11)))
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def footer(meta: dict):
    st.divider()
    if meta:
        st.caption(f"마지막 데이터 수집: {meta.get('collected_at', '-')} · 최근 거래일 {meta.get('latest_date', '-')} · "
                   f"수집 {meta.get('total', 0) - meta.get('failed', 0)}종목 (실패 {meta.get('failed', 0)}) · 출처: 네이버 증권")
    st.caption(DISCLAIMER)


def need_data_notice():
    st.info(f"아직 수집된 수급 데이터가 없습니다. 아래 버튼을 눌러 데이터를 수집하세요. (KOSPI {DEFAULT_KOSPI} + KOSDAQ {DEFAULT_KOSDAQ} 기준 약 1분)")
    if st.button("📥 데이터 수집 시작", type="primary"):
        st.session_state["do_collect"] = True
        st.rerun()


# ---------------- 화면 1: 수급 레이더 ----------------
def page_radar(inv, uni, meta, by_amount):
    st.title("📡 외국인·기관 수급 레이더")
    if inv is None:
        need_data_notice()
        return
    period = st.radio("누적 기간", list(PERIODS.keys()), horizontal=True, key="radar_period")
    days = PERIODS[period]
    s = summarize(inv, uni, days)
    today = summarize(inv, uni, 1)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("외국인 순매수 합산(1일)", f"{today['foreign_amt'].sum():,.0f}억")
    k2.metric("기관 순매수 합산(1일)", f"{today['inst_amt'].sum():,.0f}억")
    k3.metric("쌍끌이 종목(1일)", f"{int(((today['foreign_amt'] > 0) & (today['inst_amt'] > 0)).sum())}개")
    k4.metric("동시 순매도 종목(1일)", f"{int(((today['foreign_amt'] < 0) & (today['inst_amt'] < 0)).sum())}개")
    st.caption(f"수집 대상 {len(s)}종목 · 기준: 최근 {period} 누적 · 금액은 순매수 수량 × 종가 추정치(억원)")

    fcol, icol = ("foreign_amt", "inst_amt") if by_amount else ("foreign_qty", "inst_qty")
    s["both"] = s[fcol] + s[icol]
    c1, c2 = st.columns(2)
    with c1:
        radar_table(s, fcol, False, by_amount, "foreign", "🔴 외국인 순매수 TOP 20", "csv_f")
    with c2:
        radar_table(s, icol, False, by_amount, "inst", "🔴 기관 순매수 TOP 20", "csv_i")
    c3, c4 = st.columns(2)
    with c3:
        both = s[(s[fcol] > 0) & (s[icol] > 0)]
        radar_table(both, "both", False, by_amount, "both", f"🔥 쌍끌이 TOP 20 · {len(both)}종목", "csv_b")
    with c4:
        sell = s[(s[fcol] < 0) & (s[icol] < 0)]
        radar_table(sell, "both", True, by_amount, "both", f"🧊 동시 순매도 TOP 20 · {len(sell)}종목", "csv_s")
    footer(meta)


# ---------------- 화면 2: 연속 순매수 스캐너 ----------------
def page_scanner(inv, uni, meta):
    st.title("🔍 연속 순매수 스캐너")
    if inv is None:
        need_data_notice()
        return
    t = scan_table(inv, uni)
    with st.container(border=True):
        a, b = st.columns([1.4, 1])
        cond = a.selectbox("조건", ["외국인 N일 연속 순매수", "기관 N일 연속 순매수", "외국인+기관 모두 N일 연속"])
        n = b.number_input("N일 이상", 1, 20, 3)
        c, d, e = st.columns([1, 1.2, 1])
        min_amt = c.number_input("최소 누적금액(억)", 0, 100000, 10, step=10)
        mkts = d.multiselect("시장", ["KOSPI", "KOSDAQ"], default=["KOSPI", "KOSDAQ"])
        ratio_up = e.checkbox("외인 보유비율 상승 중", value=False)
    m = t["market"].isin(mkts)
    if cond.startswith("외국인"):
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
            out.append(f"외인 {row['f_streak']}일 연속")
        if row["i_streak"] >= 3:
            out.append(f"기관 {row['i_streak']}일 연속")
        if row["both_streak"] >= 2:
            out.append(f"쌍끌이 {row['both_streak']}일")
        if row["ratio_chg"] > 0:
            out.append("보유비율↑")
        return " · ".join(out)

    st.markdown(f"**조건 만족 종목: {len(r)}개**")
    if r.empty:
        st.warning("조건을 만족하는 종목이 없습니다. N일 또는 최소 금액을 낮춰 보세요.")
    else:
        r["신호"] = r.apply(badges, axis=1)
        r.index = r.index + 1
        full = r[["name", "market", "close", "change_pct", "f_streak", "i_streak", "both_streak",
                  "f_cum", "i_cum", "ratio", "ratio_chg", "신호"]].rename(columns={
            "name": "종목명", "market": "시장", "close": "현재가", "change_pct": "등락률(%)",
            "f_streak": "외인 연속(일)", "i_streak": "기관 연속(일)", "both_streak": "쌍끌이 연속(일)",
            "f_cum": "외인 누적(억)", "i_cum": "기관 누적(억)", "ratio": "외인보유비율(%)", "ratio_chg": "비율변화(5일,%p)"})
        for cc in ["외인 누적(억)", "기관 누적(억)", "비율변화(5일,%p)"]:
            full[cc] = full[cc].round(2)
        color_cols = ["등락률(%)", "외인 누적(억)", "기관 누적(억)", "비율변화(5일,%p)"]
        cfg = {"신호": st.column_config.TextColumn(width="large"),
               "외인 연속(일)": st.column_config.NumberColumn(format="%d", width=70),
               "기관 연속(일)": st.column_config.NumberColumn(format="%d", width=70),
               "쌍끌이 연속(일)": st.column_config.NumberColumn(format="%d", width=70)}
        h = min(60 + 35 * len(full), 600)
        styled_table(full[["종목명", "등락률(%)", "외인 연속(일)", "기관 연속(일)", "외인 누적(억)", "기관 누적(억)", "신호"]],
                     color_cols, cfg, height=h, key="scan_core")
        with st.expander("전체 컬럼 보기 (시장·현재가·쌍끌이 연속·보유비율)"):
            styled_table(full, color_cols, cfg, height=h, key="scan_full")
            csv_button(full, "연속순매수_스캐너.csv", "csv_scan")
    footer(meta)


# ---------------- 화면 3: 종목 상세 ----------------
def page_detail(meta):
    st.title("📈 종목 상세 수급")
    kw = st.text_input("종목명 또는 코드 검색", value="삼성전자", placeholder="예) 삼성전자, 005930")
    cands = search(kw.strip()) if kw.strip() else []
    if not cands:
        st.warning("검색 결과가 없습니다.")
        footer(meta)
        return
    labels = [f"{c['name']} ({c['code']}, {c['market']})" for c in cands]
    pick = st.selectbox("종목 선택", labels, key="detail_pick")
    code = cands[labels.index(pick)]["code"]
    name = cands[labels.index(pick)]["name"]
    basic = stock_basic(code)
    df = stock_trend(code)
    if df.empty:
        st.error("수급 데이터를 가져오지 못했습니다.")
        footer(meta)
        return
    chg = nd._num(basic.get("fluctuationsRatio"))
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(f"{name} 현재가", f"{nd._num(basic.get('closePrice')):,.0f}원", f"{chg:+.2f}%")
    c2.metric("외국인 순매수(최근일)", f"{df['foreign_value'].iloc[-1] / EOK:,.1f}억", f"20일 누적 {df['foreign_value'].tail(20).sum() / EOK:,.0f}억", delta_color="off")
    c3.metric("기관 순매수(최근일)", f"{df['inst_value'].iloc[-1] / EOK:,.1f}억", f"20일 누적 {df['inst_value'].tail(20).sum() / EOK:,.0f}억", delta_color="off")
    c4.metric("외인 보유비율", f"{df['foreign_ratio'].iloc[-1]:.2f}%", f"{df['foreign_ratio'].iloc[-1] - df['foreign_ratio'].iloc[0]:+.2f}%p (60일)")

    x = df.index
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_bar(x=x, y=df["foreign_value"] / EOK, name="외국인", marker_color=UP, opacity=0.85)
    fig.add_bar(x=x, y=df["inst_value"] / EOK, name="기관", marker_color=INST, opacity=0.85)
    fig.add_bar(x=x, y=df["indiv"] * df["close"] / EOK, name="개인", marker_color=GRAY, opacity=0.6)
    fig.add_scatter(x=x, y=df["close"], name="종가", line=dict(color="#212529", width=2), secondary_y=True)
    fig.update_layout(barmode="group", title="일별 투자자 순매수 금액(억원, 추정) · 종가")
    fig.update_yaxes(title_text="억원", secondary_y=False)
    fig.update_yaxes(title_text="종가(원)", secondary_y=True, showgrid=False)
    chart(fig, 420)

    a, b = st.columns(2)
    with a:
        fig2 = go.Figure()
        fig2.add_scatter(x=x, y=(df["foreign_value"].cumsum() / EOK), name="외국인 누적", line=dict(color=UP, width=2))
        fig2.add_scatter(x=x, y=(df["inst_value"].cumsum() / EOK), name="기관 누적", line=dict(color=INST, width=2))
        fig2.add_scatter(x=x, y=((df["indiv"] * df["close"]).cumsum() / EOK), name="개인 누적", line=dict(color=GRAY, width=1.5, dash="dot"))
        fig2.add_hline(y=0, line_color="#adb5bd", line_width=1)
        fig2.update_layout(title="누적 순매수 금액(억원, 60일)")
        chart(fig2, 350)
    with b:
        fig3 = make_subplots(specs=[[{"secondary_y": True}]])
        fig3.add_scatter(x=x, y=df["foreign_ratio"], name="외인 보유비율(%)", line=dict(color="#2b8a3e", width=2), fill="tozeroy", fillcolor="rgba(43,138,62,.08)")
        fig3.add_scatter(x=x, y=df["close"], name="종가", line=dict(color="#212529", width=1, dash="dot"), secondary_y=True)
        lo, hi = df["foreign_ratio"].min(), df["foreign_ratio"].max()
        fig3.update_yaxes(range=[lo - (hi - lo) * 0.5 - 0.01, hi + (hi - lo) * 0.3 + 0.01], secondary_y=False)
        fig3.update_layout(title="외국인 보유비율 추이(%)")
        chart(fig3, 350)

    st.markdown("#### 최근 20거래일 수급")
    t20 = df.tail(20).sort_index(ascending=False).copy()
    full = pd.DataFrame({
        "날짜": t20.index.strftime("%m/%d"), "종가": t20["close"].values,
        "외국인(억)": (t20["foreign_value"] / EOK).round(1).values, "기관(억)": (t20["inst_value"] / EOK).round(1).values,
        "외국인(주)": t20["foreign"].values, "기관(주)": t20["inst"].values, "개인(주)": t20["indiv"].values,
        "외인보유비율(%)": t20["foreign_ratio"].values, "거래량": t20["volume"].values,
    })
    color_cols = ["외국인(주)", "기관(주)", "개인(주)", "외국인(억)", "기관(억)"]
    cfg = {"종가": st.column_config.NumberColumn(format="localized", width=80), "날짜": st.column_config.TextColumn(width=60),
           "외인보유비율(%)": st.column_config.NumberColumn(format="%.2f")}
    styled_table(full[["날짜", "종가", "외국인(억)", "기관(억)"]].reset_index(drop=True), color_cols, cfg, height=420, key="det_core")
    with st.expander("전체 컬럼 보기 (수량·개인·보유비율·거래량)"):
        styled_table(full.reset_index(drop=True), color_cols, cfg, height=420, key="det_full")
        csv_button(full, f"{name}_수급_60일.csv", "csv_detail")

    st.markdown(f"#### 📰 {name} 최근 뉴스")
    news = stock_news(code)
    if not news:
        st.caption("뉴스를 불러오지 못했습니다.")
    for n in news[:10]:
        dt = n["datetime"]
        dts = f"{dt[4:6]}/{dt[6:8]} {dt[8:10]}:{dt[10:12]}" if len(dt) >= 12 else dt
        st.markdown(f"- [{n['title']}]({n['url']}) <span style='color:{GRAY};font-size:.82rem'>· {n['press']} · {dts}</span>", unsafe_allow_html=True)
    footer(meta)


# ---------------- 화면 4: 시장 전체 흐름 ----------------
def page_market(inv, uni, meta):
    st.title("🌐 시장 전체 수급 흐름")
    a, b = st.columns(2)
    for col, idx in ((a, "KOSPI"), (b, "KOSDAQ")):
        d = index_daily(idx)
        with col:
            if d.empty:
                st.warning(f"{idx} 지수를 불러오지 못했습니다.")
                continue
            chg = (d["close"].iloc[-1] / d["close"].iloc[-2] - 1) * 100 if len(d) > 1 else 0
            st.metric(f"{idx} ({d.index[-1]:%m/%d})", f"{d['close'].iloc[-1]:,.2f}", f"{chg:+.2f}%")
            fig = go.Figure(go.Candlestick(x=d.index, open=d["open"], high=d["high"], low=d["low"], close=d["close"],
                                           increasing_line_color=UP, decreasing_line_color=DOWN, name=idx))
            fig.update_layout(xaxis_rangeslider_visible=False, title=f"{idx} 60거래일", showlegend=False)
            chart(fig, 350)

    if inv is None:
        need_data_notice()
        footer(meta)
        return
    st.markdown("#### 🌡️ 시장 수급 체온계 — 수집 종목 합산 일별 순매수(억원)")
    dt = daily_total(inv)
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_bar(x=dt.index, y=dt["foreign_value"], name="외국인 합산", marker_color=UP, opacity=0.85)
    fig.add_bar(x=dt.index, y=dt["inst_value"], name="기관 합산", marker_color=INST, opacity=0.85)
    fig.add_scatter(x=dt.index, y=dt["both_buy"], name="쌍끌이 종목 수", line=dict(color="#2b8a3e", width=2), secondary_y=True)
    fig.add_scatter(x=dt.index, y=-dt["both_sell"], name="동시 순매도 종목 수(−)", line=dict(color=DOWN, width=2, dash="dot"), secondary_y=True)
    fig.update_layout(barmode="group")
    fig.update_yaxes(title_text="억원", secondary_y=False)
    fig.update_yaxes(title_text="종목 수", secondary_y=True, showgrid=False)
    chart(fig, 380)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("외국인 20일 합산", f"{dt['foreign_value'].sum():,.0f}억")
    k2.metric("기관 20일 합산", f"{dt['inst_value'].sum():,.0f}억")
    k3.metric("외국인 5일 합산", f"{dt['foreign_value'].tail(5).sum():,.0f}억")
    k4.metric("기관 5일 합산", f"{dt['inst_value'].tail(5).sum():,.0f}억")

    st.markdown("#### 🏭 외국인 순매수 상위 업종")
    period = st.radio("누적 기간", list(PERIODS.keys()), horizontal=True, index=2, key="mkt_period")
    with st.spinner("업종 매핑 불러오는 중… (처음 한 번만 약 1분)"):
        imap = industry_map()
    s = summarize(inv, uni, PERIODS[period]).merge(imap, on="code", how="left")
    s["industry"] = s["industry"].fillna("기타")
    ind = s.groupby("industry").agg(외국인=("foreign_amt", "sum"), 기관=("inst_amt", "sum"), 종목수=("code", "count")).sort_values("외국인", ascending=False)
    top, bot = ind.head(15), ind.tail(10).sort_values("외국인")
    c1, c2 = st.columns([1.3, 1])
    with c1:
        fig = go.Figure()
        fig.add_bar(y=top.index[::-1], x=top["외국인"][::-1], orientation="h", name="외국인", marker_color=bar_color(top["외국인"][::-1]))
        fig.add_bar(y=top.index[::-1], x=top["기관"][::-1], orientation="h", name="기관", marker_color=INST, opacity=0.7)
        fig.update_layout(barmode="group", title=f"외국인 순매수 상위 15 업종 ({period} 누적, 억원)", yaxis=dict(tickfont=dict(size=11)))
        chart(fig, 450)
    with c2:
        view = ind.reset_index().rename(columns={"industry": "업종", "외국인": "외국인(억)", "기관": "기관(억)"})
        view[["외국인(억)", "기관(억)"]] = view[["외국인(억)", "기관(억)"]].round(1)
        view.index = view.index + 1
        styled_table(view, ["외국인(억)", "기관(억)"], {"업종": st.column_config.TextColumn(width=130)}, height=450, key="ind_tbl")
        csv_button(view, f"업종별_수급_{period}.csv", "csv_ind")
    st.caption("외국인 순매도 상위 업종: " + ", ".join(f"{k} {v:,.0f}억" for k, v in bot["외국인"].items()))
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
        st.radio("화면", PAGES, key="page_side", on_change=_sync, args=("page_side", "page_top"), label_visibility="collapsed")
        st.divider()
        st.markdown("**데이터 수집 대상**")
        n_kospi = st.number_input("KOSPI 시총 상위", 10, 1000, DEFAULT_KOSPI, step=10)
        n_kosdaq = st.number_input("KOSDAQ 시총 상위", 10, 1000, DEFAULT_KOSDAQ, step=10)
        by_amount = st.toggle("금액(억원) 기준 보기", value=True, help="끄면 순매수 수량(주) 기준으로 표시")
        refresh = st.button("🔄 데이터 새로고침", width="stretch", type="primary")
        inv, uni, meta = get_data()
        if meta:
            st.caption(f"마지막 수집: {meta.get('collected_at')}\n\n종목 {meta.get('total', 0) - meta.get('failed', 0)}개 (KOSPI {meta.get('n_kospi')}, KOSDAQ {meta.get('n_kosdaq')})")
            if meta.get("latest_date", "")[:10] != datetime.now().strftime("%Y-%m-%d") and datetime.now().hour >= 18:
                st.warning("오늘 장 마감 데이터가 아직 반영되지 않았습니다. 새로고침을 눌러 갱신하세요.", icon="⚠️")
        else:
            st.caption("수집된 데이터 없음")
        st.divider()
        st.caption("출처: 네이버 증권 공개 데이터 · 무료 · 금액은 순매수 수량×종가 추정치")

    st.segmented_control("화면 선택", PAGES, key="page_top", on_change=_sync, args=("page_top", "page_side"), label_visibility="collapsed")
    page = st.session_state.get("page_side", PAGES[0])

    if refresh or st.session_state.pop("do_collect", False):
        with st.spinner("종목 목록 불러오는 중…"):
            universe = load_universe(int(n_kospi), int(n_kosdaq))
        if universe.empty:
            st.error("종목 목록을 가져오지 못했습니다. 네트워크를 확인하세요.")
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
