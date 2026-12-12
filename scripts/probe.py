"""수집 엔드포인트 진단 (debug). 원본 응답을 site/data/_probe/ 에 저장."""
import requests, time
from common import UA, DATA
H = {"User-Agent": UA, "Referer": "https://m.stock.naver.com/"}
urls = {
 "theme_one.json": "https://m.stock.naver.com/api/stocks/theme/166?page=1&pageSize=3",
 "wise.html": "https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd=005930",
 "wise_kq.html": "https://navercomp.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd=089590",
}
(DATA / "_probe").mkdir(parents=True, exist_ok=True)
for k, u in urls.items():
    for i in range(3):
        try:
            r = requests.get(u, headers=H, timeout=30)
            (DATA / "_probe" / k).write_bytes(r.content); break
        except Exception as e:
            (DATA / "_probe" / (k + ".err")).write_text(str(e)); time.sleep(3)
