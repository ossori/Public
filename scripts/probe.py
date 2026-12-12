"""수집 엔드포인트 진단 (debug). probe 결과를 site/data/_probe.json 에 저장."""
import json, re, requests
from common import UA, DATA
H = {"User-Agent": UA, "Referer": "https://m.stock.naver.com/"}
urls = {
 "theme_one": "https://m.stock.naver.com/api/stocks/theme/166?page=1&pageSize=2",
 "integ_keys": "https://m.stock.naver.com/api/stock/005930/integration",
 "wise_c1010001": "https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd=005930",
 "wise_c1010001_kq": "https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd=216080",
}
out = {}
for k, u in urls.items():
    try:
        r = requests.get(u, headers=H, timeout=20)
        b = r.content.decode("utf-8", "replace")
        o = {"status": r.status_code, "url": r.url, "len": len(b)}
        if k == "integ_keys":
            j = json.loads(b); o["head"] = {kk: (str(vv)[:300]) for kk, vv in j.items()}
        elif k == "stocknaver_theme":
            o["apis"] = sorted(set(re.findall(r'https?://[a-z\.\-]*naver\.com/[A-Za-z0-9_/\-\.\{\}]*api[A-Za-z0-9_/\-\.\{\}]*', b)))[:80]
            o["next"] = re.findall(r'self\.__next_f\.push\(\[1,"(.{0,1500})', b)[:3]
        elif k == "wise_c1010001":
            o["mid"] = {w: [b[m.start()-300:m.start()+1500] for m in re.finditer(w, b)][:2] for w in ("dot_cmp", "cmp_comment", "매출", "투자의견", "목표주가", "업종")}
        else:
            o["head"] = b[:1800]
        out[k] = o
    except Exception as e:
        out[k] = {"err": str(e)}
DATA.mkdir(parents=True, exist_ok=True)
json.dump(out, open(DATA / "_probe.json", "w"), ensure_ascii=False, indent=1)
