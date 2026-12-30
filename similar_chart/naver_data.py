"""네이버 증권(모바일/차트 API) 기반 국내 주식 데이터 모듈. (종목분석기용 복사본: 수급 페이징·뉴스 인코딩 보정)

검증 완료(2026-12-15): KRX 로그인 없이 동작. 모든 함수는 pandas DataFrame 또는 list/dict 반환.
"""
from __future__ import annotations

import html
import time
from datetime import datetime, timedelta
from typing import Optional

import pandas as pd
import requests

_H = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Referer": "https://m.stock.naver.com/",
    "Accept": "application/json",
}
_M = "https://m.stock.naver.com/api"
_C = "https://api.stock.naver.com/chart/domestic"


def _get(url: str, params: Optional[dict] = None, retry: int = 3):
    for i in range(retry):
        try:
            r = requests.get(url, params=params, headers=_H, timeout=10)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (404, 400):
                return None
        except requests.RequestException:
            pass
        time.sleep(0.5 * (i + 1))
    return None


def _num(s) -> float:
    if s is None:
        return float("nan")
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s).replace(",", "").replace("+", "").replace("%", "").strip()
    try:
        return float(s)
    except ValueError:
        return float("nan")


# ---------- 검색 / 기본정보 ----------
def search_stock(keyword: str) -> list[dict]:
    """종목명/코드로 검색. [{code, name, market}]"""
    j = _get("https://ac.stock.naver.com/ac", {"q": keyword, "target": "stock"})
    if not j:
        return []
    return [
        {"code": it["code"], "name": it["name"], "market": it.get("typeName", "")}
        for it in j.get("items", [])
        if it.get("category") == "stock" and it.get("nationCode") == "KOR"
    ]


def get_basic(code: str) -> dict:
    """실시간 기본 시세(현재가, 등락률, 시장상태 등)."""
    return _get(f"{_M}/stock/{code}/basic") or {}


def get_integration(code: str) -> dict:
    """종합 정보(totalInfos: 전일/시가/고가/저가/거래량/시총/PER/PBR/52주 등)."""
    return _get(f"{_M}/stock/{code}/integration") or {}


def get_total_infos(code: str) -> dict:
    """integration의 totalInfos를 {key: value} dict로."""
    j = get_integration(code)
    return {it.get("key"): it.get("value") for it in j.get("totalInfos", [])}


def get_finance(code: str, period: str = "annual") -> pd.DataFrame:
    """재무제표 요약. period: 'annual' | 'quarter'. index=항목, columns=기간."""
    j = _get(f"{_M}/stock/{code}/finance/{period}")
    if not j:
        return pd.DataFrame()
    fi = j.get("financeInfo", {})
    cols = [c["key"] for c in fi.get("trTitleList", [])]
    titles = {c["key"]: c["title"] + ("(E)" if c.get("isConsensus") == "Y" else "") for c in fi.get("trTitleList", [])}
    rows = {}
    for r in fi.get("rowList", []):
        rows[r["title"]] = [_num(r["columns"].get(c, {}).get("value")) for c in cols]
    df = pd.DataFrame(rows, index=[titles[c] for c in cols]).T
    return df


# ---------- 가격 ----------
def get_daily(code: str, start: str | None = None, end: str | None = None, days: int = 365) -> pd.DataFrame:
    """일봉. columns: open, high, low, close, volume, foreign_ratio. index=date"""
    end = end or datetime.today().strftime("%Y%m%d")
    start = start or (datetime.strptime(end, "%Y%m%d") - timedelta(days=days)).strftime("%Y%m%d")
    j = _get(f"{_C}/item/{code}/day", {"startDateTime": start, "endDateTime": end}) or []
    if not j:
        return pd.DataFrame()
    df = pd.DataFrame(j).rename(columns={
        "localDate": "date", "openPrice": "open", "highPrice": "high", "lowPrice": "low",
        "closePrice": "close", "accumulatedTradingVolume": "volume", "foreignRetentionRate": "foreign_ratio",
    })
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    return df.set_index("date").sort_index()


def get_minute(code: str, range_days: int = 1) -> pd.DataFrame:
    """분봉(최근 range_days일). columns: open, high, low, close, volume."""
    j = _get(f"{_C}/item/{code}/minute", {"periodType": "day", "range": range_days}) or []
    if not j:
        return pd.DataFrame()
    df = pd.DataFrame(j).rename(columns={
        "localDateTime": "dt", "openPrice": "open", "highPrice": "high", "lowPrice": "low",
        "currentPrice": "close", "accumulatedTradingVolume": "volume",
    })
    df["dt"] = pd.to_datetime(df["dt"], format="%Y%m%d%H%M%S")
    return df.set_index("dt").sort_index()[["open", "high", "low", "close", "volume"]]


def get_index_daily(index: str = "KOSPI", days: int = 365) -> pd.DataFrame:
    """지수 일봉. index: 'KOSPI' | 'KOSDAQ'"""
    end = datetime.today().strftime("%Y%m%d")
    start = (datetime.today() - timedelta(days=days)).strftime("%Y%m%d")
    j = _get(f"{_C}/index/{index}/day", {"startDateTime": start, "endDateTime": end}) or []
    if not j:
        return pd.DataFrame()
    df = pd.DataFrame(j).rename(columns={
        "localDate": "date", "openPrice": "open", "highPrice": "high", "lowPrice": "low",
        "closePrice": "close", "accumulatedTradingVolume": "volume",
    })
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    return df.set_index("date").sort_index()[["open", "high", "low", "close", "volume"]]


# ---------- 수급 ----------
def get_investor_trend(code: str, pages: int = 3, page_size: int = 20) -> pd.DataFrame:
    """일별 투자자 순매수(주식수). columns: foreign, inst, indiv, close, volume, foreign_ratio. index=date

    ※ 네이버 API는 page 파라미터를 무시하고 pageSize(최대 60)만 반영하므로 한 번에 pages*page_size 건을 요청한다.
    """
    want = min(max(pages * page_size, 1), 60)
    rows = _get(f"{_M}/stock/{code}/trend", {"pageSize": want, "page": 1}) or []
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame([{
        "date": r["bizdate"],
        "foreign": _num(r.get("foreignerPureBuyQuant")),
        "inst": _num(r.get("organPureBuyQuant")),
        "indiv": _num(r.get("individualPureBuyQuant")),
        "close": _num(r.get("closePrice")),
        "volume": _num(r.get("accumulatedTradingVolume")),
        "foreign_ratio": _num(r.get("foreignerHoldRatio")),
    } for r in rows])
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    df = df.drop_duplicates("date").set_index("date").sort_index()
    df["foreign_value"] = df["foreign"] * df["close"]   # 원 단위 추정 순매수대금
    df["inst_value"] = df["inst"] * df["close"]
    return df


# ---------- 종목 목록 / 업종 / 테마 ----------
def _stock_rows(stocks: list[dict]) -> pd.DataFrame:
    if not stocks:
        return pd.DataFrame()
    df = pd.DataFrame([{
        "code": s["itemCode"], "name": s["stockName"],
        "market": "KOSPI" if s.get("sosok") == "0" else "KOSDAQ",
        "close": _num(s.get("closePrice")), "change_pct": _num(s.get("fluctuationsRatio")),
        "volume": _num(s.get("accumulatedTradingVolume")),
        "value_mil": _num(s.get("accumulatedTradingValue")),   # 백만원
        "mcap_bil": _num(s.get("marketValue")),                # 억원
    } for s in stocks])
    return df


def list_market(market: str = "KOSPI", top: int = 200) -> pd.DataFrame:
    """시가총액 상위 종목. market: 'KOSPI' | 'KOSDAQ'"""
    out, page, size = [], 1, 100
    while len(out) < top:
        j = _get(f"{_M}/stocks/marketValue/{market}", {"page": page, "pageSize": size})
        if not j or not j.get("stocks"):
            break
        out.extend(j["stocks"])
        if len(j["stocks"]) < size:
            break
        page += 1
    return _stock_rows(out[:top])


def list_ranking(kind: str = "up", market: str = "KOSPI", top: int = 50) -> pd.DataFrame:
    """등락 랭킹. kind: 'up' | 'down' | 'searchTop'"""
    j = _get(f"{_M}/stocks/{kind}/{market}", {"page": 1, "pageSize": top})
    return _stock_rows((j or {}).get("stocks", []))


def list_industries() -> pd.DataFrame:
    """업종 목록(79개). columns: no, name, count, change_pct, rise, fall"""
    j = _get(f"{_M}/stocks/industry", {"page": 1, "pageSize": 100}) or {}
    g = j.get("groups", [])
    return pd.DataFrame([{
        "no": x["no"], "name": x["name"], "count": x["totalCount"],
        "change_pct": _num(x.get("changeRate")), "rise": x.get("riseCount"), "fall": x.get("fallCount"),
    } for x in g])


def industry_stocks(no: int, top: int = 100) -> pd.DataFrame:
    """업종 구성 종목."""
    j = _get(f"{_M}/stocks/industry/{no}", {"page": 1, "pageSize": top}) or {}
    return _stock_rows(j.get("stocks", []))


def list_themes() -> pd.DataFrame:
    """테마 목록(약 260개)."""
    out, page = [], 1
    while True:
        j = _get(f"{_M}/stocks/theme", {"page": page, "pageSize": 100}) or {}
        g = j.get("groups", [])
        out.extend(g)
        if len(g) < 100:
            break
        page += 1
    return pd.DataFrame([{
        "no": x["no"], "name": x["name"], "count": x["totalCount"],
        "change_pct": _num(x.get("changeRate")), "rise": x.get("riseCount"), "fall": x.get("fallCount"),
    } for x in out])


def theme_stocks(no: int, top: int = 100) -> pd.DataFrame:
    j = _get(f"{_M}/stocks/theme/{no}", {"page": 1, "pageSize": top}) or {}
    return _stock_rows(j.get("stocks", []))


# ---------- 뉴스 ----------
def get_news(code: str, page_size: int = 20) -> list[dict]:
    """네이버 종목 뉴스. [{title, press, datetime, url, body}]"""
    j = _get(f"{_M}/news/stock/{code}", {"pageSize": page_size, "page": 1}) or []
    out = []
    for grp in j:
        for it in grp.get("items", []):
            out.append({
                "title": html.unescape(it.get("titleFull") or it.get("title", "")),
                "press": it.get("officeName", ""),
                "datetime": it.get("datetime", ""),
                "url": it.get("mobileNewsUrl", ""),
                "body": it.get("body", ""),
            })
    return out


def get_google_news(query: str, limit: int = 20) -> list[dict]:
    """구글 뉴스 RSS(한국). [{title, published, url, source}]"""
    import feedparser
    from urllib.parse import quote
    url = f"https://news.google.com/rss/search?q={quote(query)}&hl=ko&gl=KR&ceid=KR:ko"
    content = None
    try:
        r = requests.get(url, headers={"User-Agent": _H["User-Agent"]}, timeout=10)
        if r.status_code == 200:
            content = r.content
    except requests.RequestException:
        pass
    f = feedparser.parse(content if content is not None else url)
    out = []
    for e in f.entries[:limit]:
        src = ""
        if hasattr(e, "source"):
            try:
                src = e.source.get("title", "")
            except Exception:
                src = ""
        out.append({
            "title": html.unescape(e.get("title", "")), "published": e.get("published", ""),
            "url": e.get("link", ""), "source": src,
        })
    return out


if __name__ == "__main__":
    import sys, io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    print(search_stock("삼성")[:3])
    print(get_daily("005930", days=30).tail(2))
    print(get_investor_trend("005930", pages=1).tail(2))
    print(get_news("005930", 3)[:2])
    print(list_industries().head(3))
    print(industry_stocks(288, 3))
    print(list_market("KOSPI", 5))
    print(get_index_daily("KOSPI", 10).tail(2))
    print(get_finance("005930").head())
    print(get_total_infos("005930"))
    print(get_minute("005930").tail(2))
    print(list_themes().head(2), theme_stocks(575, 2))
