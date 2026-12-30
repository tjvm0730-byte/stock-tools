"""비교 대상(국장 대형주) 10년 일봉 모으기.

코스피 시총 상위 200 + 코스닥 시총 상위 100 (우선주·스팩 제외).
결과: data_cache/universe.parquet  (열: code, name, market, date, close, volume)
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

import naver_data as nd

CACHE = Path(__file__).parent / "data_cache" / "universe.parquet"
START = "20150101"


def members() -> pd.DataFrame:
    a = nd.list_market("KOSPI", 230)
    b = nd.list_market("KOSDAQ", 120)
    df = pd.concat([a, b], ignore_index=True)
    bad = df["name"].str.contains(r"(?:우|우B|우C|\d우)$|스팩|리츠$", regex=True)
    etf = df["name"].str.contains(r"^(?:KODEX|TIGER|KBSTAR|RISE|ACE|SOL|HANARO|ARIRANG|KOSEF|PLUS|KIWOOM|TIMEFOLIO|1Q|BNK|WOORI|마이다스|에셋플러스|TRUSTON|UNICORN|HK|파워|히어로즈)\b|ETN|레버리지|인버스", regex=True)
    bad = bad | etf
    df = df[~bad]
    return pd.concat([df[df.market == "KOSPI"].head(200), df[df.market == "KOSDAQ"].head(100)], ignore_index=True)


def _one(row) -> pd.DataFrame | None:
    for _ in range(3):
        try:
            d = nd.get_daily(row.code, start=START)
            if d is None or d.empty:
                return None
            d = d[["close", "volume"]].copy()
            d["code"], d["name"], d["market"] = row.code, row.name, row.market
            return d.reset_index()
        except Exception:
            time.sleep(1)
    return None


def build(progress=None) -> pd.DataFrame:
    m = members()
    out = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for i, d in enumerate(ex.map(_one, m.itertuples(index=False))):
            if d is not None and len(d) > 300:
                out.append(d)
            if progress:
                progress((i + 1) / len(m))
    df = pd.concat(out, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"])
    df["close"] = df["close"].astype("float32")
    df["volume"] = df["volume"].astype("float64")
    CACHE.parent.mkdir(exist_ok=True)
    df.to_parquet(CACHE, index=False)
    return df


def load(max_age_hours: float = 20) -> pd.DataFrame:
    """캐시가 있고 오래되지 않았으면 그대로, 아니면 새로 모은다."""
    if CACHE.exists() and (time.time() - CACHE.stat().st_mtime) < max_age_hours * 3600:
        return pd.read_parquet(CACHE)
    return build()


if __name__ == "__main__":
    t = time.time()
    df = build(lambda p: None)
    print(df["code"].nunique(), "종목", len(df), "행", round(time.time() - t), "초", df["date"].max())


# ---------------- 업종(섹터) ----------------
SECTORS = Path(__file__).parent / "data_cache" / "sectors.parquet"
EXTRA = Path(__file__).parent / "data_cache" / "sector_extra.parquet"
_BAD = r"(?:우|우B|우C|\d우)$|스팩|리츠$"


def _industry_all(no: int) -> list[dict]:
    out, page = [], 1
    while True:
        j = nd._get(f"{nd._M}/stocks/industry/{no}", {"page": page, "pageSize": 100}) or {}
        s = j.get("stocks", [])
        out.extend(s)
        if len(s) < 100:
            return out
        page += 1


def sector_map(max_age_days: float = 7) -> pd.DataFrame:
    """전 종목의 네이버 업종. columns: code, name, sector, mcap_bil"""
    if SECTORS.exists() and (time.time() - SECTORS.stat().st_mtime) < max_age_days * 86400:
        return pd.read_parquet(SECTORS)
    ind = nd.list_industries()

    def one(r):
        rows = nd._stock_rows(_industry_all(int(r.no)))
        if rows.empty:
            return None
        rows["sector"] = r.name
        return rows[["code", "name", "sector", "mcap_bil"]]

    with ThreadPoolExecutor(max_workers=6) as ex:
        df = pd.concat([x for x in ex.map(one, ind.itertuples(index=False)) if x is not None], ignore_index=True)
    df = df[~df["name"].str.contains(_BAD, regex=True)].drop_duplicates("code")
    SECTORS.parent.mkdir(exist_ok=True)
    df.to_parquet(SECTORS, index=False)
    return df


def sector_universe(code: str, uni: pd.DataFrame, top: int = 40) -> tuple[str | None, pd.DataFrame]:
    """code와 같은 업종의 시총 상위 top종목 10년 일봉. (업종 이름, uni와 같은 모양의 표)"""
    sm = sector_map()
    row = sm[sm["code"] == code]
    if row.empty:
        return None, uni.iloc[0:0]
    sec = row["sector"].iloc[0]
    mem = sm[sm["sector"] == sec].sort_values("mcap_bil", ascending=False).head(top)
    codes = set(mem["code"]) | {code}
    have = uni[uni["code"].isin(codes)]
    extra = pd.read_parquet(EXTRA) if EXTRA.exists() else uni.iloc[0:0]
    if EXTRA.exists() and (time.time() - EXTRA.stat().st_mtime) > 20 * 3600:
        extra = uni.iloc[0:0]                               # 하루 지나면 새로 받기
    need = mem[~mem["code"].isin(set(have["code"]) | set(extra["code"]))]
    if not need.empty:
        need = need.assign(market="")
        with ThreadPoolExecutor(max_workers=6) as ex:
            got = [d for d in ex.map(_one, need[["code", "name", "market"]].itertuples(index=False)) if d is not None and len(d) > 300]
        if got:
            new = pd.concat(got, ignore_index=True)
            new["date"] = pd.to_datetime(new["date"])
            new["close"] = new["close"].astype("float32")
            extra = pd.concat([extra, new], ignore_index=True)
            extra.to_parquet(EXTRA, index=False)
    pool = pd.concat([have, extra[extra["code"].isin(codes)]], ignore_index=True).drop_duplicates(["code", "date"])
    return sec, pool


# ---------------- 테마 ----------------
THEMES = Path(__file__).parent / "data_cache" / "themes.parquet"


def _theme_all(no: int) -> list[dict]:
    out, page = [], 1
    while True:
        j = nd._get(f"{nd._M}/stocks/theme/{no}", {"page": page, "pageSize": 100}) or {}
        s = j.get("stocks", [])
        out.extend(s)
        if len(s) < 100:
            return out
        page += 1


def theme_map(max_age_days: float = 7) -> pd.DataFrame:
    """전 종목의 네이버 테마(한 종목이 여러 테마). columns: code, name, theme, mcap_bil, size(테마 종목 수)"""
    if THEMES.exists() and (time.time() - THEMES.stat().st_mtime) < max_age_days * 86400:
        return pd.read_parquet(THEMES)
    th = nd.list_themes()

    def one(r):
        rows = nd._stock_rows(_theme_all(int(r.no)))
        if rows.empty:
            return None
        rows["theme"] = r.name
        return rows[["code", "name", "theme", "mcap_bil"]]

    with ThreadPoolExecutor(max_workers=6) as ex:
        df = pd.concat([x for x in ex.map(one, th.itertuples(index=False)) if x is not None], ignore_index=True)
    df = df[~df["name"].str.contains(_BAD, regex=True)].drop_duplicates(["code", "theme"])
    df["size"] = df.groupby("theme")["code"].transform("count")
    THEMES.parent.mkdir(exist_ok=True)
    df.to_parquet(THEMES, index=False)
    return df


def themes_of(code: str, uni: pd.DataFrame, own: pd.Series | None = None) -> list[str]:
    """종목이 속한 테마를 '최근 1년 같이 움직인 정도' 순으로.

    테마마다 (이 종목 제외) 대형주 묶음의 평균 일간 수익률과 이 종목의 상관을 잰다.
    밸류업·지수 같은 이름뿐인 테마, 5종목 미만 테마는 뺀다.
    own: 이 종목 종가(날짜 인덱스). 없으면 uni에서 찾는다.
    """
    tm = theme_map()
    mine = tm[(tm["code"] == code) & (tm["size"] >= 5) & ~tm["theme"].str.contains("밸류업|지수", regex=True)]["theme"].unique().tolist()
    if not mine:
        return []
    piv = uni.pivot_table(index="date", columns="code", values="close").iloc[-260:]
    ret = piv.pct_change().iloc[1:]
    if own is None and code in piv:
        own = piv[code]
    if own is None:
        return sorted(mine, key=lambda t: -tm[(tm["theme"] == t)]["size"].iloc[0])
    r0 = own.reindex(piv.index).pct_change().iloc[1:]
    score = {}
    for t in mine:
        cs = [c for c in tm[tm["theme"] == t]["code"] if c in ret.columns and c != code]
        score[t] = float(r0.corr(ret[cs].mean(axis=1))) if len(cs) >= 2 else -1.0
    return sorted(mine, key=lambda t: -score[t])


def theme_universe(code: str, theme: str, uni: pd.DataFrame, top: int = 40) -> pd.DataFrame:
    """테마의 시총 상위 top종목 10년 일봉(uni와 같은 모양)."""
    tm = theme_map()
    mem = tm[tm["theme"] == theme].sort_values("mcap_bil", ascending=False).head(top)
    return _group_prices(mem[["code", "name"]], code, uni)


def _group_prices(mem: pd.DataFrame, code: str, uni: pd.DataFrame) -> pd.DataFrame:
    codes = set(mem["code"]) | {code}
    have = uni[uni["code"].isin(codes)]
    extra = pd.read_parquet(EXTRA) if EXTRA.exists() else uni.iloc[0:0]
    if EXTRA.exists() and (time.time() - EXTRA.stat().st_mtime) > 20 * 3600:
        extra = uni.iloc[0:0]
    need = mem[~mem["code"].isin(set(have["code"]) | set(extra["code"]))]
    if not need.empty:
        need = need.assign(market="")
        with ThreadPoolExecutor(max_workers=6) as ex:
            got = [d for d in ex.map(_one, need[["code", "name", "market"]].itertuples(index=False)) if d is not None and len(d) > 300]
        if got:
            new = pd.concat(got, ignore_index=True)
            new["date"] = pd.to_datetime(new["date"])
            new["close"] = new["close"].astype("float32")
            extra = pd.concat([extra, new], ignore_index=True)
            extra.to_parquet(EXTRA, index=False)
    return pd.concat([have, extra[extra["code"].isin(codes)]], ignore_index=True).drop_duplicates(["code", "date"])
