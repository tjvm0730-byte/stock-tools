"""닮은꼴 차트 찾기 · 추세선 · 추세 신호등 (규칙 계산만, 외부 AI 없음)."""
from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view


# ---------------- 데이터 정리 ----------------
def clean_daily(df: pd.DataFrame) -> pd.DataFrame:
    """거래가 없던 날(거래정지 등)은 네이버가 시가·고가·저가를 0으로 준다 → 종가로 채운다."""
    d = df.copy()
    d = d[d["close"] > 0]
    for c in ("open", "high", "low"):
        bad = d[c] <= 0
        d.loc[bad, c] = d.loc[bad, "close"]
    d["high"] = d[["high", "open", "close"]].max(axis=1)
    d["low"] = d[["low", "open", "close"]].min(axis=1)
    return d


def halted_days(df: pd.DataFrame) -> int:
    """최근 연속으로 거래량이 0인 날 수(거래정지 추정)."""
    v = df["volume"].to_numpy()
    n = 0
    for x in v[::-1]:
        if x > 0:
            break
        n += 1
    return n


# ---------------- 닮은꼴 ----------------
def _z(a: np.ndarray) -> np.ndarray:
    """마지막 축 기준 표준화(모양만 비교: 가격 수준·변동 폭 무시)."""
    m = a.mean(axis=-1, keepdims=True)
    s = a.std(axis=-1, keepdims=True)
    s[s == 0] = np.nan
    return (a - m) / s


def find_analogs(uni: pd.DataFrame, query_close: np.ndarray, code: str, horizon: int = 20,
                 top: int = 30, per_stock: int = 2, min_corr: float = 0.60) -> pd.DataFrame:
    """uni(code,name,date,close)에서 query와 모양이 가장 닮은 과거 구간을 찾는다.

    오른 사례·내린 사례를 가리지 않고 닮은 순서대로 고른다(폭등 사례만 고르면 결과가 왜곡됨).
    반환 열: code, name, start, end, corr, ret(horizon일 뒤 수익률), max_ret, min_ret, peak_day
    """
    W = len(query_close)
    q = _z(np.log(query_close.astype("float64")))
    rows = []
    for (c, n), g in uni.groupby(["code", "name"], sort=False):
        px = g["close"].to_numpy("float64")
        dates = g["date"].to_numpy()
        if len(px) < W + horizon + 5:
            continue
        lp = np.log(px)
        last_end = len(px) - 1 - horizon                  # 뒤에 horizon일이 남아 있어야 결과를 볼 수 있음
        if c == code:
            last_end = min(last_end, len(px) - 1 - W - horizon)   # 지금 구간과 겹치지 않게
        if last_end < W - 1:
            continue
        win = sliding_window_view(lp[: last_end + 1], W)       # (k, W) 보기만, 복사 없음
        jump = np.abs(np.diff(win, axis=1)).max(axis=1)         # 거래정지·이상치 구간 제외
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            corr = np.nanmean(_z(win) * q, axis=1)
        corr[jump > 0.35] = -1
        corr = np.nan_to_num(corr, nan=-1)
        # 같은 종목에서 겹치는 구간은 하나만
        picked = 0
        order = np.argsort(-corr)
        used = np.zeros(len(corr), bool)
        for i in order:
            if corr[i] < min_corr or picked >= per_stock:
                break
            if used[i]:
                continue
            used[max(0, i - W): i + W] = True
            e = i + W - 1
            fut = px[e: e + horizon + 1] / px[e] - 1
            rows.append(dict(code=c, name=n, s=i, e=e, start=pd.Timestamp(dates[i]), end=pd.Timestamp(dates[e]),
                             corr=float(corr[i]), ret=float(fut[-1]), max_ret=float(fut.max()),
                             min_ret=float(fut.min()), peak_day=int(fut.argmax())))
            picked += 1
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values("corr", ascending=False).head(top).reset_index(drop=True)


def base_rate(uni: pd.DataFrame, horizon: int = 20) -> dict:
    """아무 때나 샀을 때(조건 없이) horizon일 뒤 결과 — 닮은꼴 통계와 비교하는 기준선."""
    r = uni.groupby("code")["close"].transform(lambda s: s.shift(-horizon) / s - 1).dropna()
    return dict(up=float((r > 0).mean()), avg=float(r.mean()), big=float((r >= 0.2).mean()))


def summarize(an: pd.DataFrame, big: float = 0.20, crash: float = -0.10) -> dict:
    if an.empty:
        return {}
    return dict(n=len(an), up=int((an.ret > 0).sum()), down=int((an.ret <= 0).sum()),
                big=int((an.max_ret >= big).sum()), crash=int((an.min_ret <= crash).sum()),
                avg=float(an.ret.mean()), med=float(an.ret.median()),
                peak_day=float(an.loc[an.max_ret > 0.03, "peak_day"].median()) if (an.max_ret > 0.03).any() else None,
                corr=float(an["corr"].mean()))


# ---------------- 추세선 ----------------
@dataclass
class Line:
    i0: int          # 시작점(위치)
    v0: float        # 시작 가격
    slope: float     # 하루당 가격 변화
    i1: int          # 두 번째 접점

    def at(self, i):
        return self.v0 + self.slope * (np.asarray(i) - self.i0)


def _pivots(a: np.ndarray, k: int, high: bool) -> list[int]:
    out = []
    for i in range(k, len(a) - k):
        seg = a[i - k: i + k + 1]
        if (high and a[i] == seg.max()) or (not high and a[i] == seg.min()):
            out.append(i)
    return out


def trend_lines(df: pd.DataFrame, k: int = 5) -> tuple[Line | None, Line | None]:
    """df(high, low, close)의 하락 추세선(고점 연결)과 상승 추세선(저점 연결)."""
    h, l = df["high"].to_numpy(float), df["low"].to_numpy(float)
    n = len(df)
    down = None
    a = int(h[: n - 3].argmax())                    # 기간 최고점
    if a < n - 10:                                  # 최고점이 아주 최근이면 하락 추세선 없음
        cands = [i for i in _pivots(h, k, True) if i > a + 3 and h[i] < h[a]]
        if cands:
            sl = [(h[i] - h[a]) / (i - a) for i in cands]
            j = int(np.argmax(sl))                  # 가장 완만한 기울기 = 나머지 고점들을 모두 덮는 선
            if sl[j] < 0:
                down = Line(a, h[a], sl[j], cands[j])
    sup = None
    b = int(l[: n - 3].argmin())                    # 기간 최저점
    if b < n - 10:
        cands = [i for i in _pivots(l, k, False) if i > b + 3 and l[i] > l[b]]
        if cands:
            sl = [(l[i] - l[b]) / (i - b) for i in cands]
            j = int(np.argmin(sl))
            if sl[j] > 0:
                sup = Line(b, l[b], sl[j], cands[j])
    return down, sup


def trend_state(df: pd.DataFrame, down: Line | None, sup: Line | None) -> dict:
    """추세 신호등. 지시(사라/기다려라)가 아니라 지금 차트의 '상태'만 말한다."""
    c, v = df["close"].to_numpy(float), df["volume"].to_numpy(float)
    n = len(df)
    vavg = pd.Series(np.where(v > 0, v, np.nan)).rolling(20, min_periods=5).mean().to_numpy()
    now = n - 1
    if down is not None:
        line = down.at(np.arange(n))
        gap = c[now] / line[now] - 1
        above = c > line
        above[: down.i1 + 1] = False
        bk = np.where(above & ~np.roll(above, 1))[0]                  # 아래→위로 넘은 날
        if c[now] > line[now] and len(bk):
            d = int(bk[-1])
            days = now - d
            volx = v[d] / vavg[d] if (vavg[d] and not np.isnan(vavg[d])) else 0
            if days <= 20 and volx >= 1.5:
                return dict(light="green", title="하락 추세선 돌파 확인",
                            text=f"{days}일 전 하락 추세선을 뚫고 올라섰고, 그날 거래량이 평소의 {volx:.1f}배였습니다. 차트 모양으로는 하락 흐름이 바뀌는 신호에 해당합니다.",
                            gap=gap, line_now=line[now], bk=d)
            if days <= 20:
                return dict(light="yellow", title="돌파했지만 거래량이 약함",
                            text=f"{days}일 전 하락 추세선 위로 올라섰지만 거래량이 평소의 {volx:.1f}배로 약합니다. 다시 선 아래로 내려오는지 지켜보는 구간입니다.",
                            gap=gap, line_now=line[now], bk=d)
        if c[now] <= line[now]:
            if gap >= -0.03:
                return dict(light="yellow", title="하락 추세선 돌파 시도 중",
                            text=f"주가가 하락 추세선 바로 아래({abs(gap)*100:.1f}% 차이)까지 올라왔습니다. 이 선을 거래량과 함께 넘는지가 관건입니다.",
                            gap=gap, line_now=line[now], bk=None)
            return dict(light="red", title="하락 추세 진행 중",
                        text=f"주가가 하락 추세선보다 {abs(gap)*100:.1f}% 아래에 있습니다. 고점이 계속 낮아지는 흐름이 아직 이어지고 있습니다.",
                        gap=gap, line_now=line[now], bk=None)
    if sup is not None:
        g = c[now] / sup.at(now) - 1
        if g < -0.02:
            return dict(light="red", title="상승 추세선 이탈",
                        text=f"저점을 이어 그린 상승 추세선보다 {abs(g)*100:.1f}% 아래로 내려왔습니다. 오르던 흐름이 꺾였는지 확인이 필요한 구간입니다.",
                        gap=g, line_now=sup.at(now), bk=None)
        if g <= 0.03:
            return dict(light="yellow", title="상승 추세선 시험 중",
                        text=f"주가가 상승 추세선 바로 위({g*100:.1f}% 차이)까지 내려왔습니다. 이 선에서 버티는지가 관건입니다.",
                        gap=g, line_now=sup.at(now), bk=None)
        return dict(light="blue", title="상승 추세 유지 중",
                    text=f"저점이 계속 높아지는 흐름입니다. 주가가 상승 추세선보다 {g*100:.1f}% 위에 있습니다.",
                    gap=g, line_now=sup.at(now), bk=None)
    return dict(light="blue", title="상승 추세 유지 중",
                text="최근 고점을 높여 가는 중이라 하락 추세선이 없습니다.",
                gap=None, line_now=None, bk=None)


# ---------------- 중요 지지선 (가로선) ----------------
def key_supports(df: pd.DataFrame, k: int = 5, tol: float = 0.02, n: int = 2) -> list[dict]:
    """지금 주가 아래에서 여러 번 반등했던 가격대. [{price, touches, gap}] 가까운 순.

    저점(앞뒤 k일 중 가장 낮은 날)들을 ±tol 안에서 묶고, 2번 이상 버틴 가격대를 고른다.
    없으면 기간 최저가를 지지선으로 쓴다.
    """
    lo = df["low"].to_numpy(float)
    close = float(df["close"].iloc[-1])
    pts = sorted(lo[i] for i in _pivots(lo, k, False) if lo[i] < close)
    groups: list[list[float]] = []
    for p in pts:
        if groups and p <= groups[-1][0] * (1 + tol):
            groups[-1].append(p)
        else:
            groups.append([p])
    cands = [dict(price=float(np.mean(g)), touches=len(g)) for g in groups if len(g) >= 2]
    cands.sort(key=lambda c: (-c["touches"], close - c["price"]))
    out = sorted(cands[:n], key=lambda c: -c["price"])
    if not out:
        m = float(lo.min())
        if m < close:
            out = [dict(price=m, touches=1)]
    for c in out:
        c["gap"] = c["price"] / close - 1
    return out
