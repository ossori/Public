"""수집 대상 페이지 응답 진단 (debug). site/data/_probe.json 에 저장."""
import json, requests
from common import UA, DATA
urls = {
 "rise": "https://finance.naver.com/sise/sise_rise.naver?sosok=0",
 "frgn": "https://finance.naver.com/item/frgn.naver?code=005930&page=1",
 "theme": "https://finance.naver.com/sise/theme.naver?page=1",
 "main": "https://finance.naver.com/item/main.naver?code=005930",
 "fng": "https://comp.fnguide.com/SVO2/ASP/SVD_Main.asp?pGB=1&gicode=A005930&MenuYn=Y&stkGb=701",
 "integ": "https://m.stock.naver.com/api/stock/005930/integration",
}
out = {}
for k, u in urls.items():
    try:
        r = requests.get(u, headers={"User-Agent": UA, "Referer": "https://finance.naver.com"}, timeout=20)
        body = r.content
        out[k] = {"status": r.status_code, "url": r.url, "ctype": r.headers.get("content-type"), "len": len(body),
                  "head": body[:1500].decode("utf-8", "replace"),
                  "has_type2": b"type_2" in body, "has_tltle": b"tltle" in body, "has_type5": b"type_5" in body}
        if k == "integ":
            out[k]["head"] = body[:6000].decode("utf-8", "replace")
    except Exception as e:
        out[k] = {"err": str(e)}
DATA.mkdir(parents=True, exist_ok=True)
json.dump(out, open(DATA / "_probe.json", "w"), ensure_ascii=False, indent=1)
