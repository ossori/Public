"""수집 엔드포인트 진단 (debug). probe 결과를 site/data/_probe.json 에 저장."""
import json, re, requests
from common import UA, DATA
H = {"User-Agent": UA, "Referer": "https://m.stock.naver.com/"}
urls = {
 "up_kospi": "https://m.stock.naver.com/api/stocks/up/KOSPI?page=1&pageSize=5",
 "down_kosdaq": "https://m.stock.naver.com/api/stocks/down/KOSDAQ?page=1&pageSize=5",
 "trend": "https://m.stock.naver.com/api/stock/005930/trend?pageSize=3",
 "theme_list": "https://m.stock.naver.com/api/stocks/theme?page=1&pageSize=3",
 "theme_one": "https://m.stock.naver.com/api/stocks/theme/1?page=1&pageSize=3",
 "industry_list": "https://m.stock.naver.com/api/stocks/industry?page=1&pageSize=3",
 "industry_one": "https://m.stock.naver.com/api/stocks/industry/278?page=1&pageSize=3",
 "integ_tail": "https://m.stock.naver.com/api/stock/005930/integration",
 "finance_q": "https://m.stock.naver.com/api/stock/005930/finance/quarter",
 "overview": "https://m.stock.naver.com/api/stock/005930/overview",
 "wise_c1010001": "https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd=005930",
 "fng_new": "https://comp.fnguide.com/SVO2/ASP/SVD_Main.asp?pGB=1&gicode=A005930",
 "wcomp": "https://wcomp.fnguide.com/SVO2/ASP/SVD_Main.asp?pGB=1&gicode=A005930",
 "stocknaver_theme": "https://stock.naver.com/market/stock/kr/theme",
}
out = {}
for k, u in urls.items():
    try:
        r = requests.get(u, headers=H, timeout=20)
        b = r.content.decode("utf-8", "replace")
        o = {"status": r.status_code, "url": r.url, "len": len(b)}
        if k == "integ_tail":
            o["head"] = b[6000:12000]
        elif k == "stocknaver_theme":
            o["apis"] = sorted(set(re.findall(r'https?://[a-z\.\-]*naver\.com/[A-Za-z0-9_/\-\.\{\}]*api[A-Za-z0-9_/\-\.\{\}]*', b)))[:80]
            o["next"] = re.findall(r'self\.__next_f\.push\(\[1,"(.{0,1500})', b)[:3]
        elif k == "wise_c1010001":
            i = b.find("기업개요"); o["head"] = b[:300]; o["mid"] = b[i-200:i+2500] if i >= 0 else None
        else:
            o["head"] = b[:1800]
        out[k] = o
    except Exception as e:
        out[k] = {"err": str(e)}
DATA.mkdir(parents=True, exist_ok=True)
json.dump(out, open(DATA / "_probe.json", "w"), ensure_ascii=False, indent=1)
