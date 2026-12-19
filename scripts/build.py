"""오소리 국장 레이더 데이터 빌드: 10분마다 실행 → site/data/*.json 생성."""
import datetime as dt
import os
import re
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

import analyze
import dart
import market
from common import (CACHE, DATA, ROOT, LOG, cache_fresh, http_json, load_json, log, now_kst,
                    save_json, src, to_num, today_str)

RADAR_START = os.environ.get("RADAR_START", "20261201")
MOVERS_PER_SIDE = int(os.environ.get("MOVERS_PER_SIDE", "30"))
MAX_UNIVERSE = int(os.environ.get("MAX_UNIVERSE", "260"))
NEW_SUMMARIES_PER_RUN = int(os.environ.get("NEW_SUMMARIES_PER_RUN", "200"))


def parse_kr_money(s):
    """'425조 3,012억' -> 원."""
    if not s:
        return None
    s = s.replace(",", "").replace(" ", "")
    total, ok = 0, False
    for num, unit in re.findall(r"([\d\.]+)(조|억|만)?", s):
        mul = {"조": 1e12, "억": 1e8, "만": 1e4}.get(unit, 1)
        total += float(num) * mul
        ok = True
    return total if ok else None


def shares_from_dart(corp_code, today):
    """DART 주식총수 현황 (가장 최근 정기보고서). 하루 캐시."""
    path = CACHE / "shares" / f"{corp_code}.json"
    if cache_fresh(path, 24):
        return load_json(path)
    out = None
    for (y, q) in dart._quarter_list(today)[:3]:
        rk = {1: "Q1", 2: "H1", 3: "Q3", 4: "FY"}[q]
        j = dart._call("stockTotqySttus.json", corp_code=corp_code, bsns_year=str(y), reprt_code=dart.REPRT[rk])
        if not j:
            continue
        for r in j.get("list", []):
            if "합계" in (r.get("se") or "") or "보통주" in (r.get("se") or ""):
                issued = to_num(r.get("istc_totqy"))
                treasury = to_num(r.get("tesstk_co")) or 0
                if issued:
                    out = {"issued": issued, "treasury": treasury, "period": f"{y}.{q}Q",
                           "rcept_no": r.get("rcept_no")}
                    break
        if out:
            break
    save_json(path, out or {}, compact=True)
    return out


def next_earnings(today):
    last = dart._quarter_list(today)[0]
    y, q = last
    return {1: f"{y}-08-14 (반기보고서)", 2: f"{y}-11-14 (3분기 보고서)",
            3: f"{y+1}-03-31 (사업보고서, 4분기 포함)", 4: f"{y+1}-05-15 (1분기 보고서)"}[q]


# ====================================================================== 공시 레이더
def build_radar(corp_map, today):
    items = dart.disclosures(RADAR_START, today_str())
    radar, new_sum = [], 0
    for it in items:
        c = dart.classify(it["report_nm"])
        if not c:
            continue
        cat, risk = c
        d = {
            "rcept_no": it["rcept_no"], "corp_code": it["corp_code"], "code": it.get("stock_code"),
            "name": it["corp_name"], "market": {"Y": "코스피", "K": "코스닥"}.get(it["corp_cls"], ""),
            "title": re.sub(r"\s+", " ", it["report_nm"]).strip(), "date": it["rcept_dt"],
            "filer": it.get("flr_nm"), "rm": it.get("rm"), "cat": cat, "risk": risk,
            "url": dart.VIEWER.format(it["rcept_no"]),
        }
        cached = (CACHE / "summaries" / f"{it['rcept_no']}.json").exists()
        if cached or new_sum < NEW_SUMMARIES_PER_RUN:
            if not cached:
                new_sum += 1
            try:
                d["summary"] = dart.summary_for({**it}, cat)
            except Exception as e:  # noqa: BLE001
                log(f"요약 실패 {it['rcept_no']}: {e}")
        radar.append(d)
    radar.sort(key=lambda x: (x["date"], x["rcept_no"]), reverse=True)
    log(f"중요 공시 {len(radar)}건 (새 요약 {new_sum}건)")
    return radar


# ====================================================================== 종목 상세
def peers_from(integ, upj, code):
    out = []
    for p in (integ or {}).get("industryCompareInfo", []) or []:
        pc = p.get("itemCode")
        if pc and pc != code:
            out.append({"code": pc, "name": p.get("stockName"), "chg_pct": to_num(p.get("fluctuationsRatio")), "mcap": None})
    if not out and upj:
        cand = sorted([s for s in upj.get("stocks", []) if s.get("code") and s["code"] != code],
                      key=lambda s: -(s.get("mcap") or 0))[:5]
        out = [{"code": s["code"], "name": s["name"], "chg_pct": s.get("chg_pct"), "mcap": None} for s in cand]
    return out[:5]


_integ_cache = {}


def integ_cached(code):
    if code in _integ_cache:
        return _integ_cache[code]
    path = CACHE / "integ" / f"{code}.json"
    j = load_json(path) if cache_fresh(path, 0.45) else None
    if j is None:
        j = market.integration(code)
        if j:
            save_json(path, j, compact=True)
    _integ_cache[code] = j
    return j


def stock_detail(code, name, corp_map, theme_idx, radar_by_code, today):
    S = {
        "naver": src("네이버 증권", f"https://m.stock.naver.com/domestic/stock/{code}/total"),
        "naver_flow": src("네이버 증권 투자자별 매매동향", f"https://m.stock.naver.com/domestic/stock/{code}/investor"),
        "naver_chart": src("네이버 증권 일봉", f"https://m.stock.naver.com/fchart/domestic/stock/{code}"),
        "naver_theme": src("네이버 증권 테마", "https://m.stock.naver.com/domestic/theme"),
        "naver_upjong": src("네이버 증권 업종", None),
        "fnguide": src("FnGuide 기업정보(와이즈리포트)", f"https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd={code}"),
        "dart_fin": src("DART 정기보고서 재무제표(OpenAPI)", None),
        "dart_list": src("DART 공시목록", None),
        "rule": src("자본시장법 정기보고서 제출기한", None),
    }
    s = {"code": code, "name": name, "sources": S, "built_at": now_kst().strftime("%Y-%m-%d %H:%M")}
    cinfo = corp_map.get(code) or {}
    s["corp_code"] = cinfo.get("corp_code")
    if s["corp_code"]:
        S["dart_list"]["url"] = f"https://dart.fss.or.kr/dsab007/main.do?option=corp&textCrpNm={name}"

    b = market.basic(code) or {}
    integ = integ_cached(code) or {}
    s["market"] = (b.get("stockExchangeType") or {}).get("nameKor") or (b.get("stockExchangeType") or {}).get("name")
    s["price"] = to_num(b.get("closePrice"))
    s["chg_pct"] = to_num(b.get("fluctuationsRatio"))
    s["traded_at"] = b.get("localTradedAt")
    s["market_status"] = b.get("marketStatus")
    S["naver"]["asof"] = (b.get("localTradedAt") or "")[:16].replace("T", " ")
    s["naver_per"] = market.total_info(integ, "per")
    s["naver_pbr"] = market.total_info(integ, "pbr")
    s["naver_f_rate"] = market.total_info(integ, "foreignRate")
    s["dividend_yield"] = market.total_info(integ, "dividendYieldRatio")

    # 차트
    rows = market.daily(code)
    s["chart"] = analyze.chart_analysis(rows)
    if s["chart"]:
        S["naver_chart"]["asof"] = s["chart"]["asof"]
        if s["price"] is None:
            s["price"] = s["chart"]["last"]
    # 수급
    s["flow"] = analyze.flow_analysis(market.investor_flow(code, 20))
    if s["flow"]:
        S["naver_flow"]["asof"] = s["flow"]["to"]
    # 주식수·시총 (DART 주식총수 × 현재가)
    sh = shares_from_dart(s["corp_code"], today) if s["corp_code"] else None
    s["shares"] = sh["issued"] - (sh.get("treasury") or 0) if sh and sh.get("issued") else None
    s["shares_info"] = sh
    if sh and sh.get("issued") and s["price"]:
        s["mcap"] = sh["issued"] * s["price"]
        s["mcap_src"] = f"DART 발행주식총수({sh['period']}) × 현재가"
    else:
        s["mcap"] = parse_kr_money(market.total_info(integ, "marketValue"))
        s["mcap_src"] = "네이버 증권"
    # 재무
    if s["corp_code"]:
        q = dart.quarterly(s["corp_code"], today)
        s["fin"] = analyze.fin_analysis(q, s["mcap"])
        if s["fin"] and s["fin"]["table"]:
            t0 = next((r for r in s["fin"]["table"] if not r.get("missing")), None)
            if t0:
                S["dart_fin"]["asof"] = f"{t0['period']} 보고서"
                S["dart_fin"]["url"] = dart.VIEWER.format(t0["rcept_no"]) if t0.get("rcept_no") else None
        start2y = (today - dt.timedelta(days=730)).strftime("%Y%m%d")
        s["capital_events"] = dart.recent_capital_events(s["corp_code"], start2y, today_str())
    s["next_earnings"] = next_earnings(today)
    # 테마·업종·동종
    s["themes"] = sorted(theme_idx.get(code, []), key=lambda t: -(t.get("chg_pct") or -999))
    S["naver_theme"]["asof"] = now_kst().strftime("%Y-%m-%d")
    ind = (integ or {}).get("industryCode")
    s["upjong"] = market.upjong_detail(ind) if ind else None
    s["upjong_name"] = (s["upjong"] or {}).get("name")
    if ind:
        S["naver_upjong"]["url"] = f"https://m.stock.naver.com/domestic/industry/{ind}"
        S["naver_upjong"]["asof"] = now_kst().strftime("%Y-%m-%d %H:%M")
    peers = peers_from(integ, s["upjong"], code)
    for p in peers:
        pj = integ_cached(p["code"]) or {}
        p["per"] = to_num(market.total_info(pj, "per"))
        p["pbr"] = to_num(market.total_info(pj, "pbr"))
        if p.get("mcap") is None:
            p["mcap"] = parse_kr_money(market.total_info(pj, "marketValue"))
    s["peers"] = peers
    s["fnguide"] = market.fnguide(code)
    S["fnguide"]["asof"] = (s["fnguide"] or {}).get("asof")
    s["news"] = market.news(code, name)
    s["disclosures"] = radar_by_code.get(code, [])[:20]
    report, verdict = analyze.build_report(s)
    s["report"] = report
    s["verdict"] = verdict
    # 한줄 해석 (AI 추론)
    bits = []
    if s["chart"]:
        bits.append(s["chart"]["comment"])
    if s["flow"]:
        bits.append(s["flow"]["comment"])
    s["one_line"] = " / ".join(bits) if bits else None
    # 단기·장기 리스크는 리포트의 하방 리스크와 동일
    s["risks"] = report.get("하방 리스크")
    return s


def summarize_for_index(s):
    ch = s.get("chart") or {}
    return {"code": s["code"], "name": s["name"], "market": s.get("market"), "price": s.get("price"),
            "chg_pct": s.get("chg_pct"), "verdict": s.get("verdict"), "from_high_pct": ch.get("from_high_pct")}


# ====================================================================== 메인
def main():
    t0 = time.time()
    if not dart.KEY:
        log("DART_API_KEY가 없습니다. 공시·재무 데이터 없이 진행합니다.")
    today = now_kst().date()
    (DATA / "stocks").mkdir(parents=True, exist_ok=True)
    corp_map = dart.corp_codes() if dart.KEY else {}
    log(f"상장사 고유번호 {len(corp_map)}개")

    radar = build_radar(corp_map, today) if dart.KEY else []
    if dart.DOWN:  # DART 접속 실패 시 지난 실행의 레이더를 유지 (빈 화면 방지)
        prev = load_json(DATA / "radar.json", []) or []
        if len(prev) > len(radar):
            log(f"DART 접속 실패로 지난 공시 레이더 {len(prev)}건을 유지합니다")
            radar = prev
    radar_by_code = {}
    for d in radar:
        if d.get("code"):
            radar_by_code.setdefault(d["code"], []).append(d)

    rise = sorted(market.movers("rise"), key=lambda x: -(x["chg_pct"] or 0))[:MOVERS_PER_SIDE]
    fall = sorted(market.movers("fall"), key=lambda x: (x["chg_pct"] or 0))[:MOVERS_PER_SIDE]
    log(f"상승 {len(rise)} / 하락 {len(fall)}")

    th = market.themes()
    theme_idx = market.theme_index(th)

    # 상세 데이터 대상 종목
    def read_codes(fname):
        f, out = ROOT / fname, []
        if f.exists():
            for line in f.read_text(encoding="utf-8").splitlines():
                m = re.match(r"\s*([0-9A-Z]{6})\b", line)
                if m and m.group(1) not in out:
                    out.append(m.group(1))
        return out
    watch = read_codes("watchlist.txt")            # 기본 관심종목 (처음 접속한 사람에게도 표시)
    extra = read_codes("analyze_extra.txt")        # 오소리가 ☆로 추가해 '상세 분석에 반영'한 종목 (분석만)
    names = {}
    for x in rise + fall:
        names[x["code"]] = x["name"]
    universe = [x["code"] for x in rise + fall]
    for c in watch + extra:
        universe.append(c)
    recent_cut = (today - dt.timedelta(days=4)).strftime("%Y%m%d")
    for d in radar:
        if d.get("code") and (d["risk"] in ("high", "mid") or d["date"] >= recent_cut):
            universe.append(d["code"])
            names.setdefault(d["code"], d["name"])
    for c in watch + extra:
        if c not in names:
            names[c] = (corp_map.get(c) or {}).get("corp_name") or c
    seen, uni = set(), []
    for c in universe:
        if c not in seen:
            seen.add(c)
            uni.append(c)
    uni = uni[:MAX_UNIVERSE]
    log(f"상세 분석 대상 {len(uni)}종목")

    details = {}
    budget_end = t0 + int(os.environ.get("TIME_BUDGET_SEC", "780"))

    def guarded(c):
        if time.time() > budget_end:
            old = load_json(DATA / "stocks" / f"{c}.json")
            if old:
                return old
            raise TimeoutError("시간 예산 초과로 건너뜀")
        return stock_detail(c, names.get(c, c), corp_map, theme_idx, radar_by_code, today)

    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(guarded, c): c for c in uni}
        for f in as_completed(futs):
            c = futs[f]
            try:
                s = f.result()
                details[c] = s
                save_json(DATA / "stocks" / f"{c}.json", s, compact=True)
            except TimeoutError:
                pass
            except Exception:  # noqa: BLE001
                log(f"종목 {c} 실패: {traceback.format_exc(limit=2)}")

    # 이슈 피드
    def feed_item(x, side):
        s = details.get(x["code"], {})
        news = s.get("news") or []
        today_s = now_kst().strftime("%Y-%m-%d")
        disc = [d for d in radar_by_code.get(x["code"], []) if d["date"] >= recent_cut]
        ths = s.get("themes") or []
        top_theme = (ths[0] if side == "up" else ths[-1]) if ths else None
        return {
            "code": x["code"], "name": x["name"], "market": x["market"], "chg_pct": x["chg_pct"],
            "price": x["price"], "volume": x["volume"], "side": side,
            "limit": "상한가" if (x["chg_pct"] or 0) >= 29.5 else "하한가" if (x["chg_pct"] or 0) <= -29.5 else None,
            "headline": news[0] if news else None,
            "headline_today": bool(news and (news[0].get("time") or "").startswith(today_s)),
            "extra": {"theme": top_theme["name"], "chg_pct": top_theme["chg_pct"]} if top_theme else None,
            "disclosure": disc[0] if disc else None,
            "news2": news[1] if len(news) > 1 else None,
            "has_detail": x["code"] in details,
        }

    feed = {"rise": [feed_item(x, "up") for x in rise], "fall": [feed_item(x, "down") for x in fall],
            "source": {"name": "네이버 증권 상승·하락 종목 / 종목 뉴스 / DART", "url": "https://m.stock.naver.com/domestic/ranking/up"}}

    # 테마 (오늘 등락 상위·하위)
    tl = [{"no": no, "name": t["name"], "chg_pct": t["chg_pct"], "desc": t.get("desc"), "rise": t.get("rise"), "fall": t.get("fall"),
           "stocks": [{"code": x["code"], "name": x["name"], "has_detail": x["code"] in details} for x in t["stocks"]]}
          for no, t in th.items()]
    tl.sort(key=lambda t: -(t["chg_pct"] if t["chg_pct"] is not None else -999))

    search = [{"c": k, "n": v["corp_name"], "d": 1 if k in details else 0} for k, v in corp_map.items()]
    if not search:
        search = [{"c": k, "n": names.get(k, k), "d": 1} for k in details]

    calls = dart.save_call_count() if dart.KEY else {}
    now = now_kst()
    meta = {
        "updated_at": now.strftime("%Y-%m-%d %H:%M"), "radar_from": RADAR_START, "radar_to": today_str(),
        "counts": {"rise": len(rise), "fall": len(fall), "radar": len(radar), "details": len(details)},
        "elapsed_sec": round(time.time() - t0), "dart_key": bool(dart.KEY), "app_version": (os.environ.get("GITHUB_SHA") or "")[:7] or None,
        "dart_calls": {"run": calls.get("run"), "today": calls.get("n")},
        "index": {c: summarize_for_index(s) for c, s in details.items()},
        "watchlist": [{"code": c, "name": names.get(c, c)} for c in watch],
        "owner_extra": [{"code": c, "name": names.get(c, c)} for c in extra],
        "log_tail": LOG[-30:],
    }
    save_json(DATA / "feed.json", feed, compact=True)
    save_json(DATA / "radar.json", radar, compact=True)
    save_json(DATA / "themes.json", tl, compact=True)
    save_json(DATA / "search.json", search, compact=True)
    try:  # 전 종목 현재가·등락률 (상세 분석 대상이 아닌 관심종목용)
        quotes = market.all_quotes()
        if quotes:
            save_json(DATA / "quotes.json", {"asof": now.strftime("%Y-%m-%d %H:%M"), "src": "네이버 증권", "q": quotes}, compact=True)
        log(f"전 종목 시세 {len(quotes)}개")
    except Exception as e:  # noqa: BLE001
        log(f"전 종목 시세 실패: {e}")
    save_json(DATA / "meta.json", meta, compact=True)
    # 이번 실행에서 빠진 오래된 종목 파일 정리 (3일 이상)
    for p in (DATA / "stocks").glob("*.json"):
        if p.stem not in details and time.time() - p.stat().st_mtime > 3 * 86400:
            p.unlink()
    log(f"완료: {meta['counts']} {meta['elapsed_sec']}초")


if __name__ == "__main__":
    sys.exit(main())
