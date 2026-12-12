"""수집 데이터 → 지표 계산 → 분석 리포트 (사실/시장전망/AI추론 구분, 출처·기준일 포함).

원칙: 데이터가 없으면 수치를 만들지 않는다(None → 화면에서 '데이터 없음').
'AI 추론' 항목은 아래 규칙에 따라 자동으로 판정한 해석이며, 근거 수치를 함께 적는다.
"""
import re
import statistics as st

from common import to_num

F, O, A = "fact", "outlook", "ai"   # 확인된 사실 / 시장 전망 / AI 추론


def pct(a, b):
    if a is None or b is None or b == 0:
        return None
    return (a - b) / abs(b) * 100


def r1(x, n=1):
    return None if x is None else round(x, n)


def _sum(vals):
    return None if any(v is None for v in vals) else sum(vals)


def fmt_won(v):
    """원 단위 → '1.2조', '345억'."""
    if v is None:
        return "데이터 없음"
    a = abs(v)
    s = "-" if v < 0 else ""
    if a >= 1e12:
        return f"{s}{a/1e12:,.2f}조"
    if a >= 1e8:
        return f"{s}{a/1e8:,.0f}억"
    return f"{s}{a:,.0f}원"


def fmt_pct(v, sign=True):
    if v is None:
        return "데이터 없음"
    return f"{v:+.1f}%" if sign else f"{v:.1f}%"


# ================================================================ 차트
def ma(closes, n):
    return sum(closes[-n:]) / n if len(closes) >= n else None


def chart_analysis(rows):
    if len(rows) < 20:
        return None
    dates = [r[0] for r in rows]
    closes = [r[4] for r in rows]
    vols = [r[5] for r in rows]
    last = closes[-1]
    w = rows[-250:]  # 약 52주
    hi = max(r[2] for r in w)
    lo = min(r[3] for r in w)
    hi_date = next(r[0] for r in w if r[2] == hi)
    lo_date = next(r[0] for r in w if r[3] == lo)
    m5, m20, m60, m120 = ma(closes, 5), ma(closes, 20), ma(closes, 60), ma(closes, 120)
    aligned = None
    if None not in (m5, m20, m60, m120):
        if m5 > m20 > m60 > m120:
            aligned = "정배열"
        elif m5 < m20 < m60 < m120:
            aligned = "역배열"
        else:
            aligned = "혼조"
    # 60일 추세: 선형회귀 기울기 → 60일 환산 변화율
    trend = None
    if len(closes) >= 60:
        ys = closes[-60:]
        xs = list(range(60))
        xm, ym = st.mean(xs), st.mean(ys)
        slope = sum((x - xm) * (y - ym) for x, y in zip(xs, ys)) / sum((x - xm) ** 2 for x in xs)
        t_pct = slope * 59 / ym * 100
        label = "상승 추세" if t_pct > 8 else "하락 추세" if t_pct < -8 else "횡보"
        trend = {"pct": r1(t_pct), "label": label, "chg60": r1(pct(last, closes[-60]))}
    # 박스권: 최근 60일 고저폭이 20% 이내이면 박스권으로 판단
    box = None
    if len(rows) >= 60:
        bh = max(r[2] for r in rows[-60:])
        bl = min(r[3] for r in rows[-60:])
        width = (bh - bl) / bl * 100 if bl else None
        pos = (last - bl) / (bh - bl) * 100 if bh > bl else None
        box = {"high": bh, "low": bl, "width_pct": r1(width), "pos_pct": r1(pos),
               "is_box": width is not None and width <= 20,
               "breakout": "상단 돌파 시도" if pos is not None and pos >= 95 else
                           "하단 이탈 위험" if pos is not None and pos <= 5 else None}
    v5 = sum(vols[-5:]) / 5
    v20 = sum(vols[-20:]) / 20
    amt20 = sum(r[4] * r[5] for r in rows[-20:]) / 20
    vol = {"avg5": round(v5), "avg20": round(v20), "ratio": r1(v5 / v20 * 100 if v20 else None),
           "label": "거래량 급증" if v20 and v5 / v20 >= 2 else "거래량 증가" if v20 and v5 / v20 >= 1.2
           else "거래량 감소" if v20 and v5 / v20 <= 0.7 else "평균 수준",
           "amount20_avg": round(amt20)}
    ret = {k: r1(pct(last, closes[-n - 1])) if len(closes) > n else None
           for k, n in (("d1", 1), ("d5", 5), ("d20", 20), ("d60", 60), ("d120", 120))}
    from_hi = pct(last, hi)
    pos52 = (last - lo) / (hi - lo) * 100 if hi > lo else None
    # 한줄 해석 (AI 추론)
    bits = []
    if pos52 is not None:
        bits.append("52주 고점권" if pos52 >= 85 else "52주 저점권" if pos52 <= 15 else "52주 범위 중간")
    if aligned:
        bits.append(f"이평선 {aligned}")
    if trend:
        bits.append(f"60일 {trend['label']}")
    if box and box["is_box"]:
        bits.append("박스권" + (f"({box['breakout']})" if box["breakout"] else ""))
    bits.append(vol["label"])
    return {
        "asof": dates[-1], "last": last, "high52": hi, "high52_date": hi_date, "low52": lo, "low52_date": lo_date,
        "from_high_pct": r1(from_hi), "pos52_pct": r1(pos52),
        "ma": {"5": r1(m5, 0), "20": r1(m20, 0), "60": r1(m60, 0), "120": r1(m120, 0)}, "aligned": aligned,
        "trend60": trend, "box": box, "volume": vol, "returns": ret,
        "series": [{"d": r[0], "c": r[4], "v": r[5]} for r in rows[-120:]],
        "comment": " · ".join(bits),
    }


# ================================================================ 수급
def flow_analysis(rows):
    if not rows:
        return None
    inst = [r["inst"] for r in rows if r["inst"] is not None]
    frg = [r["foreign"] for r in rows if r["foreign"] is not None]
    i_sum, f_sum = sum(inst), sum(frg)
    i_buy_days = sum(1 for v in inst if v > 0)
    f_buy_days = sum(1 for v in frg if v > 0)
    r_new = rows[0].get("f_ratio")
    r_old = rows[-1].get("f_ratio")
    f_chg = None if r_new is None or r_old is None else round(r_new - r_old, 2)

    def lab(s):
        return "매수 우위" if s > 0 else "매도 우위" if s < 0 else "중립"

    # 최근 5일 vs 이전 15일 방향 전환
    def turn(vals):
        if len(vals) < 10:
            return None
        a, b = sum(vals[:5]), sum(vals[5:])
        if a > 0 >= b:
            return "최근 5일 매수 전환"
        if a < 0 <= b:
            return "최근 5일 매도 전환"
        return None

    i_lab, f_lab = lab(i_sum), lab(f_sum)
    if i_sum > 0 and f_sum > 0:
        cm = "기관·외국인 동반 순매수 — 수급상 우호적"
    elif i_sum < 0 and f_sum < 0:
        cm = "기관·외국인 동반 순매도 — 수급 부담, 개인 매수가 받치는 구간"
    elif f_sum > 0:
        cm = "외국인 매수 / 기관 매도 — 외국인 주도 흐름"
    elif i_sum > 0:
        cm = "기관 매수 / 외국인 매도 — 기관 주도 흐름"
    else:
        cm = "뚜렷한 방향 없음"
    if f_chg is not None:
        cm += f", 외국인 지분율 {'증가' if f_chg > 0 else '감소' if f_chg < 0 else '변화 없음'}({f_chg:+.2f}%p)"
    return {
        "days": len(rows), "from": rows[-1]["date"], "to": rows[0]["date"],
        "inst_sum": i_sum, "inst_label": i_lab, "inst_buy_days": i_buy_days, "inst_turn": turn(inst),
        "foreign_sum": f_sum, "foreign_label": f_lab, "foreign_buy_days": f_buy_days, "foreign_turn": turn(frg),
        "f_ratio_now": r_new, "f_ratio_then": r_old, "f_ratio_chg": f_chg,
        "f_ratio_label": None if f_chg is None else "증가" if f_chg > 0 else "감소" if f_chg < 0 else "유지",
        "rows": list(reversed(rows)), "comment": cm,
    }


# ================================================================ 재무
def fin_analysis(qrows, mcap, shares=None):
    """qrows: 최신순 분기 리스트. 최근 4개 분기 + 전년동기 비교, TTM 지표."""
    q = [r for r in qrows if not r.get("missing")]
    if len(q) < 1:
        return None
    by = {r["period"]: r for r in q}

    def prev_year(period):
        y, qq = period.split(".")
        return by.get(f"{int(y)-1}.{qq}")

    recent = qrows[:4]
    table = []
    for r in recent:
        if r.get("missing"):
            table.append({"period": r["period"], "missing": True})
            continue
        py = prev_year(r["period"])
        idx = qrows.index(r)
        pq = qrows[idx + 1] if idx + 1 < len(qrows) and not qrows[idx + 1].get("missing") else None
        rev, op, ni = r.get("revenue"), r.get("op"), r.get("ni")
        table.append({
            "period": r["period"], "fs": "연결" if r.get("fs") == "CFS" else "별도", "rcept_no": r.get("rcept_no"),
            "revenue": rev, "op": op, "ni": ni,
            "opm": r1(op / rev * 100) if rev and op is not None else None,
            "rev_yoy": r1(pct(rev, py and py.get("revenue"))), "op_yoy": r1(pct(op, py and py.get("op"))),
            "ni_yoy": r1(pct(ni, py and py.get("ni"))),
            "rev_qoq": r1(pct(rev, pq and pq.get("revenue"))), "op_qoq": r1(pct(op, pq and pq.get("op"))),
            "ni_qoq": r1(pct(ni, pq and pq.get("ni"))),
            "op_turn": ("흑자전환" if py and py.get("op") is not None and op is not None and py["op"] < 0 <= op else
                        "적자전환" if py and py.get("op") is not None and op is not None and py["op"] >= 0 > op else None),
        })
    four = [r for r in recent if not r.get("missing")]
    full = len(four) == 4
    ttm = {}
    for f in ("revenue", "op", "ni", "ni_owner", "ocf", "capex_ppe", "capex_int", "pretax", "tax"):
        ttm[f] = _sum([r.get(f) for r in four]) if full else None
    if ttm.get("ni_owner") is None:
        ttm["ni_owner"] = ttm.get("ni")
    prev4 = [prev_year(r["period"]) for r in four] if full else []
    ttm_prev = {f: (_sum([p.get(f) if p else None for p in prev4]) if prev4 else None)
                for f in ("revenue", "op", "ni")}
    latest = four[0] if four else None
    eq_now = latest and (latest.get("equity_owner") or latest.get("equity"))
    eq_old = four[-1] and (four[-1].get("equity_owner") or four[-1].get("equity")) if four else None
    avg_eq = (eq_now + eq_old) / 2 if eq_now and eq_old else eq_now
    roe = ttm["ni_owner"] / avg_eq * 100 if ttm.get("ni_owner") is not None and avg_eq else None
    # ROIC = NOPAT / 투하자본(자기자본 + 차입부채 − 현금), 유효세율은 TTM 실제값(0~40%), 없으면 22%
    tax_rate = 0.22
    if ttm.get("tax") is not None and ttm.get("pretax") and ttm["pretax"] > 0:
        tax_rate = min(max(ttm["tax"] / ttm["pretax"], 0), 0.4)
    invested = None
    if latest and latest.get("equity") is not None:
        invested = latest["equity"] + (latest.get("debt") or 0) - (latest.get("cash") or 0)
    roic = ttm["op"] * (1 - tax_rate) / invested * 100 if ttm.get("op") is not None and invested and invested > 0 else None
    capex = None
    if ttm.get("capex_ppe") is not None:
        capex = ttm["capex_ppe"] + (ttm.get("capex_int") or 0)
    fcf = ttm["ocf"] - capex if ttm.get("ocf") is not None and capex is not None else None
    debt_ratio = latest["liab"] / latest["equity"] * 100 if latest and latest.get("liab") is not None and latest.get("equity") else None
    net_cash = (latest.get("cash") or 0) - (latest.get("debt") or 0) if latest and latest.get("cash") is not None else None
    per = mcap / ttm["ni_owner"] if mcap and ttm.get("ni_owner") and ttm["ni_owner"] > 0 else None
    pbr = mcap / eq_now if mcap and eq_now and eq_now > 0 else None
    return {
        "table": table, "ttm": ttm, "ttm_prev": ttm_prev, "full4": full,
        "ttm_growth": {k: r1(pct(ttm.get(k), ttm_prev.get(k))) for k in ("revenue", "op", "ni")},
        "opm_ttm": r1(ttm["op"] / ttm["revenue"] * 100) if ttm.get("op") is not None and ttm.get("revenue") else None,
        "roe": r1(roe), "roic": r1(roic), "tax_rate_used": r1(tax_rate * 100),
        "fcf": fcf, "ocf": ttm.get("ocf"), "capex": capex,
        "fcf_yield": r1(fcf / mcap * 100) if fcf is not None and mcap else None,
        "debt_ratio": r1(debt_ratio), "net_cash": net_cash, "equity": eq_now,
        "per": r1(per), "pbr": r1(pbr, 2), "mcap": mcap,
        "per_note": "적자(TTM 순이익 ≤ 0)로 PER 산출 불가" if ttm.get("ni_owner") is not None and ttm["ni_owner"] <= 0 else None,
    }


# ================================================================ 리포트
def item(kind, text, source=None):
    return {"t": kind, "text": text, "src": source}


def build_report(s):
    """s: 종목 dict (build.py에서 수집 완료). 섹션 리스트 반환."""
    name = s["name"]
    fin, ch, fl, fg = s.get("fin"), s.get("chart"), s.get("flow"), s.get("fnguide") or {}
    S = s["sources"]
    sec = {}

    # 1. 기업 개요
    L = [item(F, f"{name}({s['code']}) · {s.get('market') or ''} · 업종: {s.get('upjong_name') or fg.get('industry') or '데이터 없음'}", S["naver"])]
    if s.get("mcap"):
        L.append(item(F, f"시가총액 {fmt_won(s['mcap'])}", S["naver"]))
    for t in fg.get("summary", [])[:3]:
        L.append(item(F, t, S["fnguide"]))
    if not fg.get("summary"):
        L.append(item(F, "기업 개요 텍스트를 가져오지 못했습니다. DART 사업보고서 '사업의 내용'을 확인하세요.", S["dart_list"]))
    sec["기업 개요"] = L

    # 2. 핵심 사업 및 매출 구조
    L = []
    if fg.get("sales_mix"):
        mix = ", ".join(f"{m['item']} {m['pct']:.1f}%" for m in fg["sales_mix"][:6])
        L.append(item(F, f"제품·부문별 매출 비중: {mix}", S["fnguide"]))
        top = fg["sales_mix"][0]
        L.append(item(A, f"매출의 {top['pct']:.0f}%가 '{top['item']}'에서 발생 → 이 부문의 업황이 실적을 좌우하는 구조로 판단", None))
    else:
        L.append(item(F, "매출 구성 데이터 없음 (수치를 만들지 않음). DART 사업보고서 'II. 사업의 내용 - 주요 제품 및 서비스'에서 확인 가능", S["dart_list"]))
    sec["핵심 사업 및 매출 구조"] = L

    # 3. 최근 4개 분기 실적
    L = []
    if fin:
        for r in fin["table"]:
            if r.get("missing"):
                L.append(item(F, f"{r['period']}: DART 재무데이터 없음", S["dart_fin"]))
                continue
            t = (f"{r['period']}({r['fs']}) 매출 {fmt_won(r['revenue'])} (YoY {fmt_pct(r['rev_yoy'])}), "
                 f"영업이익 {fmt_won(r['op'])} (YoY {fmt_pct(r['op_yoy'])}), 순이익 {fmt_won(r['ni'])} (YoY {fmt_pct(r['ni_yoy'])})")
            if r.get("op_turn"):
                t += f" · {r['op_turn']}"
            L.append(item(F, t, S["dart_fin"]))
        g = fin["ttm_growth"]
        if fin["full4"]:
            L.append(item(F, f"최근 4개 분기 합산(TTM) 성장률: 매출 {fmt_pct(g['revenue'])}, 영업이익 {fmt_pct(g['op'])}, 순이익 {fmt_pct(g['ni'])} (직전 4개 분기 대비)", S["dart_fin"]))
        t0 = fin["table"][0] if fin["table"] and not fin["table"][0].get("missing") else None
        if t0 and t0.get("op_yoy") is not None and fin["ttm_growth"].get("op") is not None:
            better = t0["op_yoy"] > fin["ttm_growth"]["op"]
            L.append(item(A, f"최신 분기 영업이익 증가율({fmt_pct(t0['op_yoy'])})이 연간 흐름({fmt_pct(g['op'])})보다 "
                              f"{'높아 실적 모멘텀이 가속' if better else '낮아 모멘텀이 둔화'}되는 모습", None))
    else:
        L.append(item(F, "DART 재무제표 데이터 없음", S["dart_fin"]))
    sec["최근 4개 분기 실적"] = L

    # 4. 성장 테마 및 산업 전망
    L = []
    ths = s.get("themes") or []
    mix_text = " ".join(m["item"] for m in fg.get("sales_mix", []))
    for t in ths[:5]:
        L.append(item(F, f"테마 '{t['name']}' 편입 (오늘 테마 등락 {fmt_pct(t['chg_pct'])})" +
                      (f" — 편입 사유: {t['reason']}" if t.get("reason") else ""), S["naver_theme"]))
        kws = [w for w in re.split(r"[\s/·()]+", t["name"]) if len(w) >= 2]
        if mix_text:
            hit = any(k in mix_text for k in kws)
            L.append(item(A, f"'{t['name']}' 관련 품목이 매출 구성표에서 {'확인됨' if hit else '확인되지 않음 → 실제 매출 기여도 불확실, 단순 테마 편입 가능성'}", None))
        else:
            L.append(item(A, f"'{t['name']}'의 실제 매출 기여도는 매출 구성 데이터가 없어 확인 불가", None))
    if not ths:
        L.append(item(F, "네이버 증권 테마 편입 내역 없음", S["naver_theme"]))
    up = s.get("upjong") or {}
    if up.get("chg_pct") is not None:
        L.append(item(F, f"동일업종({s.get('upjong_name')}) 등락률 {fmt_pct(up['chg_pct'])} (상승 {up.get('rise')}·하락 {up.get('fall')}종목)", S["naver_upjong"]))
    if fg.get("industry"):
        L.append(item(F, f"FnGuide 산업분류(WICS): {fg['industry']}", S["fnguide"]))
    cons = fg.get("consensus")
    if cons and cons.get("eps"):
        L.append(item(O, f"증권사 컨센서스: 목표주가 {cons['target']:,.0f}원, 추정 EPS {cons['eps']:,.0f}원, 추정 PER {cons['per'] or '-'}배 ({cons.get('n') or '-'}개 기관)", S["fnguide"]))
    for n in (s.get("news") or [])[:3]:
        L.append(item(O, f"[뉴스] {n['title']} ({n.get('press') or ''} {n.get('time') or ''})", {"name": n.get("press") or "뉴스", "url": n.get("url"), "asof": n.get("time")}))
    sec["성장 테마 및 산업 전망"] = L

    # 5. 경쟁사 비교
    L = []
    peers = s.get("peers") or []
    if peers:
        for p in peers:
            L.append(item(F, f"{p['name']}: 등락 {fmt_pct(p.get('chg_pct'))}, 시총 {fmt_won(p.get('mcap'))}, PER {p.get('per') or '-'}, PBR {p.get('pbr') or '-'}", S["naver"]))
        if fg.get("sector_per"):
            L.append(item(F, f"업종 PER(FnGuide WICS 기준) {fg['sector_per']}배", S["fnguide"]))
        pers = [p["per"] for p in peers if p.get("per") and 0 < p["per"] < 60]
        if len(pers) >= 2 and fin and fin.get("per"):
            med = st.median(pers)
            L.append(item(A, f"동종업계 PER 중앙값 {med:.1f}배 대비 {name} {fin['per']:.1f}배 → {'할인' if fin['per'] < med else '할증'} 거래 중", None))
    else:
        L.append(item(F, "동종업계 비교 데이터 없음", S["naver"]))
    sec["경쟁사 비교"] = L

    # 6. 밸류에이션
    L = []
    fair = None
    if fin:
        L.append(item(F, f"TTM 기준 PER {fin['per'] if fin['per'] is not None else (fin.get('per_note') or '데이터 없음')}, PBR {fin['pbr'] if fin['pbr'] is not None else '데이터 없음'} (시가총액 ÷ DART 최근 4개 분기 지배순이익/지배자본)", S["dart_fin"]))
        L.append(item(F, f"영업이익률(TTM) {fmt_pct(fin['opm_ttm'], False)}, ROE {fmt_pct(fin['roe'], False)}, ROIC {fmt_pct(fin['roic'], False)} (세율 {fin['tax_rate_used']}% 적용, 투하자본=자본+차입부채−현금)", S["dart_fin"]))
        L.append(item(F, f"FCF(TTM) {fmt_won(fin['fcf'])} = 영업현금흐름 {fmt_won(fin['ocf'])} − CAPEX {fmt_won(fin['capex'])}" + (f", FCF 수익률 {fin['fcf_yield']}%" if fin.get("fcf_yield") is not None else ""), S["dart_fin"]))
        nv_per, nv_pbr = s.get("naver_per"), s.get("naver_pbr")
        if nv_per or nv_pbr:
            L.append(item(F, f"참고: 네이버 증권 표기 PER {nv_per or '-'}, PBR {nv_pbr or '-'}", S["naver"]))
        pers = [p["per"] for p in peers if p.get("per") and 0 < p["per"] < 60]
        pbrs = [p["pbr"] for p in peers if p.get("pbr") and 0 < p["pbr"] < 10]
        shares = s.get("shares")
        price = (ch or {}).get("last") or s.get("price")
        ref_per, ref_name = None, None
        if fg.get("sector_per") and 0 < fg["sector_per"] < 60:
            ref_per, ref_name = fg["sector_per"], "FnGuide 업종PER"
        elif len(pers) >= 3:
            ref_per, ref_name = st.median(pers), "동종 종목 PER 중앙값(0~60배)"
        if shares and fin["ttm"].get("ni_owner") and fin["ttm"]["ni_owner"] > 0 and ref_per:
            eps = fin["ttm"]["ni_owner"] / shares
            fair = (eps * ref_per * 0.8, eps * ref_per * 1.2)
            L.append(item(A, f"적정가 추정({ref_name} {ref_per:.1f}배 ±20% × TTM EPS {eps:,.0f}원): {fair[0]:,.0f}~{fair[1]:,.0f}원", None))
        elif shares and fin.get("equity") and fin["equity"] > 0 and len(pbrs) >= 3:
            bps = fin["equity"] / shares
            fair = (bps * st.median(pbrs) * 0.8, bps * st.median(pbrs) * 1.2)
            L.append(item(A, f"적정가 추정(동종 PBR 중앙값 {st.median(pbrs):.2f}배 ±20% × BPS {bps:,.0f}원): {fair[0]:,.0f}~{fair[1]:,.0f}원", None))
        else:
            L.append(item(A, "적정가 추정에 필요한 이익·업종 비교 데이터가 부족해 산출하지 않음", None))
        if fair and price:
            mid = (fair[0] + fair[1]) / 2
            if mid > price * 2.5 or mid < price / 2.5:
                L.append(item(A, f"추정 적정가가 현재가({price:,.0f}원)와 크게 벌어져 신뢰도가 낮음 — 이익 급변(일회성·업황 사이클) 가능성, 단일 배수 추정의 한계", None))
    else:
        L.append(item(F, "재무 데이터 없음 → 밸류에이션 산출 불가", S["dart_fin"]))
    sec["밸류에이션"] = L

    # 7. 상승 촉매 (+ 예상 시점)
    L = []
    good_cats = {"계약·수주", "자사주", "무상증자", "배당", "실적"}
    for d in (s.get("disclosures") or [])[:12]:
        if d["cat"] in good_cats:
            L.append(item(F, f"{d['date']} {d['title']}", {"name": "DART", "url": d["url"], "asof": d["date"]}))
    nxt = s.get("next_earnings")
    if nxt:
        L.append(item(F, f"다음 정기 실적 공시 법정 기한: {nxt} (자본시장법 기준, 잠정실적은 더 빠를 수 있음)", S["rule"]))
    if cons and cons.get("target") and ch:
        up_ = pct(cons["target"], ch["last"])
        L.append(item(O, f"증권사 평균 목표주가 대비 현재가 상승여력 {fmt_pct(up_)}", S["fnguide"]))
    if fin and fin["table"] and not fin["table"][0].get("missing") and (fin["table"][0].get("op_yoy") or 0) > 20:
        L.append(item(A, "최신 분기 영업이익이 전년 대비 20% 이상 증가 → 다음 실적 발표 시점에 개선 추세 확인 여부가 촉매", None))
    if fl and fl["foreign_label"] == "매수 우위" and fl["inst_label"] == "매수 우위":
        L.append(item(A, "기관·외국인 동반 매수 지속 시 수급 촉매로 작용 가능", None))
    if not L:
        L.append(item(A, "데이터로 확인되는 뚜렷한 단기 촉매 없음", None))
    sec["상승 촉매"] = L

    # 8. 하방 리스크 (단기/장기)
    short, long_ = [], []
    for d in (s.get("disclosures") or []):
        if d["risk"] in ("high", "mid") and d["cat"] in ("위험", "소송", "감자", "자금조달", "최대주주"):
            short.append(item(F, f"{d['date']} {d['title']}", {"name": "DART", "url": d["url"], "asof": d["date"]}))
    cap = s.get("capital_events") or []
    if cap:
        cb = [c for c in cap if re.search(r"전환사채|신주인수권|교환사채", c["title"])]
        ri = [c for c in cap if "유상증자" in c["title"]]
        long_.append(item(F, f"최근 2년 DART 공시: CB/BW/EB 관련 {len(cb)}건, 유상증자 {len(ri)}건", S["dart_list"]))
        if cb:
            long_.append(item(A, "미전환 CB/BW가 남아 있다면 주가 상승 시 전환 물량(오버행)이 출회될 수 있음 — 잔액은 원문 확인 필요", None))
    if fin:
        if fin.get("debt_ratio") is not None and fin["debt_ratio"] > 200:
            long_.append(item(F, f"부채비율 {fin['debt_ratio']}% (200% 초과)", S["dart_fin"]))
        if fin.get("fcf") is not None and fin["fcf"] < 0:
            long_.append(item(F, f"FCF(TTM) 적자 {fmt_won(fin['fcf'])} → 외부 자금조달 필요성", S["dart_fin"]))
        if fin.get("ocf") is not None and fin["ocf"] < 0:
            long_.append(item(F, f"영업현금흐름(TTM) 마이너스 {fmt_won(fin['ocf'])}", S["dart_fin"]))
        if fin["ttm"].get("op") is not None and fin["ttm"]["op"] < 0:
            long_.append(item(F, f"최근 4개 분기 합산 영업적자 {fmt_won(fin['ttm']['op'])}", S["dart_fin"]))
    if ch:
        if ch["returns"].get("d20") is not None and ch["returns"]["d20"] > 40:
            short.append(item(A, f"20일 수익률 {fmt_pct(ch['returns']['d20'])} 급등 → 단기 차익실현 매물 가능성", None))
        if ch.get("pos52_pct") is not None and ch["pos52_pct"] >= 90:
            short.append(item(A, "52주 신고가 부근 — 변동성 확대 구간", None))
        if ch.get("aligned") == "역배열":
            short.append(item(A, "이동평균선 역배열 → 추세 하락 지속 가능성", None))
    if fl and fl["inst_label"] == "매도 우위" and fl["foreign_label"] == "매도 우위":
        short.append(item(F, f"최근 {fl['days']}거래일 기관·외국인 동반 순매도", S["naver_flow"]))
    if not short:
        short.append(item(A, "데이터로 확인되는 단기 리스크 신호 없음 (없다는 것이 안전하다는 의미는 아님)", None))
    if not long_:
        long_.append(item(A, "데이터로 확인되는 장기 재무 리스크 신호 없음", None))
    sec["하방 리스크"] = {"단기": short, "장기": long_}

    # 9. 투자 아이디어 (찬성 논리 vs 반대 논리)
    bull, bear = [], []
    if fin:
        if (fin["ttm_growth"].get("op") or 0) > 15:
            bull.append(f"최근 4개 분기 영업이익 {fmt_pct(fin['ttm_growth']['op'])} 성장")
        if (fin["ttm_growth"].get("op") or 0) < -15:
            bear.append(f"최근 4개 분기 영업이익 {fmt_pct(fin['ttm_growth']['op'])} 역성장")
        if fin.get("roe") is not None:
            (bull if fin["roe"] >= 12 else bear if fin["roe"] < 5 else []).append(f"ROE {fin['roe']}%")
        if fin.get("fcf") is not None:
            (bull if fin["fcf"] > 0 else bear).append(f"FCF {fmt_won(fin['fcf'])}")
        if fin.get("debt_ratio") is not None and fin["debt_ratio"] > 200:
            bear.append(f"부채비율 {fin['debt_ratio']}%")
    if ch:
        if ch.get("aligned") == "정배열":
            bull.append("이평선 정배열")
        if ch.get("aligned") == "역배열":
            bear.append("이평선 역배열")
        if ch.get("from_high_pct") is not None and ch["from_high_pct"] > -5:
            bear.append("52주 고점 근접 — 추가 상승 여력 논쟁 구간")
    if fl:
        if fl["foreign_label"] == "매수 우위":
            bull.append("외국인 20일 순매수")
        else:
            bear.append("외국인 20일 순매도")
    if cap:
        bear.append("최근 2년 메자닌/유증 이력 → 희석 리스크")
    sec["투자 아이디어"] = [item(A, "찬성 논리: " + (", ".join(bull) if bull else "데이터상 뚜렷한 근거 없음"), None),
                         item(A, "반대 논리: " + (", ".join(bear) if bear else "데이터상 뚜렷한 근거 없음"), None)]

    # 10. 종합 평가 — 저평가 여부와 주가 상승 가능성을 따로 평가
    val_score, val_why = None, []
    if fin:
        pts, n = 0, 0
        if fin.get("per") is not None:
            pers = [p["per"] for p in peers if p.get("per") and 0 < p["per"] < 60]
            ref = fg.get("sector_per") if fg.get("sector_per") and 0 < fg["sector_per"] < 60 else (st.median(pers) if len(pers) >= 3 else None)
            if ref:
                n += 1
                if fin["per"] < ref * 0.8:
                    pts += 1; val_why.append(f"업종 PER {ref:.1f}배 대비 할인({fin['per']}배)")
                elif fin["per"] > ref * 1.2:
                    pts -= 1; val_why.append(f"업종 PER {ref:.1f}배 대비 할증({fin['per']}배)")
        if fin.get("pbr") is not None:
            n += 1
            if fin["pbr"] < 1 and (fin.get("roe") or 0) > 8:
                pts += 1; val_why.append("PBR 1배 미만 + ROE 8% 초과")
            elif fin["pbr"] > 3 and (fin.get("roe") or 0) < 10:
                pts -= 1; val_why.append("ROE 대비 높은 PBR")
        if fin.get("fcf_yield") is not None:
            n += 1
            if fin["fcf_yield"] > 7:
                pts += 1; val_why.append(f"FCF 수익률 {fin['fcf_yield']}%")
            elif fin["fcf_yield"] < 0:
                pts -= 1; val_why.append("FCF 적자")
        if n:
            val_score = "저평가" if pts >= 1 else "고평가" if pts <= -1 else "적정"
    mom_score, mom_why = None, []
    if ch:
        pts = 0
        if ch.get("aligned") == "정배열": pts += 1; mom_why.append("정배열")
        if ch.get("aligned") == "역배열": pts -= 1; mom_why.append("역배열")
        if ch.get("trend60") and ch["trend60"]["label"] == "상승 추세": pts += 1; mom_why.append("60일 상승 추세")
        if ch.get("trend60") and ch["trend60"]["label"] == "하락 추세": pts -= 1; mom_why.append("60일 하락 추세")
        if fl:
            if fl["foreign_label"] == "매수 우위" and fl["inst_label"] == "매수 우위": pts += 1; mom_why.append("기관·외인 동반 매수")
            if fl["foreign_label"] == "매도 우위" and fl["inst_label"] == "매도 우위": pts -= 1; mom_why.append("기관·외인 동반 매도")
        mom_score = "우호적" if pts >= 2 else "부정적" if pts <= -2 else "중립"
    sec["종합 평가"] = [
        item(A, f"저평가 여부: {val_score or '판단 불가(데이터 부족)'}" + (f" — {', '.join(val_why)}" if val_why else ""), None),
        item(A, f"주가 상승 가능성(추세·수급): {mom_score or '판단 불가'}" + (f" — {', '.join(mom_why)}" if mom_why else ""), None),
        item(A, "두 판단은 서로 독립적입니다. 저평가여도 수급·추세가 약하면 주가가 오르지 않을 수 있고, 그 반대도 가능합니다.", None),
    ]
    return sec, {"valuation": val_score, "momentum": mom_score, "fair": fair}
