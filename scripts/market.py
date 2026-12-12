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
    """kind: 'rise' | 'fall'. 코스피+코스닥 전체 (네이버 증권 상승/하락 페이지)."""
    out = []
    for sosok, market in ((0, "KOSPI"), (1, "KOSDAQ")):
        s = _soup(f"{NF}/sise/sise_{kind}.naver", params={"sosok": sosok})
        if not s:
            continue
        table = s.select_one("table.type_2")
        if not table:
            continue
        for tr in table.select("tr"):
            a = tr.select_one("a.tltle")
            tds = tr.select("td")
            if not a or len(tds) < 6:
                continue
            code = re.search(r"code=(\d{6})", a["href"])
            if not code:
                continue
            out.append({
                "code": code.group(1), "name": a.get_text(strip=True), "market": market,
                "price": to_num(tds[2].get_text()), "chg_pct": to_num(tds[4].get_text()),
                "volume": to_num(tds[5].get_text()),
            })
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
    """최근 거래일 기관·외국인 순매매량, 외국인 보유율 (네이버 '외국인·기관' 탭)."""
    out = []
    page = 1
    while len(out) < days and page <= 3:
        s = _soup(f"{NF}/item/frgn.naver", params={"code": code, "page": page})
        if not s:
            break
        tables = s.select("table.type2")
        if len(tables) < 2:
            break
        for tr in tables[1].select("tr"):
            tds = [td.get_text(strip=True) for td in tr.select("td")]
            if len(tds) < 9 or not re.match(r"\d{4}\.\d{2}\.\d{2}", tds[0]):
                continue
            out.append({
                "date": tds[0], "close": to_num(tds[1]), "chg_pct": to_num(tds[3]),
                "volume": to_num(tds[4]), "inst": to_num(tds[5]), "foreign": to_num(tds[6]),
                "f_hold": to_num(tds[7]), "f_ratio": to_num(tds[8]),
            })
        page += 1
    return out[:days]


# ---------------------------------------------------------------- 뉴스
def news(code, name, n=6):
    """종목 뉴스: 네이버 증권 → 실패 시 구글 뉴스 RSS."""
    items = []
    j = http_json(f"{MS}/news/stock/{code}", params={"pageSize": n, "page": 1})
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
    if not items:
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
                    items.append({"title": re.sub(r"\s-\s[^-]+$", "", t), "press": press, "time": tm,
                                  "url": it.findtext("link")})
            except ET.ParseError:
                pass
    items.sort(key=lambda x: x.get("time") or "", reverse=True)
    return items[:n]


# ---------------------------------------------------------------- 테마
def themes():
    """{theme_no: {name, chg_pct, stocks:[{code,name,reason}]}} + 종목→테마 역인덱스. 하루 캐시."""
    path = CACHE / "themes.json"
    if cache_fresh(path, 20):
        return load_json(path, {})
    out = {}
    for page in range(1, 10):
        s = _soup(f"{NF}/sise/theme.naver", params={"page": page})
        if not s:
            break
        rows = s.select("table.type_1 tr")
        found = 0
        for tr in rows:
            a = tr.select_one("td.col_type1 a")
            if not a:
                continue
            no = re.search(r"no=(\d+)", a["href"])
            tds = tr.select("td")
            if no:
                out[no.group(1)] = {"name": a.get_text(strip=True),
                                    "chg_pct": to_num(tds[1].get_text()) if len(tds) > 1 else None,
                                    "stocks": []}
                found += 1
        if not found:
            break
    log(f"테마 {len(out)}개")
    for no, th in out.items():
        s = _soup(f"{NF}/sise/sise_group_detail.naver", params={"type": "theme", "no": no})
        if not s:
            continue
        for tr in s.select("table.type_5 tr"):
            a = tr.select_one("div.name_area a")
            if not a:
                continue
            code = re.search(r"code=(\d{6})", a["href"])
            info = tr.select_one("div.info_layer p.info_txt")
            if code:
                th["stocks"].append({"code": code.group(1), "name": a.get_text(strip=True),
                                     "reason": info.get_text(" ", strip=True) if info else None})
        time.sleep(0.15)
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
def upjong_of(code):
    """종목의 네이버 업종 번호·이름 (종목 메인 페이지 '동일업종' 링크)."""
    s = _soup(f"{NF}/item/main.naver", params={"code": code})
    if not s:
        return None, None
    a = s.select_one('a[href*="sise_group_detail.naver?type=upjong"]')
    if not a:
        return None, None
    no = re.search(r"no=(\d+)", a["href"])
    return (no.group(1) if no else None), a.get_text(strip=True)


def upjong_detail(no):
    path = CACHE / "upjong" / f"{no}.json"
    if cache_fresh(path, 0.45):
        return load_json(path)
    s = _soup(f"{NF}/sise/sise_group_detail.naver", params={"type": "upjong", "no": no})
    if not s:
        return None
    out = {"chg_pct": None, "stocks": []}
    head = s.select_one("table.type_1 td.number span, table.type_1 em")
    if head:
        out["chg_pct"] = to_num(head.get_text())
    for tr in s.select("table.type_5 tr"):
        a = tr.select_one("div.name_area a")
        tds = tr.select("td")
        if not a or len(tds) < 8:
            continue
        code = re.search(r"code=(\d{6})", a["href"])
        out["stocks"].append({"code": code.group(1) if code else None, "name": a.get_text(strip=True),
                              "price": to_num(tds[1].get_text()), "chg_pct": to_num(tds[3].get_text()),
                              "amount_mil": to_num(tds[7].get_text())})
    save_json(path, out, compact=True)
    return out


# ---------------------------------------------------------------- 기업개요·매출구성·컨센서스 (FnGuide)
def fnguide(code):
    path = CACHE / "fnguide" / f"{code}.json"
    if cache_fresh(path, 24):
        return load_json(path)
    out = {"summary": [], "sales_mix": [], "consensus": None, "industry": None}
    html = http_get("https://comp.fnguide.com/SVO2/ASP/SVD_Main.asp",
                    params={"pGB": 1, "gicode": f"A{code}", "MenuYn": "Y", "stkGb": 701}, encoding="utf-8")
    if html:
        s = BeautifulSoup(html, "lxml")
        out["summary"] = [li.get_text(" ", strip=True) for li in s.select("#bizSummaryContent li")]
        ind = s.select_one("p.stxt_group span.stxt1")
        out["industry"] = ind.get_text(" ", strip=True) if ind else None
        # 투자의견 컨센서스 표
        cons = s.select_one("#svdMainGrid9 table")
        if cons:
            tds = [td.get_text(strip=True) for td in cons.select("tbody td")]
            if len(tds) >= 5:
                out["consensus"] = {"opinion": to_num(tds[0]), "target": to_num(tds[1]),
                                    "eps": to_num(tds[2]), "per": to_num(tds[3]), "n": to_num(tds[4])}
    html = http_get("https://comp.fnguide.com/SVO2/ASP/SVD_Corp.asp",
                    params={"pGB": 1, "gicode": f"A{code}", "MenuYn": "Y", "stkGb": 701}, encoding="utf-8")
    if html:
        s = BeautifulSoup(html, "lxml")
        for h in s.find_all(string=re.compile("제품별 매출구성|주요제품 매출구성|매출구성")):
            tbl = h.find_parent().find_next("table") if h.find_parent() else None
            if not tbl:
                continue
            for tr in tbl.select("tbody tr"):
                cells = [c.get_text(" ", strip=True) for c in tr.select("th, td")]
                if len(cells) >= 2 and to_num(cells[-1]) is not None:
                    out["sales_mix"].append({"item": cells[0], "pct": to_num(cells[-1])})
            if out["sales_mix"]:
                break
    save_json(path, out, compact=True)
    return out
