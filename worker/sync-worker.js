// 오소리 국장 레이더 - 관심종목 상세 분석 자동 요청 중계 (Cloudflare Workers 무료)
// 사이트(?me=1)에서 ☆로 추가한 종목코드를 받아 GitHub 이슈 "watchlist-sync"를 만들어 줌.
// 그 뒤는 저장소의 watchlist-sync.yml 이 analyze_extra.txt 에 추가하고 데이터 갱신을 돌림.
//
// 필요한 설정 (Cloudflare 대시보드 → 이 Worker → Settings → Variables and Secrets):
//   GH_TOKEN (Secret): GitHub fine-grained token. 저장소 ossori/Public 하나만, 권한은 Issues: Read and write 만.
//
// 안전장치: ossori.github.io 에서 온 요청만, 종목코드 형식만(6자리), 한 번에 최대 30개, 같은 종목은 30분에 한 번.

const REPO = "ossori/Public";
const ALLOWED_ORIGIN = "https://ossori.github.io";
const recent = new Map(); // code -> 마지막 요청 시각 (Worker 인스턴스 메모리, 대략적인 중복 방지)

function cors(extra = {}) {
  return {
    "Access-Control-Allow-Origin": ALLOWED_ORIGIN,
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    ...extra,
  };
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") return new Response(null, { headers: cors() });
    if (request.method !== "POST") return new Response("POST only", { status: 405, headers: cors() });
    if (request.headers.get("Origin") !== ALLOWED_ORIGIN) return new Response("forbidden", { status: 403 });

    let body;
    try { body = await request.json(); } catch { return new Response("bad json", { status: 400, headers: cors() }); }
    const now = Date.now();
    const codes = [...new Set((body.codes || []).map(String))]
      .filter((c) => /^[0-9A-Z]{6}$/.test(c) && /\d/.test(c))
      .filter((c) => !(recent.get(c) > now - 30 * 60 * 1000))
      .slice(0, 30);
    if (!codes.length) return Response.json({ ok: true, sent: 0 }, { headers: cors() });

    const r = await fetch(`https://api.github.com/repos/${REPO}/issues`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GH_TOKEN}`,
        Accept: "application/vnd.github+json",
        "User-Agent": "osori-sync-worker",
      },
      body: JSON.stringify({ title: "watchlist-sync", body: codes.join("\n") }),
    });
    if (!r.ok) return Response.json({ ok: false, status: r.status }, { status: 502, headers: cors() });
    codes.forEach((c) => recent.set(c, now));
    return Response.json({ ok: true, sent: codes.length }, { headers: cors() });
  },
};
