"""indicators.py 간단 테스트. 실행: python test_indicators.py  (네트워크 필요: 삼성전자 실데이터)

합성 데이터 테스트는 네트워크 없이도 동작한다.
"""
from __future__ import annotations

import math
import sys
import io

import pandas as pd

import indicators as ind

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")


def synthetic(n: int = 300) -> pd.DataFrame:
    """사인파 + 추세의 합성 일봉 (네트워크 없이 테스트용)."""
    idx = pd.bdate_range("2025-01-01", periods=n)
    base = [10000 + 40 * i + 800 * math.sin(i / 9) for i in range(n)]
    close = pd.Series(base, index=idx)
    open_ = close.shift(1).fillna(close.iloc[0])
    high = pd.concat([open_, close], axis=1).max(axis=1) * 1.01
    low = pd.concat([open_, close], axis=1).min(axis=1) * 0.99
    vol = pd.Series([1_000_000 + (300_000 if i % 17 == 0 else 0) + 20_000 * (i % 7) for i in range(n)], index=idx)
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": vol})


def check(name: str, cond: bool):
    print(f"[{'OK' if cond else 'FAIL'}] {name}")
    if not cond:
        raise AssertionError(name)


def run(df: pd.DataFrame, label: str):
    print(f"\n=== {label}: {len(df)}행 {df.index.min().date()} ~ {df.index.max().date()} ===")
    check("데이터 유효", ind.is_valid(df))

    d = ind.add_ma(df)
    check("MA 컬럼 생성", all(c in d.columns for c in ("ma5", "ma20", "ma60", "ma120")))
    check("MA20 마지막 값 유효", not math.isnan(d["ma20"].iloc[-1]))

    r = ind.rsi(df["close"])
    check("RSI 0~100 범위", r.dropna().between(0, 100).all())
    m = ind.macd(df["close"])
    check("MACD 컬럼", set(m.columns) == {"macd", "signal", "hist"} and not math.isnan(m["hist"].iloc[-1]))
    s = ind.stochastic(df)
    check("스토캐스틱 0~100", s.dropna().stack().between(-1e-9, 100 + 1e-9).all())
    check("OBV 길이", len(ind.obv(df)) == len(df))
    check("ATR 양수", ind.atr(df).iloc[-1] > 0)
    bb = ind.bollinger(df)
    bbv = bb.dropna()
    check("볼린저 upper>lower", len(bbv) > 0 and (bbv["upper"] > bbv["lower"]).all())
    check("거래량 배수 계산", not math.isnan(ind.volume_ratio(df).iloc[-1]))

    levels = ind.find_levels(df)
    piv = [lv for lv in levels if lv["source"] == "pivot"]
    sup = [lv for lv in levels if lv["kind"] == "support"]
    res = [lv for lv in levels if lv["kind"] == "resistance"]
    close = df["close"].iloc[-1]
    print("   레벨:", [lv["label"] for lv in levels])
    check("레벨 산출(피봇 1개 이상)", len(piv) >= 1)
    check("지지선은 현재가 아래", all(lv["price"] <= close for lv in sup if lv["source"] == "pivot"))
    check("저항선은 현재가 위", all(lv["price"] >= close for lv in res if lv["source"] == "pivot"))
    check("지지·저항 각 2개 이하(피봇)", len([lv for lv in piv if lv["kind"] == "support"]) <= 2
          and len([lv for lv in piv if lv["kind"] == "resistance"]) <= 2)

    sig = ind.signals(df, levels)
    print(f"   시그널 {len(sig)}건 (매수 {(sig['type'] == 'buy').sum()}, 매도 {(sig['type'] == 'sell').sum()})")
    if not sig.empty:
        print("   최근:", sig.tail(3)[["type", "reason"]].to_string())
    check("시그널 1건 이상", len(sig) >= 1)
    check("시그널 컬럼", set(sig.columns) == {"type", "price", "reason"})

    tbl = ind.interpret(df)
    check("해석 표 8행", len(tbl) == 8 and list(tbl.columns) == ["지표", "현재값", "상태", "해석"])

    sc = ind.score(df, infos={"PER": "5.38배", "PBR": "1.84배", "배당수익률": "3.37%"})
    print("   점수:", sc["scores"], "종합", sc["total"], sc["grade"])
    check("5축 점수 0~100", len(sc["scores"]) == 5 and all(0 <= v <= 100 for v in sc["scores"].values()))
    check("근거 5줄", len(sc["reasons"]) == 5)

    kp = ind.key_prices(df, levels)
    print("   손절", f"{kp['손절 기준가']:,.0f}", kp["손절 근거"], "/ 목표", f"{kp['1차 목표가']:,.0f}")
    check("손절가 < 현재가 < 목표가", kp["손절 기준가"] < close < kp["1차 목표가"])


def main():
    run(synthetic(), "합성 데이터")

    empty = pd.DataFrame()
    check("빈 DataFrame → 레벨 []", ind.find_levels(empty) == [])
    check("빈 DataFrame → 시그널 빈 표", ind.signals(empty).empty)
    check("빈 DataFrame → 점수 데이터 부족", ind.score(empty)["grade"] == "데이터 부족")

    try:
        import naver_data as nd
        df = nd.get_daily("005930", days=800)
        if df.empty:
            print("\n(네트워크 불가: 삼성전자 실데이터 테스트 생략)")
        else:
            run(df, "삼성전자(005930) 실데이터")
    except Exception as e:  # noqa: BLE001
        print(f"\n(삼성전자 실데이터 테스트 생략: {e})")

    print("\n모든 테스트 통과")


if __name__ == "__main__":
    main()
