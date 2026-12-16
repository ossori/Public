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
p = Path("analyze_extra.txt")
lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
head = [l for l in lines if l.startswith("#")]
rest = [l for l in lines if not l.startswith("#")]
p.write_text("\n".join(head + new + rest) + "\n", encoding="utf-8")
print("추가:", new)
