"""시세·수급·차트·테마·업종·뉴스·기업개요 수집 (네이버 증권, FnGuide, 구글 뉴스)."""
import re
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import quote

from bs4 import BeautifulSoup

from common import CACHE, KST, http_get, http_json, load_json, save_json, cache_fresh, log, to_num

NF = "https://finance.naver.com"
MS = "https://m.stock.naver.com/api"


def _soup(url, params=None, enc="euc-kr"):
    html = http_get(url, params=params, encoding=enc, headers={"Referer": NF})
    return BeautifulSoup(html, "lxml") if html else None


# ---------------------------------------------------------------- 상승/하락 종목
def movers(kind):
    """kind: 'rise' | 'fall'. 코스피+코스닥 보통주 (네이버 증권 상승/하락, ETF·ETN 제외)."""
    out = []
    path = "up" if kind == "rise" else "down"
    for market in ("KOSPI", "KOSDAQ"):
        j = http_json(f"{MS}/stocks/{path}/{market}", params={"page": 1, "pageSize": 100})
        for x in (j or {}).get("stocks", []):
            if x.get("stockEndType") != "stock":
                continue
            out.append({
                "code": x["itemCode"], "name": x["stockName"], "market": market,
                "price": to_num(x.get("closePrice")), "chg_pct": to_num(x.get("fluctuationsRatio")),
                "volume": to_num(x.get("accumulatedTradingVolume")),
                "amount": to_num(x.get("accumulatedTradingValueRaw")),
                "traded_at": x.get("localTradedAt"),
            })
    return out


def all_quotes():
    """코스피·코스닥 전 종목 현재가·등락률 (네이버 증권 시가총액순 목록, 100개씩 페이지 순회).
    상세 분석 대상이 아닌 관심종목도 가격·등락률을 보여주기 위함."""
    out = {}
    for market in ("KOSPI", "KOSDAQ"):
        page = 1
        while page <= 60:
            j = http_json(f"{MS}/stocks/marketValue/{market}", params={"page": page, "pageSize": 100})
            rows = (j or {}).get("stocks") or []
            for x in rows:
                # [종목명, 시장, 현재가, 등락률(%)]
                out[x["itemCode"]] = [x.get("stockName"), "코스피" if market == "KOSPI" else "코스닥",
                                      to_num(x.get("closePrice")), to_num(x.get("fluctuationsRatio"))]
            if len(rows) < 100:
                break
            page += 1
    return out


# ---------------------------------------------------------------- 종목 기본
def basic(code):
    return http_json(f"{MS}/stock/{code}/basic")


def integration(code):
    return http_json(f"{MS}/stock/{code}/integration")


def total_info(integ, code_key):
    for t in (integ or {}).get("totalInfos", []) or []:
        if t.get("code") == code_key:
            return t.get("value")
    return None


# ---------------------------------------------------------------- 일봉
def daily(code, count=260):
    """[(date, o, h, l, c, v)] 오래된→최신. 네이버 차트 데이터."""
    xml = http_get("https://fchart.stock.naver.com/sise.nhn",
                   params={"symbol": code, "timeframe": "day", "count": count, "requestType": 0},
                   encoding="euc-kr")
    if not xml:
        return []
    rows = []
    for m in re.finditer(r'data="([^"]+)"', xml):
        p = m.group(1).split("|")
        if len(p) >= 6:
            try:
                rows.append((p[0], float(p[1]), float(p[2]), float(p[3]), float(p[4]), float(p[5])))
            except ValueError:
                pass
    return rows


# ---------------------------------------------------------------- 투자자별 수급
def investor_flow(code, days=20):
    """최근 거래일 기관·외국인 순매매량, 외국인 보유율 (네이버 증권 투자자별 매매동향), 최신순."""
    j = http_json(f"{MS}/stock/{code}/trend", params={"pageSize": days})
    out = []
    for r in j or []:
        d = r.get("bizdate", "")
        close, diff = to_num(r.get("closePrice")), to_num(r.get("compareToPreviousClosePrice"))
        prev = close - diff if close is not None and diff is not None else None
        out.append({
            "date": f"{d[:4]}.{d[4:6]}.{d[6:8]}", "close": close,
            "chg_pct": round(diff / prev * 100, 2) if prev else None,
            "volume": to_num(r.get("accumulatedTradingVolume")),
            "inst": to_num(r.get("organPureBuyQuant")), "foreign": to_num(r.get("foreignerPureBuyQuant")),
            "indiv": to_num(r.get("individualPureBuyQuant")), "f_ratio": to_num(r.get("foreignerHoldRatio")),
        })
    out.sort(key=lambda x: x["date"], reverse=True)
    return out[:days]


# ---------------------------------------------------------------- 뉴스
def news(code, name, n=6):
    """종목 뉴스: 네이버 증권 → 실패 시 구글 뉴스 RSS."""
    items = []
    j = http_json(f"{MS}/news/stock/{code}", params={"pageSize": 20, "page": 1})
    if isinstance(j, list):
        for grp in j:
            for it in grp.get("items", []) if isinstance(grp, dict) else []:
                dtm = it.get("datetime", "")
                items.append({
                    "title": BeautifulSoup(it.get("title", ""), "lxml").get_text(),
                    "press": it.get("officeName"),
                    "time": f"{dtm[:4]}-{dtm[4:6]}-{dtm[6:8]} {dtm[8:10]}:{dtm[10:12]}" if len(dtm) >= 12 else dtm,
                    "url": f"https://n.news.naver.com/mnews/article/{it.get('officeId')}/{it.get('articleId')}",
                })
    key = re.sub(r"\s+", "", name)
    rel = [x for x in items if key in re.sub(r"\s+", "", x["title"])]
    items = rel  # 종목명이 제목에 있는 기사만 (시황 기사 등 무관한 기사 제외)
    if len(items) < 3:
        rss = http_get("https://news.google.com/rss/search",
                       params={"q": f'"{name}" 주가', "hl": "ko", "gl": "KR", "ceid": "KR:ko"})
        if rss:
            try:
                root = ET.fromstring(rss)
                for it in root.iter("item"):
                    t = it.findtext("title") or ""
                    press = (it.find("source").text if it.find("source") is not None else None)
                    try:
                        tm = parsedate_to_datetime(it.findtext("pubDate")).astimezone(KST).strftime("%Y-%m-%d %H:%M")
                    except (TypeError, ValueError):
                        tm = None
                    t = re.sub(r"\s-\s[^-]+$", "", t)
                    if key in re.sub(r"\s+", "", t) and all(t != x["title"] for x in items):
                        items.append({"title": t, "press": press, "time": tm, "url": it.findtext("link")})
            except ET.ParseError:
                pass
    items.sort(key=lambda x: x.get("time") or "", reverse=True)
    return items[:n]


# ---------------------------------------------------------------- 테마
def themes():
    """{no: {name, chg_pct, desc, stocks:[{code,name,reason}]}}. 네이버 증권 테마. 하루 캐시(등락률은 매 실행 갱신)."""
    path = CACHE / "themes.json"
    cached = load_json(path, {}) if cache_fresh(path, 20) else {}
    groups = []
    for page in range(1, 6):
        j = http_json(f"{MS}/stocks/theme", params={"page": page, "pageSize": 100})
        g = (j or {}).get("groups", [])
        groups.extend(g)
        if len(g) < 100:
            break
    out = {}
    for g in groups:
        no = str(g["no"])
        out[no] = {"name": g["name"], "chg_pct": to_num(g.get("changeRate")),
                   "rise": g.get("riseCount"), "fall": g.get("fallCount"),
                   "desc": (cached.get(no) or {}).get("desc"), "stocks": (cached.get(no) or {}).get("stocks", [])}
    need = [no for no, t in out.items() if not t["stocks"]]
    for no in need:
        j = http_json(f"{MS}/stocks/theme/{no}", params={"page": 1, "pageSize": 100})
        if not j:
            continue
        info = j.get("themeItemInfoMap") or {}
        out[no]["desc"] = j.get("themeDescription")
        out[no]["stocks"] = [{"code": x["itemCode"], "name": x["stockName"], "reason": info.get(x["itemCode"])}
                             for x in j.get("stocks", []) if x.get("stockEndType") == "stock"]
        time.sleep(0.1)
    log(f"테마 {len(out)}개 (구성종목 새로 받은 테마 {len(need)}개)")
    if need or not cached:
        save_json(path, out, compact=True)
    return out


def theme_index(th):
    idx = {}
    for no, t in th.items():
        for s in t["stocks"]:
            idx.setdefault(s["code"], []).append({"no": no, "name": t["name"], "chg_pct": t["chg_pct"],
                                                  "reason": s.get("reason")})
    return idx


# ---------------------------------------------------------------- 업종(동종업계)
_industry_list = None


def industries():
    global _industry_list
    if _industry_list is None:
        _industry_list = {}
        for page in (1,):
            j = http_json(f"{MS}/stocks/industry", params={"page": page, "pageSize": 100})
            for g in (j or {}).get("groups", []):
                _industry_list[str(g["no"])] = {"name": g["name"], "chg_pct": to_num(g.get("changeRate")),
                                                "rise": g.get("riseCount"), "fall": g.get("fallCount"),
                                                "total": g.get("totalCount")}
    return _industry_list


def upjong_detail(no):
    """업종 등락률 + 구성 종목(거래대금 순)."""
    path = CACHE / "upjong" / f"{no}.json"
    if cache_fresh(path, 0.45):
        return load_json(path)
    meta = industries().get(str(no), {})
    j = http_json(f"{MS}/stocks/industry/{no}", params={"page": 1, "pageSize": 100})
    out = {"name": meta.get("name"), "chg_pct": meta.get("chg_pct"), "rise": meta.get("rise"),
           "fall": meta.get("fall"), "stocks": []}
    for x in (j or {}).get("stocks", []):
        if x.get("stockEndType") != "stock":
            continue
        out["stocks"].append({"code": x["itemCode"], "name": x["stockName"],
                              "price": to_num(x.get("closePrice")), "chg_pct": to_num(x.get("fluctuationsRatio")),
                              "amount": to_num(x.get("accumulatedTradingValueRaw")),
                              "mcap": to_num(x.get("marketValueRaw"))})
    save_json(path, out, compact=True)
    return out


# ---------------------------------------------------------------- 기업개요·매출구성·컨센서스 (FnGuide 데이터, 와이즈리포트 제공)
WISE = "https://navercomp.wisereport.co.kr/v2/company"
_wise = {"fails": 0, "fetched": 0}
WISE_MAX_PER_RUN = 70


def fnguide(code):
    """기업개요 등. 응답이 느린 사이트라 회당 수집 수·연속 실패를 제한하고 이전 캐시를 우선 사용."""
    path = CACHE / "fnguide" / f"{code}.json"
    old = load_json(path)
    if old is not None and (cache_fresh(path, 20) or _wise["fails"] >= 5 or _wise["fetched"] >= WISE_MAX_PER_RUN):
        return old
    if _wise["fails"] >= 5 or _wise["fetched"] >= WISE_MAX_PER_RUN:
        return None
    _wise["fetched"] += 1
    out = {"summary": [], "sales_mix": [], "consensus": None, "industry": None, "sector_per": None,
           "asof": None, "url": f"{WISE}/c1010001.aspx?cmp_cd={code}"}
    html = http_get(f"{WISE}/c1010001.aspx", params={"cmp_cd": code}, encoding="utf-8", timeout=12, retries=1)
    if not html:
        _wise["fails"] += 1
        return old
    _wise["fails"] = 0
    if html:
        s = BeautifulSoup(html, "lxml")
        out["summary"] = [li.get_text(" ", strip=True) for li in s.select(".cmp_comment li, ul.dot_cmp li")][:4]
        txt = s.select_one("#pArea") or s.select_one(".cmp-table")
        t = txt.get_text(" ", strip=True) if txt else ""
        m = re.search(r"WICS\s*:\s*([^\s].*?)\s+EPS", t)
        out["industry"] = m.group(1).strip() if m else None
        m = re.search(r"업종PER\s*([\d\.,\-]+)", t)
        out["sector_per"] = to_num(m.group(1)) if m else None
        m = re.search(r"기준\s*:\s*(\d{4}\.\d{2}\.\d{2})", s.get_text(" ", strip=True))
        out["asof"] = m.group(1) if m else None
        cons = s.select_one("#cTB15")
        if cons:
            tds = [td.get_text(strip=True) for td in cons.select("tr td")]
            nums = [to_num(x) for x in tds]
            if len(nums) >= 5 and any(n is not None for n in nums[:5]):
                out["consensus"] = {"opinion": nums[0], "target": nums[1], "eps": nums[2], "per": nums[3], "n": nums[4]}
    html = http_get(f"{WISE}/c1020001.aspx", params={"cmp_cd": code}, encoding="utf-8", timeout=12, retries=1)
    if html:
        s = BeautifulSoup(html, "lxml")
        for tbl in s.select("table"):
            label = (tbl.get("summary") or "") + " " + (tbl.find("caption").get_text() if tbl.find("caption") else "")
            if "매출" not in label or "구성" not in label:
                continue
            for tr in tbl.select("tbody tr"):
                cells = [c.get_text(" ", strip=True) for c in tr.select("th, td")]
                if len(cells) >= 2 and to_num(cells[-1]) is not None and cells[0]:
                    out["sales_mix"].append({"item": cells[0], "pct": to_num(cells[-1])})
            if out["sales_mix"]:
                break
    save_json(path, out, compact=True)
    return out
