"""공통 유틸: HTTP, 캐시, 날짜, 숫자 파싱."""
import json
import os
import re
import time
import datetime as dt
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DATA = SITE / "data"
CACHE = ROOT / "cache"
KST = dt.timezone(dt.timedelta(hours=9))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

_session = requests.Session()
_session.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})

LOG = []


def log(msg):
    line = f"[{now_kst():%H:%M:%S}] {msg}"
    print(line, flush=True)
    LOG.append(line)


def now_kst():
    return dt.datetime.now(KST)


def today_str():
    return now_kst().strftime("%Y%m%d")


def http_get(url, params=None, headers=None, encoding=None, retries=3, timeout=20, binary=False):
    """GET with retry. Returns text (or bytes) or None on failure."""
    last = None
    for i in range(retries):
        try:
            r = _session.get(url, params=params, headers=headers, timeout=timeout)
            if r.status_code == 200:
                if binary:
                    return r.content
                if encoding:
                    r.encoding = encoding
                return r.text
            last = f"HTTP {r.status_code}"
        except requests.RequestException as e:  # noqa: PERF203
            last = str(e)
        time.sleep(1.0 + i)
    safe = {k: ("***" if "key" in k.lower() else v) for k, v in (params or {}).items()}
    last = re.sub(r"(crtfc_key=)[^&\s']+", r"\1***", str(last))
    log(f"GET 실패 {url} {safe or ''}: {last}")
    return None


def http_json(url, params=None, headers=None):
    txt = http_get(url, params=params, headers=headers)
    if txt is None:
        return None
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        log(f"JSON 파싱 실패 {url}")
        return None


def to_num(s):
    """'1,234' / '-5.6%' / '+3' / '' -> float or None."""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s).strip().replace(",", "").replace("%", "").replace("배", "").replace("원", "")
    s = s.replace("+", "")
    if s in ("", "-", "N/A", "null", "None"):
        return None
    m = re.match(r"^-?\d+(\.\d+)?$", s)
    return float(s) if m else None


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def save_json(path, obj, compact=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def cache_fresh(path, max_age_hours):
    try:
        age = time.time() - os.path.getmtime(path)
        return age < max_age_hours * 3600
    except OSError:
        return False


def src(name, url=None, asof=None):
    """출처 표기 객체."""
    return {"name": name, "url": url, "asof": asof}
