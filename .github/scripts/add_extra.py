"""이슈 본문의 종목코드(6자리)를 analyze_extra.txt 맨 위(설명 줄 바로 아래)에 추가. 이미 있거나 watchlist.txt 에 있으면 건너뜀."""
import os
import re
from pathlib import Path

body = os.environ.get("BODY") or ""
want = []
for c in re.findall(r"\b[0-9A-Z]{6}\b", body):
    if re.search(r"\d", c) and c not in want:
        want.append(c)
want = want[:100]

def codes(p):
    return {m.group(1) for line in (Path(p).read_text(encoding="utf-8").splitlines() if Path(p).exists() else [])
            if (m := re.match(r"\s*([0-9A-Z]{6})\b", line))}

have = codes("analyze_extra.txt") | codes("watchlist.txt")
new = [c for c in want if c not in have]

# 실제 상장 종목만 (사이트의 전 종목 시세 목록으로 확인) — 중계 서버로 엉뚱한 코드가 들어오는 것 방지
try:
    import json
    import urllib.request
    with urllib.request.urlopen("https://ossori.github.io/Public/data/quotes.json", timeout=20) as r:
        listed = set(json.load(r)["q"])
    if listed:
        new = [c for c in new if c in listed]
except Exception as e:  # noqa: BLE001
    print("시세 목록 확인 실패, 형식 검사만 적용:", e)
p = Path("analyze_extra.txt")
lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
head = [l for l in lines if l.startswith("#")]
rest = [l for l in lines if not l.startswith("#")]
MAX_EXTRA = 150  # 너무 많아지면 오래된 것(아래쪽)부터 정리
p.write_text("\n".join(head + (new + rest)[:MAX_EXTRA]) + "\n", encoding="utf-8")
print("추가:", new)
