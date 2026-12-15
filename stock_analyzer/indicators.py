"""기술적 지표·지지/저항·매수/매도 시그널·종합 점수 계산 (순수 함수, pandas만 사용).

모든 함수는 get_daily() 형태의 DataFrame[open, high, low, close, volume] (index=date) 를 입력으로 받는다.
"""
from __future__ import annotations

import math

import pandas as pd

PRICE_COLS = ["open", "high", "low", "close", "volume"]


# ---------- 공통 유틸 ----------
def num(s) -> float:
    """'171,200', '5.38배', '45.74%' 같은 문자열을 float으로. 실패 시 NaN."""
    if s is None:
        return float("nan")
    if isinstance(s, (int, float)):
        return float(s)
    t = str(s)
    for ch in [",", "배", "원", "%", "+", " "]:
        t = t.replace(ch, "")
    try:
        return float(t)
    except ValueError:
        return float("nan")


def is_valid(df: pd.DataFrame, min_rows: int = 30) -> bool:
    """분석 가능한 데이터인지(필수 컬럼·최소 행수) 확인."""
    return df is not None and not df.empty and all(c in df.columns for c in PRICE_COLS) and len(df) >= min_rows


def _last(s: pd.Series, default=float("nan")) -> float:
    """시리즈의 마지막 유효값."""
    s = s.dropna()
    return float(s.iloc[-1]) if len(s) else default


def _clip(v: float) -> int:
    """0~100 정수로 클립."""
    return int(max(0, min(100, round(v))))


# ---------- 이동평균 / 밴드 ----------
def sma(s: pd.Series, n: int) -> pd.Series:
    """단순이동평균."""
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    """지수이동평균."""
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def add_ma(df: pd.DataFrame, windows=(5, 20, 60, 120)) -> pd.DataFrame:
    """MA5/20/60/120 컬럼(ma5, ma20 ...)을 추가한 복사본 반환."""
    out = df.copy()
    for w in windows:
        out[f"ma{w}"] = sma(out["close"], w)
    return out


def bollinger(df: pd.DataFrame, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    """볼린저밴드 DataFrame[mid, upper, lower, pct_b]."""
    mid = sma(df["close"], n)
    std = df["close"].rolling(n, min_periods=n).std(ddof=0)
    upper, lower = mid + k * std, mid - k * std
    pct_b = (df["close"] - lower) / (upper - lower).replace(0, float("nan"))
    return pd.DataFrame({"mid": mid, "upper": upper, "lower": lower, "pct_b": pct_b}, index=df.index)


# ---------- 모멘텀 / 추세 지표 ----------
def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """RSI(Wilder 방식)."""
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = (-delta).clip(lower=0)
    avg_gain = gain.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    avg_loss = loss.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = avg_gain / avg_loss.replace(0, float("nan"))
    out = 100 - 100 / (1 + rs)
    return out.fillna(100).where(avg_loss.notna(), float("nan"))


def macd(close: pd.Series, fast: int = 12, slow: int = 26, sig: int = 9) -> pd.DataFrame:
    """MACD DataFrame[macd, signal, hist]."""
    line = ema(close, fast) - ema(close, slow)
    signal = line.ewm(span=sig, adjust=False, min_periods=sig).mean()
    return pd.DataFrame({"macd": line, "signal": signal, "hist": line - signal}, index=close.index)


def stochastic(df: pd.DataFrame, n: int = 14, k_smooth: int = 3, d_smooth: int = 3) -> pd.DataFrame:
    """스토캐스틱 슬로우 DataFrame[k, d]."""
    low_n = df["low"].rolling(n, min_periods=n).min()
    high_n = df["high"].rolling(n, min_periods=n).max()
    fast_k = (df["close"] - low_n) / (high_n - low_n).replace(0, float("nan")) * 100
    k = fast_k.rolling(k_smooth, min_periods=k_smooth).mean()
    d = k.rolling(d_smooth, min_periods=d_smooth).mean()
    return pd.DataFrame({"k": k, "d": d}, index=df.index)


def obv(df: pd.DataFrame) -> pd.Series:
    """OBV(On Balance Volume)."""
    direction = df["close"].diff().apply(lambda x: 1 if x > 0 else (-1 if x < 0 else 0))
    return (direction * df["volume"]).fillna(0).cumsum()


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """ATR(평균 진폭)."""
    prev_close = df["close"].shift(1)
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def vwap(df: pd.DataFrame) -> pd.Series:
    """분봉용 누적 VWAP."""
    typical = (df["high"] + df["low"] + df["close"]) / 3
    cum_v = df["volume"].cumsum().replace(0, float("nan"))
    return (typical * df["volume"]).cumsum() / cum_v


def volume_ratio(df: pd.DataFrame, n: int = 20) -> pd.Series:
    """거래량 / 직전 n일 평균 거래량(당일 제외) 배수."""
    avg = df["volume"].shift(1).rolling(n, min_periods=max(5, n // 2)).mean()
    return df["volume"] / avg.replace(0, float("nan"))


def volume_spikes(df: pd.DataFrame, lookback: int = 60, n: int = 20, top: int = 5) -> pd.DataFrame:
    """최근 lookback일 중 거래량 배수 상위 top일. DataFrame[volume, ratio, change_pct]."""
    ratio = volume_ratio(df, n)
    chg = df["close"].pct_change() * 100
    out = pd.DataFrame({"volume": df["volume"], "ratio": ratio, "change_pct": chg}).tail(lookback).dropna(subset=["ratio"])
    return out.sort_values("ratio", ascending=False).head(top)


# ---------- 지지 / 저항 ----------
def find_pivots(df: pd.DataFrame, left: int = 5, right: int = 5) -> pd.DataFrame:
    """좌우 left/right봉 기준 스윙 고점/저점. DataFrame[price, kind('high'|'low')] index=date."""
    w = left + right + 1
    hi = df["high"].rolling(w, center=True, min_periods=w).max()
    lo = df["low"].rolling(w, center=True, min_periods=w).min()
    highs = df.loc[df["high"] == hi, "high"]
    lows = df.loc[df["low"] == lo, "low"]
    out = pd.concat([
        pd.DataFrame({"price": highs, "kind": "high"}),
        pd.DataFrame({"price": lows, "kind": "low"}),
    ]).sort_index()
    return out


def _cluster(prices: list[float], tol: float) -> list[tuple[float, int]]:
    """가격을 tol(비율) 이내로 묶어 (평균가, 개수) 목록 반환."""
    clusters: list[list[float]] = []
    for p in sorted(prices):
        if clusters and abs(p - sum(clusters[-1]) / len(clusters[-1])) / (sum(clusters[-1]) / len(clusters[-1])) <= tol:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    return [(sum(c) / len(c), len(c)) for c in clusters]


def find_levels(df: pd.DataFrame, lookback: int = 120, left: int = 5, right: int = 5,
                tol: float = 0.015, n_each: int = 2) -> list[dict]:
    """지지/저항 레벨 목록 [{price, kind('support'|'resistance'), touches, source, label}] (피봇 클러스터 + MA + 52주)."""
    if not is_valid(df):
        return []
    close = float(df["close"].iloc[-1])
    recent = df.tail(lookback)
    piv = find_pivots(recent, left, right)
    levels: list[dict] = []
    if not piv.empty:
        clusters = _cluster(piv["price"].tolist(), tol)
        sup = sorted([c for c in clusters if c[0] < close], key=lambda c: (-c[1], close - c[0]))[:n_each]
        res = sorted([c for c in clusters if c[0] > close], key=lambda c: (-c[1], c[0] - close))[:n_each]
        for price, cnt in sup:
            levels.append({"price": price, "kind": "support", "touches": cnt, "source": "pivot",
                           "label": f"지지 {price:,.0f} ({cnt}회 터치)"})
        for price, cnt in res:
            levels.append({"price": price, "kind": "resistance", "touches": cnt, "source": "pivot",
                           "label": f"저항 {price:,.0f} ({cnt}회 터치)"})
    for w in (20, 60, 120):
        v = _last(sma(df["close"], w))
        if not math.isnan(v):
            kind = "support" if v <= close else "resistance"
            levels.append({"price": v, "kind": kind, "touches": 0, "source": f"ma{w}",
                           "label": f"{w}일선 {v:,.0f}"})
    yr = df.tail(252)
    hi52, lo52 = float(yr["high"].max()), float(yr["low"].min())
    levels.append({"price": hi52, "kind": "resistance" if hi52 >= close else "support", "touches": 0,
                   "source": "52w_high", "label": f"52주 최고 {hi52:,.0f}"})
    levels.append({"price": lo52, "kind": "support" if lo52 <= close else "resistance", "touches": 0,
                   "source": "52w_low", "label": f"52주 최저 {lo52:,.0f}"})
    return levels


# ---------- 매수 / 매도 시그널 ----------
def signals(df: pd.DataFrame, levels: list[dict] | None = None, near: float = 0.01,
            vol_break: float = 1.5) -> pd.DataFrame:
    """매수/매도 포인트 DataFrame[type('buy'|'sell'), price, reason] index=date (같은 날 사유는 ' / '로 병합)."""
    if not is_valid(df):
        return pd.DataFrame(columns=["type", "price", "reason"])
    d = add_ma(df, (5, 20))
    r = rsi(d["close"])
    vr = volume_ratio(d)
    prev_close = d["close"].shift(1)
    prev_ma5, prev_ma20 = d["ma5"].shift(1), d["ma20"].shift(1)
    bullish = d["close"] > d["open"]
    bearish = d["close"] < d["open"]

    buy: dict[pd.Timestamp, list[str]] = {}
    sell: dict[pd.Timestamp, list[str]] = {}

    def add(book, mask, text, dedupe=False):
        mask = mask.fillna(False).astype(bool)
        if dedupe:  # 연속일 반복 억제(첫날만 표시)
            mask = mask & ~mask.shift(1, fill_value=False)
        for ts in d.index[mask]:
            book.setdefault(ts, []).append(text)

    add(buy, (prev_ma5 <= prev_ma20) & (d["ma5"] > d["ma20"]), "골든크로스(5일선이 20일선 상향 돌파)")
    add(sell, (prev_ma5 >= prev_ma20) & (d["ma5"] < d["ma20"]), "데드크로스(5일선이 20일선 하향 이탈)")
    add(buy, (r.shift(1) <= 30) & (r > r.shift(1)) & (d["volume"] > d["volume"].shift(1)),
        "RSI 30 이하 과매도에서 반등 + 거래량 증가", dedupe=True)
    add(sell, (r.shift(1) >= 70) & (r < r.shift(1)), "RSI 70 이상 과매수에서 꺾임", dedupe=True)
    add(sell, (prev_close >= prev_ma20) & (d["close"] < d["ma20"]), "20일선 하향 이탈")

    piv = [lv for lv in (levels or []) if lv.get("source") == "pivot"]
    for lv in piv:
        p = lv["price"]
        if lv["kind"] == "support":
            near_sup = (d["low"] <= p * (1 + near)) & (d["low"] >= p * (1 - near))
            add(buy, near_sup & bullish & (d["close"] > prev_close), f"지지선 {p:,.0f} 근접 후 양봉 반등", dedupe=True)
        else:
            add(buy, (prev_close < p) & (d["close"] > p) & (vr >= vol_break),
                f"저항선 {p:,.0f} 돌파 + 거래량 {vol_break:.1f}배 이상")
            near_res = (d["high"] >= p * (1 - near)) & (d["high"] <= p * (1 + near))
            add(sell, near_res & bearish, f"저항선 {p:,.0f} 근접 후 음봉", dedupe=True)

    rows = []
    for ts, reasons in buy.items():
        rows.append({"date": ts, "type": "buy", "price": float(d.at[ts, "low"]), "reason": " / ".join(reasons)})
    for ts, reasons in sell.items():
        rows.append({"date": ts, "type": "sell", "price": float(d.at[ts, "high"]), "reason": " / ".join(reasons)})
    if not rows:
        return pd.DataFrame(columns=["type", "price", "reason"])
    out = pd.DataFrame(rows).set_index("date").sort_index()
    return out


# ---------- 지표 해석 ----------
def interpret(df: pd.DataFrame) -> pd.DataFrame:
    """현재 지표 상태를 한글로 해석한 표 DataFrame[지표, 현재값, 상태, 해석]."""
    if not is_valid(df):
        return pd.DataFrame(columns=["지표", "현재값", "상태", "해석"])
    d = add_ma(df)
    close = float(d["close"].iloc[-1])
    rows = []

    v = _last(rsi(d["close"]))
    if v < 30:
        st, tx = "과매도", "과매도 구간, 기술적 반등 가능성"
    elif v < 45:
        st, tx = "약세", "매도 우위, 추세 전환 확인 필요"
    elif v <= 55:
        st, tx = "중립", "방향성 탐색 구간"
    elif v <= 70:
        st, tx = "강세", "매수 우위, 상승 모멘텀 유지"
    else:
        st, tx = "과매수", "과매수 구간, 단기 조정 유의"
    rows.append(["RSI(14)", f"{v:.1f}", st, tx])

    m = macd(d["close"])
    mv, sv, hv = _last(m["macd"]), _last(m["signal"]), _last(m["hist"])
    hprev = float(m["hist"].dropna().iloc[-2]) if m["hist"].notna().sum() >= 2 else hv
    if hv > 0:
        st = "상승"
        tx = "MACD가 시그널 위 → 상승 모멘텀" + (" 강화" if hv > hprev else " (히스토그램 축소, 둔화 조짐)")
    else:
        st = "하락"
        tx = "MACD가 시그널 아래 → 하락 모멘텀" + (" 완화 조짐" if hv > hprev else " 지속")
    rows.append(["MACD(12,26,9)", f"{mv:,.0f} / 시그널 {sv:,.0f}", st, tx])

    s = stochastic(d)
    k, dd = _last(s["k"]), _last(s["d"])
    if k > 80:
        st, tx = "과매수", "80 이상 과매수, %K가 %D를 하향 교차하면 단기 매도 신호"
    elif k < 20:
        st, tx = "과매도", "20 이하 과매도, %K가 %D를 상향 교차하면 단기 매수 신호"
    else:
        st, tx = ("상승" if k > dd else "하락"), ("%K > %D, 단기 상승 흐름" if k > dd else "%K < %D, 단기 하락 흐름")
    rows.append(["스토캐스틱(14,3,3)", f"%K {k:.1f} / %D {dd:.1f}", st, tx])

    o = obv(d)
    o_ma = _last(sma(o, 20))
    ov = _last(o)
    o_slope = ov - float(o.iloc[-6]) if len(o) > 6 else 0
    if ov > o_ma and o_slope > 0:
        st, tx = "매집", "OBV가 20일 평균 위에서 상승 → 매수 세력 유입(매집) 우세"
    elif ov < o_ma and o_slope < 0:
        st, tx = "분산", "OBV가 20일 평균 아래에서 하락 → 매물 출회(분산) 우세"
    else:
        st, tx = "중립", "OBV 방향성 뚜렷하지 않음"
    rows.append(["OBV", f"{ov / 1e4:,.0f}만주", st, tx])

    a = _last(atr(d))
    ap = a / close * 100 if close else float("nan")
    st = "높음" if ap > 4 else ("보통" if ap > 2 else "낮음")
    rows.append(["ATR(14)", f"{a:,.0f}원 ({ap:.1f}%)", st, f"하루 평균 변동폭 약 ±{ap:.1f}% → 손절폭은 최소 ATR 1.5배({a * 1.5:,.0f}원) 이상 권장"])

    ma5, ma20, ma60, ma120 = (_last(d[f"ma{w}"]) for w in (5, 20, 60, 120))
    if ma5 > ma20 > ma60:
        st, tx = "정배열", "5 > 20 > 60일선 정배열, 중기 상승 추세"
    elif ma5 < ma20 < ma60:
        st, tx = "역배열", "5 < 20 < 60일선 역배열, 중기 하락 추세"
    else:
        st, tx = "혼조", "이동평균 뒤섞임, 추세 전환 또는 횡보 국면"
    above = sum(1 for v in (ma20, ma60, ma120) if not math.isnan(v) and close > v)
    rows.append(["이동평균", f"현재가가 20/60/120일선 중 {above}개 위", st, tx])

    b = bollinger(d)
    pb = _last(b["pct_b"])
    if pb > 1:
        st, tx = "상단 돌파", "밴드 상단 이탈, 강한 상승이나 과열 가능"
    elif pb > 0.8:
        st, tx = "상단 근접", "밴드 상단 근접, 단기 저항 인식"
    elif pb < 0:
        st, tx = "하단 이탈", "밴드 하단 이탈, 과매도·급락 구간"
    elif pb < 0.2:
        st, tx = "하단 근접", "밴드 하단 근접, 반등 가능 구간"
    else:
        st, tx = "중간", "밴드 중간 구간, 방향성 중립"
    rows.append(["볼린저밴드(20,2)", f"%B {pb:.2f}", st, tx])

    vr = _last(volume_ratio(d))
    st = "급증" if vr >= 2 else ("증가" if vr >= 1.2 else ("감소" if vr < 0.7 else "보통"))
    rows.append(["거래량(20일 평균 대비)", f"{vr:.2f}배", st,
                 "평소의 2배 이상, 수급 변화 주목" if vr >= 2 else ("거래 활발" if vr >= 1.2 else ("거래 한산, 관심 저하" if vr < 0.7 else "평소 수준"))])
    return pd.DataFrame(rows, columns=["지표", "현재값", "상태", "해석"])


# ---------- 종합 점수 ----------
def score(df: pd.DataFrame, trend: pd.DataFrame | None = None, infos: dict | None = None) -> dict:
    """5개 축(추세/수급/모멘텀/밸류에이션/거래량) 0~100 점수, 종합 점수·등급·근거. {scores, total, grade, reasons}."""
    if not is_valid(df):
        return {"scores": {}, "total": 0, "grade": "데이터 부족", "reasons": ["분석에 필요한 가격 데이터가 부족합니다."]}
    d = add_ma(df)
    close = float(d["close"].iloc[-1])
    infos = infos or {}
    reasons = []

    # 1) 추세
    t = 50.0
    ma20, ma60, ma120, ma5 = (_last(d[c]) for c in ("ma20", "ma60", "ma120", "ma5"))
    above = []
    for name, v, w in (("20일선", ma20, 15), ("60일선", ma60, 10), ("120일선", ma120, 10)):
        if math.isnan(v):
            continue
        if close > v:
            t += w
            above.append(name)
        else:
            t -= w
    if ma5 > ma20 > ma60:
        t += 10
    slope_ok = len(d["ma20"].dropna()) > 10 and ma20 > float(d["ma20"].dropna().iloc[-11])
    t += 5 if slope_ok else -5
    reasons.append(f"추세: 현재가가 {', '.join(above) if above else '주요 이동평균선 모두'} {'위' if above else '아래'}에 위치"
                   + (", 정배열" if ma5 > ma20 > ma60 else "") + (", 20일선 상승 중" if slope_ok else ", 20일선 하락 중"))

    # 2) 수급
    s = 50.0
    if trend is not None and not trend.empty and "foreign" in trend.columns:
        tr = trend.tail(20)
        f_sum, i_sum = float(tr["foreign"].sum()), float(tr["inst"].sum())
        s += 15 if f_sum > 0 else -15
        s += 15 if i_sum > 0 else -15
        both = int(((tr["foreign"] > 0) & (tr["inst"] > 0)).tail(5).sum())
        s += min(15, both * 3)
        f5 = float(tr["foreign"].tail(5).sum())
        s += 10 if f5 > 0 else -10
        reasons.append(f"수급: 최근 20일 외국인 {'순매수' if f_sum > 0 else '순매도'} {abs(f_sum) / 1e4:,.0f}만주, "
                       f"기관 {'순매수' if i_sum > 0 else '순매도'} {abs(i_sum) / 1e4:,.0f}만주, 최근 5일 외국인·기관 동시 순매수 {both}일")
    else:
        reasons.append("수급: 투자자별 매매 데이터 없음(중립 처리)")

    # 3) 모멘텀
    m = 50.0
    r = _last(rsi(d["close"]))
    if 50 <= r <= 70:
        m += 15
    elif 40 <= r < 50:
        m += 5
    elif 30 <= r < 40:
        m -= 5
    elif r > 80:
        m -= 10
    elif r > 70:
        m += 5
    mc = macd(d["close"])
    hist = _last(mc["hist"])
    m += 10 if hist > 0 else -10
    ret20 = close / float(d["close"].iloc[-21]) - 1 if len(d) > 21 else 0
    ret60 = close / float(d["close"].iloc[-61]) - 1 if len(d) > 61 else 0
    m += 10 if ret20 > 0 else -10
    m += 10 if ret60 > 0 else -10
    st_ = stochastic(d)
    m += 5 if _last(st_["k"]) > _last(st_["d"]) else 0
    reasons.append(f"모멘텀: RSI {r:.0f}, MACD {'상승' if hist > 0 else '하락'} 국면, 20일 수익률 {ret20 * 100:+.1f}%, 60일 수익률 {ret60 * 100:+.1f}%")

    # 4) 밸류에이션
    v = 50.0
    per, pbr, dy = num(infos.get("PER")), num(infos.get("PBR")), num(infos.get("배당수익률"))
    hi52, lo52 = num(infos.get("52주 최고")), num(infos.get("52주 최저"))
    if math.isnan(hi52) or math.isnan(lo52):
        yr = d.tail(252)
        hi52, lo52 = float(yr["high"].max()), float(yr["low"].min())
    pos52 = (close - lo52) / (hi52 - lo52) * 100 if hi52 > lo52 else 50
    parts = []
    if not math.isnan(per):
        v += 20 if per < 8 else (12 if per < 12 else (5 if per < 20 else (-5 if per < 30 else -15)))
        parts.append(f"PER {per:.1f}배")
    else:
        parts.append("PER 없음(적자 또는 미집계)")
        v -= 5
    if not math.isnan(pbr):
        v += 15 if pbr < 0.8 else (8 if pbr < 1.2 else (0 if pbr < 2 else (-8 if pbr < 4 else -15)))
        parts.append(f"PBR {pbr:.2f}배")
    v += 10 if pos52 < 30 else (5 if pos52 < 60 else (0 if pos52 < 85 else -10))
    if not math.isnan(dy) and dy >= 3:
        v += 5
        parts.append(f"배당수익률 {dy:.1f}%")
    reasons.append(f"밸류에이션: {', '.join(parts)}, 52주 고저 대비 현재 위치 {pos52:.0f}%")

    # 5) 거래량
    g = 50.0
    vr = _last(volume_ratio(d))
    g += 15 if vr >= 2 else (8 if vr >= 1.2 else (-10 if vr < 0.6 else 0))
    o = obv(d)
    g += 15 if _last(o) > _last(sma(o, 20)) else -15
    tail = d.tail(10)
    up_v = tail.loc[tail["close"] > tail["close"].shift(1), "volume"].mean()
    dn_v = tail.loc[tail["close"] < tail["close"].shift(1), "volume"].mean()
    if not (math.isnan(up_v) or math.isnan(dn_v)):
        g += 10 if up_v > dn_v else -10
    v20, v60 = _last(sma(d["volume"], 20)), _last(sma(d["volume"], 60))
    g += 10 if v20 > v60 else -5
    reasons.append(f"거래량: 오늘 20일 평균 대비 {vr:.1f}배, OBV {'상승(매집)' if _last(o) > _last(sma(o, 20)) else '하락(분산)'}, "
                   f"최근 10일 상승일 거래량이 하락일보다 {'많음' if up_v > dn_v else '적음'}")

    scores = {"추세": _clip(t), "수급": _clip(s), "모멘텀": _clip(m), "밸류에이션": _clip(v), "거래량": _clip(g)}
    total = int(round(sum(scores.values()) / len(scores)))
    grade = "매수 관심" if total >= 65 else ("관망" if total >= 45 else "주의")
    return {"scores": scores, "total": total, "grade": grade, "reasons": reasons}


def key_prices(df: pd.DataFrame, levels: list[dict], stop_pct: float = 0.07) -> dict:
    """핵심 가격대 {현재가, 1차지지, 2차지지, 1차저항, 2차저항, 손절기준가, 1차목표가, 손절근거, 손익비}."""
    if not is_valid(df):
        return {}
    close = float(df["close"].iloc[-1])
    sup = sorted([lv for lv in levels if lv["price"] < close * 0.995], key=lambda lv: close - lv["price"])
    res = sorted([lv for lv in levels if lv["price"] > close * 1.005], key=lambda lv: lv["price"] - close)
    s1 = sup[0] if len(sup) > 0 else None
    s2 = sup[1] if len(sup) > 1 else None
    r1 = res[0] if len(res) > 0 else None
    r2 = res[1] if len(res) > 1 else None
    stop_pct_price = close * (1 - stop_pct)
    if s2 is not None and s2["price"] > stop_pct_price:
        stop, stop_why = s2["price"] * 0.99, f"2차 지지({s2['price']:,.0f}) 1% 이탈 시"
    else:
        stop, stop_why = stop_pct_price, f"현재가 대비 -{stop_pct * 100:.0f}%"
    target = r1["price"] if r1 else close * 1.1
    rr = (target - close) / (close - stop) if close > stop else float("nan")
    return {
        "현재가": close,
        "1차 지지": s1, "2차 지지": s2, "1차 저항": r1, "2차 저항": r2,
        "손절 기준가": stop, "손절 근거": stop_why,
        "1차 목표가": target, "손익비": rr,
    }
