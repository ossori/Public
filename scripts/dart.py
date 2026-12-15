"""DART OpenAPI 수집: 공시 목록, 주요사항 상세, 원문 요약, 재무제표."""
import datetime as dt
import io
import os
import re
import zipfile
import xml.etree.ElementTree as ET

from common import (CACHE, http_get, http_json, load_json, save_json, cache_fresh,
                    log, to_num, today_str)

API = "https://opendart.fss.or.kr/api"
KEY = os.environ.get("DART_API_KEY", "").strip()
VIEWER = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={}"


# 하루 호출 한도(개인 키 약 20,000건) 보호: 오늘 호출 수를 캐시에 기록하고 상한을 넘으면 호출을 멈춤
DAILY_CAP = int(os.environ.get("DART_DAILY_CAP", "15000"))
_COUNT_PATH = CACHE / "dart_calls.json"
_count = {"date": None, "n": 0, "run": 0, "capped": False}
LAST_STATUS = None
DOWN = False  # 이번 실행 중 DART 접속 실패 → 남은 DART 호출 생략 (시간 낭비 방지)


def _budget_ok():
    """호출 1건을 기록. 오늘 상한을 넘었으면 False."""
    day = today_str()
    if _count["date"] != day:
        saved = load_json(_COUNT_PATH, {}) or {}
        _count.update(date=day, n=saved.get("n", 0) if saved.get("date") == day else 0)
    if _count["n"] >= DAILY_CAP:
        if not _count["capped"]:
            log(f"DART 오늘 호출 {_count['n']}건으로 상한({DAILY_CAP}) 도달, 이번 실행은 DART 호출 생략")
            _count["capped"] = True
        return False
    _count["n"] += 1
    _count["run"] += 1
    return True


def save_call_count():
    if _count["date"]:
        save_json(_COUNT_PATH, {"date": _count["date"], "n": _count["n"]})
        log(f"DART 호출: 이번 실행 {_count['run']}건, 오늘 누적 {_count['n']}건 (상한 {DAILY_CAP})")
    return dict(_count)


def _call(endpoint, **params):
    global LAST_STATUS, DOWN
    LAST_STATUS = None
    if DOWN or not _budget_ok():
        return None
    params["crtfc_key"] = KEY
    j = http_json(f"{API}/{endpoint}", params=params)
    if not j:
        if not DOWN:
            log("DART 접속 실패: 이번 실행의 나머지 DART 호출은 건너뛰고 이전 데이터를 사용합니다")
        DOWN = True
        return None
    status = LAST_STATUS = j.get("status")
    if status == "000":
        return j
    if status != "013":  # 013 = 조회된 데이터 없음
        log(f"DART {endpoint} status={status} {j.get('message')}")
    return None


# ---------------------------------------------------------------- 고유번호
def corp_codes():
    """stock_code -> {corp_code, corp_name}. 하루 1회 갱신."""
    path = CACHE / "corp_codes.json"
    if cache_fresh(path, 24):
        return load_json(path, {})
    if not _budget_ok():
        return load_json(path, {}) or {}
    global DOWN
    raw = http_get(f"{API}/corpCode.xml", params={"crtfc_key": KEY}, binary=True, timeout=60)
    if not raw:
        DOWN = True
        log("DART 접속 실패(고유번호): 이번 실행의 DART 호출은 건너뜁니다")
        return load_json(path, {})
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            xml = z.read(z.namelist()[0])
    except zipfile.BadZipFile:
        log("corpCode.xml zip 아님 (키 확인 필요)")
        return load_json(path, {})
    out = {}
    for el in ET.fromstring(xml).iter("list"):
        sc = (el.findtext("stock_code") or "").strip()
        if sc:
            out[sc] = {"corp_code": el.findtext("corp_code"), "corp_name": el.findtext("corp_name")}
    save_json(path, out, compact=True)
    return out


# ---------------------------------------------------------------- 공시 분류
# (카테고리, 위험도, 제목 패턴) — 위에서부터 먼저 걸리는 규칙 적용
RULES = [
    ("위험", "high", r"상장폐지|상장적격성|관리종목|매매거래정지|거래정지|불성실공시|투자주의환기|감사의견|의견거절|부적정|한정|회생절차|파산|해산|부도|횡령|배임|영업정지|자본잠식|감사보고서제출지연|기한의이익상실"),
    ("소송", "mid", r"소송|가처분|판결"),
    ("위험", "mid", r"투자유의|투자경고|투자위험|단기과열|조회공시요구"),
    ("자금조달", "mid", r"유상증자|전환사채|신주인수권부사채|교환사채|전환청구권행사|신주인수권행사|교환청구권행사|전환가액의조정|행사가액의조정|조건부자본증권"),
    ("감자", "high", r"감자결정|자본감소"),
    ("최대주주", "mid", r"최대주주변경|최대주주등소유주식변동|경영권|주식담보제공"),
    ("실적", "info", r"영업\(잠정\)실적|잠정실적|매출액또는손익구조|손익구조30%|손익구조15%|분기보고서|반기보고서|사업보고서"),
    ("배당", "good", r"배당"),
    ("자사주", "good", r"자기주식|자사주"),
    ("무상증자", "good", r"무상증자|주식배당"),
    ("계약·수주", "good", r"단일판매|공급계약|수주"),
    ("투자·M&A", "info", r"타법인주식|출자증권|양수|양도|합병|분할|영업양수|유형자산취득|신규시설투자"),
    ("기타 주요", "info", r"주요사항보고서|조회공시|풍문|해명|투자판단관련|특허|임상|품목허가"),
]
# 잡음: 기계적·반복 공시
NOISE = re.compile(
    r"임원ㆍ주요주주특정증권등소유상황보고서|주식등의대량보유상황보고서|특수관계인|"
    r"증권발행실적보고서|투자설명서|일괄신고|대규모기업집단현황|기업설명회|IR개최|"
    r"공정공시\(장래사업|자기주식처분결과|주주총회소집|정관변경|의결권대리행사|"
    r"동일인등출자계열회사|기타경영사항\(자율공시\)\(.*IR|채권자에게 통지|"
    r"신탁계약해지결과|최대주주등소유주식변동신고서$|약정체결결과|파생상품거래|"
    r"증권신고서|합병등종료보고서|결산실적공시예고|주주명부폐쇄|기타시장안내|자기주식취득결과보고서|"
    r"자기주식처분결과|권리락|최종발행가액확정|청약결과|종속회사의주요경영사항|신탁계약체결|신탁계약해지|"
    r"전환청구권행사|신주인수권행사|교환청구권행사|매매거래정지해제|거래정지해제|만기전사채취득|"
    r"주식등의대량보유|임원ㆍ주요주주|정기주주총회결과|추가상장|변경상장|소액공모|"
    r"분기보고서|반기보고서|사업보고서|감사보고서제출$"
)


def classify(report_nm):
    nm = re.sub(r"\s+", "", report_nm)
    if NOISE.search(nm):
        return None
    correction = "기재정정" in nm or "첨부정정" in nm
    for cat, risk, pat in RULES:
        if re.search(pat, nm):
            # 결과·완료 성격의 자금조달 공시는 위험도 한 단계 낮춤
            if correction and risk != "high":
                return None  # 정정공시는 위험 신호만 남김
            if cat == "자금조달" and re.search(r"조정", nm):
                return cat, "low"
            return cat, risk
    return None


def _day_list(day):
    """하루치 코스피(Y)·코스닥(K) 공시 목록. 실패 시 None."""
    out = []
    for cls in ("Y", "K"):
        page = 1
        while True:
            j = _call("list.json", bgn_de=day, end_de=day, corp_cls=cls,
                      page_no=page, page_count=100)
            if not j:
                if LAST_STATUS == "013":  # 그날 공시 없음 (주말·휴일)
                    break
                return None
            out.extend(j.get("list", []))
            if page >= int(j.get("total_page", 1)):
                break
            page += 1
    return out


def disclosures(bgn_de, end_de):
    """기간 공시 목록. 지난 날짜는 다음 날 이후 한 번 받은 것을 캐시로 재사용하고,
    오늘 공시만 매번 새로 받아 DART 호출 수를 줄임."""
    out, fetched = [], 0
    d = dt.datetime.strptime(bgn_de, "%Y%m%d").date()
    end = dt.datetime.strptime(end_de, "%Y%m%d").date()
    today = today_str()
    while d <= end:
        day = d.strftime("%Y%m%d")
        path = CACHE / "dart_list" / f"{day}.json"
        cached = load_json(path)
        if cached and cached.get("fetched_on", "") > day:  # 그날이 끝난 뒤 받은 목록 = 확정
            out.extend(cached["list"])
        else:
            lst = _day_list(day)
            fetched += 1
            if lst is None:
                if cached:
                    out.extend(cached["list"])
            else:
                save_json(path, {"fetched_on": today, "list": lst}, compact=True)
                out.extend(lst)
        d += dt.timedelta(days=1)
    log(f"DART 공시 목록 {len(out)}건 ({bgn_de}~{end_de}, 새로 받은 날짜 {fetched}일)")
    return out


# ---------------------------------------------------------------- 3초 요약
DS005 = {
    "유상증자결정": ("piicDecsn.json", {
        "nstk_ostk_cnt": "신주(보통주) 수", "fv_ps": "1주당 액면가", "bfic_tisstk_ostk": "증자 전 보통주 총수",
        "fdpp_fclt": "시설자금", "fdpp_op": "운영자금", "fdpp_dtrp": "채무상환자금", "fdpp_ocsa": "타법인증권 취득",
        "fdpp_etc": "기타자금", "ic_mthn": "증자방식"}),
    "전환사채권발행결정": ("cvbdIsDecsn.json", {
        "bd_fta": "사채 권면총액", "bd_knd": "사채 종류", "bd_intr_ex": "표면이자율(%)", "bd_intr_sf": "만기이자율(%)",
        "bd_mtd": "만기일", "bdis_mthn": "발행방법", "cv_prc": "전환가액", "cvisstk_tisstk_vs": "주식총수 대비(%)",
        "cvrqpd_bgd": "전환청구 시작일", "cvrqpd_edd": "전환청구 종료일", "act_mktprcfl_cvprc_lwtrsprc": "리픽싱 최저가액"}),
    "신주인수권부사채권발행결정": ("bdwtIsDecsn.json", {
        "bd_fta": "사채 권면총액", "bd_intr_ex": "표면이자율(%)", "bd_mtd": "만기일", "bdis_mthn": "발행방법",
        "ex_prc": "행사가액", "nstk_isstk_tisstk_vs": "주식총수 대비(%)", "expd_bgd": "행사 시작일", "expd_edd": "행사 종료일"}),
    "교환사채권발행결정": ("exbdIsDecsn.json", {
        "bd_fta": "사채 권면총액", "bd_intr_ex": "표면이자율(%)", "bd_mtd": "만기일", "bdis_mthn": "발행방법",
        "ex_prc": "교환가액", "extg": "교환대상", "exrqpd_bgd": "교환청구 시작일"}),
    "무상증자결정": ("fricDecsn.json", {
        "nstk_ostk_cnt": "신주(보통주) 수", "nstk_asstd": "1주당 배정주식수", "nstk_dividen_dt": "배당기준일",
        "nstk_lstprd": "신주 상장예정일"}),
    "감자결정": ("crDecsn.json", {
        "crstk_ostk_cnt": "감자 보통주식수", "cr_rt_ostk": "감자비율(%)", "cr_mth": "감자방법", "cr_rs": "감자사유",
        "crsc_gmtsck_prd": "주총 예정일", "crsc_nstklstprd": "신주 상장예정일"}),
}

EASY = {
    "위험": "거래정지·상장폐지·불성실공시 등 투자자 보호 조치나 경영상 심각한 이벤트와 관련된 공시입니다. 사유와 기간을 반드시 원문에서 확인하세요.",
    "소송": "회사가 소송 당사자가 된 공시입니다. 청구금액이 자기자본 대비 얼마인지가 핵심입니다.",
    "자금조달": "새 주식이나 주식으로 바뀔 수 있는 채권을 발행해 돈을 모으는 공시입니다. 기존 주주 지분이 희석될 수 있습니다.",
    "감자": "자본금을 줄이는 공시입니다. 무상감자는 보통 결손 보전 목적이며 주가에 부담이 되는 경우가 많습니다.",
    "최대주주": "회사 최대주주(경영권) 지분에 변화가 생겼다는 공시입니다.",
    "실적": "회사 실적(매출·이익)을 알리는 공시입니다. 전년 같은 기간과 비교해 보세요.",
    "배당": "주주에게 배당을 지급한다는 공시입니다. 기준일까지 보유해야 받을 수 있습니다.",
    "자사주": "회사가 자기 주식을 사거나 소각·처분한다는 공시입니다. 취득·소각은 보통 주주가치 제고로 해석됩니다.",
    "무상증자": "주주에게 공짜로 주식을 나눠주는 공시입니다. 기업가치 자체는 변하지 않습니다.",
    "계약·수주": "회사가 판매·공급 계약을 맺었다는 공시입니다. 최근 매출액 대비 계약 규모가 핵심입니다.",
    "투자·M&A": "다른 회사 지분·자산을 사고팔거나 합병·분할하는 공시입니다.",
    "기타 주요": "투자 판단에 영향을 줄 수 있는 기타 주요 공시입니다.",
}


def ds005_detail(corp_code, report_nm, rcept_no, rcept_dt):
    nm = re.sub(r"\s+|\[.*?\]", "", report_nm)
    for key, (ep, fields) in DS005.items():
        if key in nm:
            j = _call(ep, corp_code=corp_code, bgn_de=rcept_dt, end_de=rcept_dt)
            if not j:
                return None
            for row in j.get("list", []):
                if row.get("rcept_no") == rcept_no:
                    items = []
                    for f, label in fields.items():
                        v = (row.get(f) or "").strip()
                        if v and v != "-":
                            items.append({"k": label, "v": v})
                    return items
    return None


_TAG = re.compile(r"<[^>]+>")


def document_keyvals(rcept_no, limit=8):
    """공시 원문(XML)의 표에서 '항목: 값' 쌍을 추출 (DART 원문만 사용)."""
    if DOWN or not _budget_ok():
        return None
    raw = http_get(f"{API}/document.xml", params={"crtfc_key": KEY, "rcept_no": rcept_no},
                   binary=True, timeout=40)
    if not raw:
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = sorted(z.namelist(), key=len)
            xml = z.read(names[0]).decode("utf-8", errors="ignore")
    except zipfile.BadZipFile:
        return None
    pairs = []
    for tr in re.findall(r"<TR[^>]*>(.*?)</TR>", xml, flags=re.S | re.I):
        cells = [re.sub(r"\s+", " ", _TAG.sub(" ", c)).strip()
                 for c in re.findall(r"<T[DHE][^>]*>(.*?)</T[DHE]>", tr, flags=re.S | re.I)]
        cells = [c for c in cells if c]
        if len(cells) >= 2 and 1 < len(cells[0]) <= 30 and not re.match(r"^[\d\.\-\s]+$", cells[0]):
            k = re.sub(r"^\d+\.\s*", "", cells[0])
            v = " ".join(cells[1:])[:160]
            if v and v not in ("-", "") and k not in [p["k"] for p in pairs]:
                pairs.append({"k": k, "v": v})
        if len(pairs) >= limit:
            break
    return pairs or None


def summary_for(item, cat):
    """3초 요약: DS005 구조화 데이터 우선, 없으면 원문 표 추출. 캐시됨."""
    path = CACHE / "summaries" / f"{item['rcept_no']}.json"
    cached = load_json(path)
    if cached is not None:
        return cached
    facts = ds005_detail(item["corp_code"], item["report_nm"], item["rcept_no"], item["rcept_dt"])
    how = "DART 주요사항보고서 API"
    if not facts:
        facts = document_keyvals(item["rcept_no"])
        how = "DART 공시 원문 표"
    out = {"facts": facts or [], "how": how if facts else None, "easy": EASY.get(cat)}
    save_json(path, out, compact=True)
    return out


# ---------------------------------------------------------------- 재무제표
REPRT = {"Q1": "11013", "H1": "11012", "Q3": "11014", "FY": "11011"}

ACC = {
    "revenue": (["ifrs-full_Revenue", "ifrs_Revenue"], ["매출액", "수익(매출액)", "영업수익", "매출"]),
    "op": (["dart_OperatingIncomeLoss"], ["영업이익", "영업이익(손실)", "영업손실"]),
    "ni": (["ifrs-full_ProfitLoss", "ifrs_ProfitLoss"], ["당기순이익", "당기순이익(손실)", "분기순이익", "반기순이익", "분기순이익(손실)", "반기순이익(손실)"]),
    "ni_owner": (["ifrs-full_ProfitLossAttributableToOwnersOfParent"], ["지배기업의 소유주에게 귀속되는 당기순이익", "지배기업 소유주지분"]),
    "pretax": (["ifrs-full_ProfitLossBeforeTax"], ["법인세비용차감전순이익"]),
    "tax": (["ifrs-full_IncomeTaxExpenseContinuingOperations"], ["법인세비용"]),
    "assets": (["ifrs-full_Assets"], ["자산총계"]),
    "liab": (["ifrs-full_Liabilities"], ["부채총계"]),
    "equity": (["ifrs-full_Equity"], ["자본총계"]),
    "equity_owner": (["ifrs-full_EquityAttributableToOwnersOfParent"], ["지배기업 소유주지분", "지배기업의 소유주에게 귀속되는 자본"]),
    "cash": (["ifrs-full_CashAndCashEquivalents"], ["현금및현금성자산"]),
    "ocf": (["ifrs-full_CashFlowsFromUsedInOperatingActivities"], ["영업활동현금흐름", "영업활동으로 인한 현금흐름"]),
    "capex_ppe": (["ifrs-full_PurchaseOfPropertyPlantAndEquipment"], ["유형자산의 취득"]),
    "capex_int": (["ifrs-full_PurchaseOfIntangibleAssets"], ["무형자산의 취득"]),
}
DEBT_PAT = re.compile(r"차입금|사채|리스부채")


def _pick(rows, key, sj_divs, field):
    ids, names = ACC[key]
    for r in rows:
        if r.get("sj_div") in sj_divs and r.get("account_id") in ids:
            v = to_num(r.get(field))
            if v is not None:
                return v
    for r in rows:
        if r.get("sj_div") in sj_divs and r.get("account_nm", "").replace(" ", "") in [n.replace(" ", "") for n in names]:
            v = to_num(r.get(field))
            if v is not None:
                return v
    return None


def _report(corp_code, year, rk):
    """한 보고서의 주요 계정 (연결 우선, 없으면 별도). 영구 캐시."""
    path = CACHE / "fin" / corp_code / f"{year}_{rk}.json"
    cached = load_json(path)
    if cached is not None:
        return cached or None
    res = {}
    for fs in ("CFS", "OFS"):
        j = _call("fnlttSinglAcntAll.json", corp_code=corp_code, bsns_year=year,
                  reprt_code=REPRT[rk], fs_div=fs)
        if not j:
            continue
        rows = j["list"]
        IS = ("IS", "CIS")
        is_field = "thstrm_amount"  # 분기/반기 IS: 3개월 금액, 연간: 연간 금액
        res = {
            "fs": fs, "rcept_no": rows[0].get("rcept_no"),
            "revenue": _pick(rows, "revenue", IS, is_field),
            "op": _pick(rows, "op", IS, is_field),
            "ni": _pick(rows, "ni", IS, is_field),
            "ni_owner": _pick(rows, "ni_owner", IS, is_field),
            "pretax": _pick(rows, "pretax", IS, is_field),
            "tax": _pick(rows, "tax", IS, is_field),
            "assets": _pick(rows, "assets", ("BS",), "thstrm_amount"),
            "liab": _pick(rows, "liab", ("BS",), "thstrm_amount"),
            "equity": _pick(rows, "equity", ("BS",), "thstrm_amount"),
            "equity_owner": _pick(rows, "equity_owner", ("BS",), "thstrm_amount"),
            "cash": _pick(rows, "cash", ("BS",), "thstrm_amount"),
            # 현금흐름표는 누적 금액
            "ocf_cum": _pick(rows, "ocf", ("CF",), "thstrm_amount"),
            "capex_ppe_cum": _pick(rows, "capex_ppe", ("CF",), "thstrm_amount"),
            "capex_int_cum": _pick(rows, "capex_int", ("CF",), "thstrm_amount"),
            "debt": sum(to_num(r.get("thstrm_amount")) or 0 for r in rows
                        if r.get("sj_div") == "BS" and DEBT_PAT.search(r.get("account_nm", ""))
                        and r.get("account_id", "").find("Abstract") < 0 and "합계" not in r.get("account_nm", "")),
        }
        if res["revenue"] is not None or res["op"] is not None:
            break
    save_json(path, res, compact=True)
    return res or None


def _quarter_list(today):
    """오늘 기준으로 제출 완료됐을 가능성이 높은 최근 분기 8개 [(year, q)] (최신순)."""
    y, m, d = today.year, today.month, today.day
    md = m * 100 + d
    # 법정 제출기한: Q1 5/15, H1 8/14, Q3 11/14, FY 3/31
    if md >= 1115:
        last = (y, 3)
    elif md >= 815:
        last = (y, 2)
    elif md >= 516:
        last = (y, 1)
    elif md >= 401:
        last = (y - 1, 4)
    else:
        last = (y - 1, 3)
    out = []
    yy, qq = last
    for _ in range(8):
        out.append((yy, qq))
        qq -= 1
        if qq == 0:
            yy, qq = yy - 1, 4
    return out


def quarterly(corp_code, today):
    """최근 분기별 손익/재무 (최대 8개, 최신순). Q4 = 연간 − 3분기 누적."""
    quarters = _quarter_list(today)
    reports = {}

    def rep(y, rk):
        if (y, rk) not in reports:
            reports[(y, rk)] = _report(corp_code, str(y), rk)
        return reports[(y, rk)]

    rows = []
    for (y, q) in quarters:
        rk = {1: "Q1", 2: "H1", 3: "Q3", 4: "FY"}[q]
        r = rep(y, rk)
        if not r:
            rows.append({"period": f"{y}.{q}Q", "missing": True})
            continue
        row = {"period": f"{y}.{q}Q", "fs": r["fs"], "rcept_no": r.get("rcept_no")}
        flow = ("revenue", "op", "ni", "ni_owner", "pretax", "tax")
        if q == 4:
            # 연간 - (Q1+H1+Q3 3개월 금액) = 4분기
            parts = [rep(y, k) for k in ("Q1", "H1", "Q3")]
            for f in flow:
                if r.get(f) is None or any(p is None or p.get(f) is None for p in parts):
                    row[f] = None
                else:
                    row[f] = r[f] - sum(p[f] for p in parts)
        else:
            for f in flow:
                row[f] = r.get(f)
        for f in ("assets", "liab", "equity", "equity_owner", "cash", "debt"):
            row[f] = r.get(f)
        # 현금흐름: 누적 차감으로 분기 금액
        prev_rk = {1: None, 2: "Q1", 3: "H1", 4: "Q3"}[q]
        prev = rep(y, prev_rk) if prev_rk else None
        for f in ("ocf", "capex_ppe", "capex_int"):
            cur = r.get(f + "_cum")
            if q == 1:
                row[f] = cur
            elif cur is not None and prev and prev.get(f + "_cum") is not None:
                row[f] = cur - prev[f + "_cum"]
            else:
                row[f] = None
        rows.append(row)
    return rows


def recent_capital_events(corp_code, bgn_de, end_de):
    """최근 2년 CB/BW/EB/유상증자/감자 공시 (위험 탐지). 하루 캐시."""
    path = CACHE / "capital" / f"{corp_code}.json"
    if cache_fresh(path, 24):
        return load_json(path, [])
    out = []
    page = 1
    while page <= 5:
        j = _call("list.json", corp_code=corp_code, bgn_de=bgn_de, end_de=end_de,
                  pblntf_ty="B", page_no=page, page_count=100)
        if not j:
            break
        for it in j.get("list", []):
            nm = it["report_nm"]
            if re.search(r"전환사채|신주인수권부사채|교환사채|유상증자|감자", nm):
                out.append({"date": it["rcept_dt"], "title": nm.strip(),
                            "url": VIEWER.format(it["rcept_no"])})
        if page >= int(j.get("total_page", 1)):
            break
        page += 1
    save_json(path, out, compact=True)
    return out
