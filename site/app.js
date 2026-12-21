/* 오소리 국장 레이더 — 정적 대시보드. 데이터는 GitHub Actions가 10분마다 data/*.json으로 갱신합니다. */
(() => {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const NA = '<span class="muted">데이터 없음</span>';
  const num = (v, d = 0) => (v == null || isNaN(v) ? null : Number(v).toLocaleString("ko-KR", { maximumFractionDigits: d, minimumFractionDigits: d }));
  const pct = (v, sign = true) => (v == null ? "-" : (sign && v > 0 ? "+" : "") + Number(v).toFixed(2) + "%");
  const cls = (v) => (v == null ? "flat" : v > 0 ? "up" : v < 0 ? "down" : "flat");
  const won = (v) => {
    if (v == null) return "-";
    const a = Math.abs(v), s = v < 0 ? "-" : "";
    if (a >= 1e12) return s + (a / 1e12).toFixed(2) + "조";
    if (a >= 1e8) return s + Math.round(a / 1e8).toLocaleString() + "억";
    return s + Math.round(a).toLocaleString() + "원";
  };
  const ymd = (s) => (s && s.length === 8 ? `${s.slice(4, 6)}.${s.slice(6, 8)}` : s || "");
  const ymdFull = (s) => (s && s.length === 8 ? `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}` : s || "");

  const state = {
    meta: null, feed: null, radar: [], themes: [], search: null,
    feedFilter: "all", feedSort: "pct", radarCat: "중요 전체", radarToday: false, radarQ: "", radarShown: 60,
    themeSort: "up", stockCache: {},
    watch: JSON.parse(localStorage.getItem("osori.watch") || "null"),
  };

  // ---------------------------------------------------------------- 테마(다크모드)
  const setTheme = (t) => { document.documentElement.dataset.theme = t; localStorage.setItem("osori.theme", t);
    $('meta[name="theme-color"]').content = t === "dark" ? "#1b1f25" : "#ffffff"; };
  setTheme(localStorage.getItem("osori.theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
  $("#themeBtn").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");

  // ---------------------------------------------------------------- 데이터 로드
  const get = async (p) => { const r = await fetch(`data/${p}?t=${Date.now()}`); if (!r.ok) throw new Error(p); return r.json(); };
  async function loadAll(manual) {
    const btn = $("#refreshBtn"); btn.style.transform = "rotate(360deg)"; btn.style.transition = "transform .6s";
    try {
      const [meta, feed, radar, themes] = await Promise.all([get("meta.json"), get("feed.json"), get("radar.json"), get("themes.json")]);
      Object.assign(state, { meta, feed, radar, themes }); state.stockCache = {};
      // 휴대폰 브라우저(카카오톡 등)가 예전 화면을 붙잡고 있으면 새 버전 주소로 한 번 다시 열기
      const APP_V = "__APP_VERSION__";
      if (meta.app_version && !APP_V.startsWith("__") && meta.app_version !== APP_V && sessionStorage.getItem("osori.reloaded") !== meta.app_version) {
        sessionStorage.setItem("osori.reloaded", meta.app_version);
        const u = new URL(location.href); u.searchParams.set("v", meta.app_version); location.replace(u.toString()); return;
      }
      get("quotes.json").then((q) => { state.quotes = q; renderWatch(); }).catch(() => {});
      if (state.watch === null) { // 처음 접속: 기본 관심종목 목록 사용
        state.watch = (meta.watchlist || []).map((w) => w.code);
        const names = JSON.parse(localStorage.getItem("osori.names") || "{}");
        (meta.watchlist || []).forEach((w) => (names[w.code] = w.name));
        localStorage.setItem("osori.names", JSON.stringify(names));
      } else if (localStorage.getItem("osori.watchV") !== "2") {
        // 예전 버전은 새 종목을 맨 아래에 붙였음 → 한 번만 순서 정리: 새로 추가한 종목을 위로, 기본 목록은 아래로
        const defs = new Set((meta.watchlist || []).map((w) => w.code));
        let last = -1; state.watch.forEach((c, i) => { if (defs.has(c)) last = i; });
        const head = state.watch.slice(0, last + 1), tail = state.watch.slice(last + 1).reverse();
        state.watch = [...head.filter((c) => !defs.has(c)), ...tail, ...head.filter((c) => defs.has(c))];
        localStorage.setItem("osori.watch", JSON.stringify(state.watch));
      }
      localStorage.setItem("osori.watchV", "2");
      // 오소리 전용 링크: 서버에 반영해 둔 관심종목(analyze_extra.txt)을 자동으로 합침.
      // 카카오톡 등 인앱 브라우저는 저장값이 지워지거나 브라우저마다 달라서, 서버 목록을 기준으로 되살림.
      if (new URLSearchParams(location.search).get("me") === "1") {
        const removed = new Set(JSON.parse(localStorage.getItem("osori.removed") || "[]"));
        const add = (meta.owner_extra || []).filter((w) => !state.watch.includes(w.code) && !removed.has(w.code));
        if (add.length) {
          const nm = JSON.parse(localStorage.getItem("osori.names") || "{}");
          add.forEach((w) => (nm[w.code] = w.name));
          localStorage.setItem("osori.names", JSON.stringify(nm));
          state.watch = [...add.map((w) => w.code), ...state.watch];
          localStorage.setItem("osori.watch", JSON.stringify(state.watch));
        }
      }
      renderAll();
    } catch (e) {
      $("#feedList").innerHTML = `<div class="empty">아직 데이터가 없습니다.<br>첫 자동 수집이 끝나면 표시됩니다.</div>`;
      $("#feedNote").textContent = "데이터 없음";
    }
    setTimeout(() => { btn.style.transition = "none"; btn.style.transform = ""; }, 650);
  }
  $("#refreshBtn").onclick = () => loadAll(true);
  setInterval(loadAll, 5 * 60 * 1000); // 열어둔 화면도 5분마다 최신 데이터 확인

  function renderAll() { renderFeed(); renderRadar(); renderThemes(); renderWatch(); }

  // ---------------------------------------------------------------- 탭
  // 노션 리포트(비공개) 탭: 주소에 ?me=1 이 붙은 "오소리 전용 링크"로 열었을 때만 표시.
  // 같은 폰이라도 ?me=1 없는 친구용 링크로 열면 숨김 (기기에 기억하지 않음).
  localStorage.removeItem("osori.reports");
  if (new URLSearchParams(location.search).get("me") === "1") $('nav.bottom button[data-tab="reports"]').hidden = false;
  $$("nav.bottom button").forEach((b) => (b.onclick = () => {
    $$("nav.bottom button").forEach((x) => x.classList.toggle("on", x === b));
    $$(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + b.dataset.tab));
    if (b.dataset.tab === "watch") renderWatch();
    if (b.dataset.tab === "search") loadSearch();
    scrollTo(0, 0);
  }));

  // ---------------------------------------------------------------- 관심종목
  const isWatched = (c) => (state.watch || []).includes(c);
  // ---------------------------------------------------------------- 상세 분석 자동 요청 (오소리 전용 링크)
  // 중계 서버(worker/sync-worker.js) 주소. 비어 있으면 예전처럼 📌 버튼으로 요청.
  const SYNC_URL = "";
  const isOwner = () => new URLSearchParams(location.search).get("me") === "1";
  function autoSync(codes) {
    if (!SYNC_URL || !isOwner()) return;
    const sent = JSON.parse(localStorage.getItem("osori.syncSent") || "{}"), now = Date.now();
    const todo = codes.filter((c) => !(sent[c] > now - 30 * 60 * 1000)).slice(0, 30);
    if (!todo.length) return;
    todo.forEach((c) => (sent[c] = now));
    localStorage.setItem("osori.syncSent", JSON.stringify(sent));
    fetch(SYNC_URL, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ codes: todo }) })
      .then((r) => { if (!r.ok) throw new Error(r.status); })
      .catch(() => { todo.forEach((c) => delete sent[c]); localStorage.setItem("osori.syncSent", JSON.stringify(sent)); });
  }

  function toggleWatch(c, name) {
    const removed = new Set(JSON.parse(localStorage.getItem("osori.removed") || "[]"));
    if (isWatched(c)) removed.add(c); else removed.delete(c); // 직접 뺀 종목은 서버 목록에서 다시 불러오지 않음
    localStorage.setItem("osori.removed", JSON.stringify([...removed]));
    state.watch = isWatched(c) ? state.watch.filter((x) => x !== c) : [c, ...(state.watch || [])]; // 새로 추가한 종목이 맨 위
    const names = JSON.parse(localStorage.getItem("osori.names") || "{}"); names[c] = name;
    localStorage.setItem("osori.names", JSON.stringify(names));
    localStorage.setItem("osori.watch", JSON.stringify(state.watch));
    $$(`.bm[data-code="${c}"]`).forEach((b) => { b.classList.toggle("on", isWatched(c)); b.textContent = isWatched(c) ? "★" : "☆"; });
    renderWatch();
    if (isWatched(c) && !(state.meta && state.meta.index[c])) autoSync([c]);
  }
  const bmBtn = (c, n) => `<button class="bm ${isWatched(c) ? "on" : ""}" data-code="${c}" data-name="${esc(n)}" aria-label="관심종목">${isWatched(c) ? "★" : "☆"}</button>`;
  document.addEventListener("click", (e) => {
    const b = e.target.closest(".bm"); if (b) { e.stopPropagation(); toggleWatch(b.dataset.code, b.dataset.name); }
  }, true);

  // ---------------------------------------------------------------- 이슈 피드
  $$("#feedSeg button").forEach((b) => (b.onclick = () => { state.feedFilter = b.dataset.f; $$("#feedSeg button").forEach((x) => x.classList.toggle("on", x === b)); renderFeed(); }));
  $$("#feedSort button").forEach((b) => (b.onclick = () => { state.feedSort = b.dataset.s; $$("#feedSort button").forEach((x) => x.classList.toggle("on", x === b)); renderFeed(); }));

  function renderFeed() {
    const f = state.feed; if (!f) return;
    $("#cAll").textContent = f.rise.length + f.fall.length; $("#cUp").textContent = f.rise.length; $("#cDown").textContent = f.fall.length;
    let items = state.feedFilter === "up" ? f.rise : state.feedFilter === "down" ? f.fall : [...f.rise, ...f.fall];
    items = [...items].sort(state.feedSort === "pct"
      ? (a, b) => Math.abs(b.chg_pct || 0) - Math.abs(a.chg_pct || 0)
      : (a, b) => ((b.headline && b.headline.time) || "").localeCompare((a.headline && a.headline.time) || ""));
    $("#feedNote").textContent = `${state.feedSort === "pct" ? "등락률 큰 순" : "최신 뉴스 순"} · ${state.meta.updated_at.slice(5)} 기준`;
    $("#feedList").innerHTML = items.length ? items.map(feedCard).join("") :
      `<div class="empty">표시할 종목이 없습니다.</div>`;
  }
  function feedCard(x) {
    const h = x.headline, d = x.disclosure, side = x.chg_pct >= 0 ? "up" : "down";
    const time = h && h.time ? h.time.slice(11, 16) : "";
    const w = Math.min(100, Math.abs(x.chg_pct || 0) / 30 * 100);
    const box = d ? `<a class="disc-box" href="${esc(d.url)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">
        <span class="tag">DART</span><span class="when">${ymd(d.date)} 공시 · ${esc(d.cat)}</span><p>${esc(d.title)}</p></a>`
      : x.news2 ? `<a class="disc-box" href="${esc(x.news2.url)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">
        <span class="tag">${esc(x.news2.press || "뉴스")}</span><span class="when">${esc((x.news2.time || "").slice(5, 16))} 보도</span><p>${esc(x.news2.title)}</p></a>` : "";
    return `<article class="card" data-open="${x.code}" data-name="${esc(x.name)}">
      <div class="card-head"><div><div class="nm">${esc(x.name)}</div>
        <div class="meta">${x.code} · ${esc(x.market)}${time ? " · " + time : ""}${x.limit ? `<span class="badge ${x.limit === "상한가" ? "limit-up" : "limit-down"}">${x.limit}</span>` : ""}</div></div>
        <div style="display:flex;gap:4px;align-items:center"><span class="pill ${cls(x.chg_pct)}">${pct(x.chg_pct)}</span>${bmBtn(x.code, x.name)}</div></div>
      <p class="headline">${h ? esc(h.title) : '<span class="muted">관련 뉴스를 찾지 못했습니다</span>'}</p>
      ${h ? `<div class="meta">${esc(h.press || "")} ${esc(h.time || "")}${x.headline_today ? "" : " · 오늘 기사 아님"}</div>` : ""}
      ${x.extra ? `<div class="extra"><span class="tag">+ 엮인 테마</span>${esc(x.extra.theme)} <span class="${cls(x.extra.chg_pct)}-t">${pct(x.extra.chg_pct)}</span></div>` : ""}
      ${box}
      <div class="bar"><i class="${side}" style="width:${w}%"></i></div>
    </article>`;
  }

  // ---------------------------------------------------------------- 공시 레이더
  const CATS = ["중요 전체", "위험", "자금조달", "실적", "감자", "소송", "최대주주", "계약·수주", "배당", "자사주", "무상증자", "투자·M&A", "기타 주요"];
  const todayStr = () => { const d = new Date(Date.now() + 9 * 3600e3); return d.toISOString().slice(0, 10).replace(/-/g, ""); };
  $("#radarQ").oninput = (e) => { state.radarQ = e.target.value.trim(); state.radarShown = 60; renderRadarList(); };
  $("#todayBtn").onclick = (e) => { state.radarToday = !state.radarToday; e.target.classList.toggle("on", state.radarToday); state.radarShown = 60; renderRadarList(); };
  $$(".alert").forEach((a) => (a.onclick = () => { state.radarCat = a.dataset.cat; state.radarShown = 60; renderRadar(); }));
  $("#radarMore").onclick = () => { state.radarShown += 60; renderRadarList(); };

  function renderRadar() {
    const m = state.meta; if (!m) return;
    $("#radarRange").textContent = `${ymd(m.radar_from)}~${ymd(m.radar_to)}`;
    const cnt = (c) => state.radar.filter((d) => c === "중요 전체" || d.cat === c).length;
    $("#aRisk").textContent = cnt("위험") + "건"; $("#aFund").textContent = cnt("자금조달") + "건";
    $("#catChips").innerHTML = CATS.map((c) => `<button data-c="${c}" class="${state.radarCat === c ? "on" : ""}"><span>${c === "위험" ? '<i class="dot" style="background:var(--risk)"></i>' : c === "자금조달" ? '<i class="dot" style="background:var(--warn)"></i>' : '<i class="dot" style="background:var(--accent)"></i>'}${c}</span><b>${cnt(c)}</b></button>`).join("");
    $$("#catChips button").forEach((b) => (b.onclick = () => { state.radarCat = b.dataset.c; state.radarShown = 60; renderRadar(); }));
    renderRadarList();
  }
  function radarFiltered() {
    const q = state.radarQ.toLowerCase(), t = todayStr();
    return state.radar.filter((d) => (state.radarCat === "중요 전체" || d.cat === state.radarCat)
      && (!state.radarToday || d.date === t)
      && (!q || d.name.toLowerCase().includes(q) || d.title.toLowerCase().includes(q) || (d.code || "").includes(q)));
  }
  function renderRadarList() {
    const list = radarFiltered();
    $("#radarCount").textContent = `주요 공시 ${list.length}건 · 카드를 누르면 3초 핵심 요약이 열립니다.`;
    if (!state.meta.dart_key) { $("#radarList").innerHTML = `<div class="empty">DART 인증키가 아직 등록되지 않았습니다.</div>`; return; }
    $("#radarList").innerHTML = list.length ? list.slice(0, state.radarShown).map(radarCard).join("") : `<div class="empty">조건에 맞는 공시가 없습니다.</div>`;
    $("#radarMore").hidden = list.length <= state.radarShown;
  }
  function radarCard(d) {
    const risk = d.risk === "high";
    return `<article class="card ${risk ? "risk" : ""}" data-sum="${d.rcept_no}">
      <div class="rcard-head"><span class="cat ${d.risk}">${esc(d.cat)}</span><span class="nm">${esc(d.name)}</span><span class="mk">${esc(d.market)}</span><span class="dt">${ymd(d.date)}</span></div>
      <p class="rtitle">${esc(d.title)}</p>
      <div class="links"><span class="sum">⚡ 3초 핵심 요약 보기</span>${d.code ? `<span data-open="${d.code}" data-name="${esc(d.name)}" style="color:var(--accent)">종목 상세 보기 ↗</span>` : '<span class="muted">비상장·코드 없음</span>'}</div>
    </article>`;
  }

  // ---------------------------------------------------------------- 3초 요약 시트
  const RISKTXT = { high: "위험", mid: "주의", low: "참고", info: "정보", good: "호재성" };
  function openSummary(rno) {
    const d = state.radar.find((x) => x.rcept_no === rno); if (!d) return;
    const s = d.summary || {};
    const facts = (s.facts || []);
    $("#sheetContent").innerHTML = `
      <div><span class="cat ${d.risk}">${esc(d.cat)} · ${RISKTXT[d.risk] || ""}</span><span class="flag">⚡ 3초 요약</span></div>
      <div style="margin-top:14px"><h3>${esc(d.name)}</h3><span class="code">${d.code || ""} · ${ymdFull(d.date)}</span></div>
      <p style="margin:6px 0 0;color:var(--ink2)">${esc(d.title)}</p>
      ${d.risk === "high" ? `<div class="box risk"><div class="bt">⚠ ${esc(d.title)}</div>${facts[0] ? `<div>${esc(facts[0].k)} : ${esc(facts[0].v)}</div>` : ""}</div>` : ""}
      ${s.easy ? `<div class="box ${d.risk === "high" ? "risk" : ""}"><div class="bt">ⓘ 이게 무슨 공시인가요? (쉬운 설명)</div><div style="line-height:1.6">${esc(s.easy)}</div></div>` : ""}
      <div class="box"><div class="kv">${facts.length ? facts.map((f) => `<div><div class="k">${esc(f.k)}</div><div class="v">${esc(f.v)}</div></div>`).join("")
        : `<div><div class="v" style="font-weight:500">원문에서 자동 추출할 수 있는 표가 없습니다. 아래 DART 원문에서 확인하세요.</div></div>`}</div></div>
      <p class="note">※ ${s.how ? esc(s.how) + "에서 숫자·사유를 직접 추출했습니다." : "요약 데이터 없음."} 제출인: ${esc(d.filer || "-")}<br>최종 투자 판단 전 하단 원문을 함께 확인하세요.</p>
      <div class="btn-row"><a class="btn" href="${esc(d.url)}" target="_blank" rel="noopener">DART 원문 ↗</a>
        <button class="btn primary" ${d.code ? `data-open="${d.code}" data-name="${esc(d.name)}"` : "disabled"}>종목 상세 보기</button></div>`;
    $("#sheet").hidden = false;
  }
  $$("#sheet [data-close], #info [data-close]").forEach((x) => (x.onclick = () => { x.closest(".sheet").hidden = true; }));

  // ---------------------------------------------------------------- 클릭 라우팅
  document.addEventListener("click", (e) => {
    const o = e.target.closest("[data-open]");
    if (o) { e.stopPropagation(); $("#sheet").hidden = true; openDetail(o.dataset.open, o.dataset.name); return; }
    const s = e.target.closest("[data-sum]");
    if (s) openSummary(s.dataset.sum);
  });

  // ---------------------------------------------------------------- 검색 · 테마
  async function loadSearch() { if (!state.search) { try { state.search = await get("search.json"); } catch { state.search = []; } } }
  $("#stockQ").oninput = async (e) => {
    await loadSearch();
    const q = e.target.value.trim().toLowerCase();
    if (!q) { $("#searchResults").innerHTML = ""; return; }
    const res = state.search.filter((s) => s.n.toLowerCase().includes(q) || s.c.includes(q))
      .sort((a, b) => b.d - a.d || a.n.length - b.n.length).slice(0, 30);
    $("#searchResults").innerHTML = res.length ? res.map((s) => {
      const i = state.meta && state.meta.index[s.c];
      return `<article class="card" data-open="${s.c}" data-name="${esc(s.n)}"><div class="card-head"><div><div class="nm">${esc(s.n)}</div>
        <div class="meta">${s.c}${i ? " · " + esc(i.market || "") : ""}${s.d ? "" : " · 상세 분석 대기"}</div></div>
        <div style="display:flex;gap:4px;align-items:center">${i ? `<span class="pill ${cls(i.chg_pct)}">${pct(i.chg_pct)}</span>` : ""}${bmBtn(s.c, s.n)}</div></div></article>`;
    }).join("") : `<div class="empty">검색 결과가 없습니다.</div>`;
  };
  $$("#themeSort button").forEach((b) => (b.onclick = () => { state.themeSort = b.dataset.s; $$("#themeSort button").forEach((x) => x.classList.toggle("on", x === b)); renderThemes(); }));
  function renderThemes() {
    let t = state.themes.filter((x) => x.chg_pct != null);
    if (state.themeSort === "down") t = [...t].reverse();
    $("#themeNote").textContent = `네이버 증권 테마 ${state.themes.length}개 · ${state.meta.updated_at.slice(5)} 기준 · 종목을 누르면 상세`;
    $("#themeList").innerHTML = t.slice(0, 30).map((x) => `<div class="card theme-card" style="cursor:default">
      <div class="card-head"><div class="nm" style="font-size:17px">${esc(x.name)}</div><span class="pill ${cls(x.chg_pct)}">${pct(x.chg_pct)}</span></div>
      ${x.desc ? `<p class="muted small" style="line-height:1.5">${esc(x.desc.length > 120 ? x.desc.slice(0, 120) + "…" : x.desc)}</p>` : ""}
      <div class="chips stocks">${x.stocks.slice(0, 12).map((s) => `<span class="c" data-open="${s.code}" data-name="${esc(s.name)}" style="cursor:pointer">${esc(s.name)}</span>`).join("")}</div></div>`).join("")
      || `<div class="empty">테마 데이터가 없습니다.</div>`;
  }

  // ---------------------------------------------------------------- 관심종목 탭
  function renderWatch() {
    const names = JSON.parse(localStorage.getItem("osori.names") || "{}");
    if (!state.watch || !state.watch.length) { $("#watchList").innerHTML = `<div class="empty">아직 관심종목이 없습니다.<br>카드의 ☆를 눌러 추가하세요.</div>`; return; }
    const Q = (state.quotes && state.quotes.q) || {};
    const missing = state.watch.filter((c) => !(state.meta && state.meta.index[c]));
    const owner = new URLSearchParams(location.search).get("me") === "1";
    if (owner && missing.length) autoSync(missing);
    const syncBtn = owner && missing.length && SYNC_URL
      ? `<p class="muted small">⏳ 상세 데이터 없는 ${missing.length}종목은 자동으로 분석 요청했어요. 1~2분 뒤 채워집니다.</p>`
      : owner && missing.length
      ? `<a class="sync-btn" target="_blank" rel="noopener" href="https://github.com/ossori/Public/issues/new?title=watchlist-sync&body=${encodeURIComponent(missing.join("\n"))}">📌상세 데이터 없는 종목 새로고침</a>
         <p class="muted small">GitHub 화면이 열리면 "Create"만 누르세요. 1~2분 뒤 상세 데이터가 채워집니다.</p>` : "";
    // 다른 브라우저(카카오톡·사파리 등)로 열면 ☆ 목록이 비어 보임 → 반영해 둔 종목을 불러오는 버튼
    const extra = (state.meta && state.meta.owner_extra) || [];
    const lost = extra.filter((w) => !state.watch.includes(w.code)); // 직접 뺀 종목 포함, 수동으로 다시 불러오기
    const restoreBtn = owner && lost.length
      ? `<button class="sync-btn" id="restoreBtn" style="width:100%;margin-bottom:8px">↩ 반영해 둔 내 관심종목 불러오기 (${lost.length}개)</button>` : "";
    $("#watchList").innerHTML = restoreBtn + syncBtn + state.watch.map((c) => {
      const i = state.meta && state.meta.index[c];
      const q = Q[c]; // [종목명, 시장, 현재가, 등락률]
      if (!names[c] && q) names[c] = q[0];
      const chg = i ? i.chg_pct : q ? q[3] : null;
      const ds = state.radar.filter((d) => d.code === c).slice(0, 2);
      return `<article class="card" data-open="${c}" data-name="${esc(names[c] || c)}"><div class="card-head"><div><div class="nm">${esc(names[c] || c)}</div>
        <div class="meta">${c}${i ? ` · ${num(i.price)}원 · 52주 고점 대비 ${pct(i.from_high_pct)}` : q ? ` · ${num(q[2])}원 · 상세 분석 대기` : " · 시세 불러오는 중"}</div></div>
        <div style="display:flex;gap:4px;align-items:center">${chg != null ? `<span class="pill ${cls(chg)}">${pct(chg)}</span>` : ""}${bmBtn(c, names[c] || c)}</div></div>
        ${i && i.verdict ? `<div class="meta" style="margin-top:8px">저평가 판단: <b>${esc(i.verdict.valuation || "-")}</b> · 추세·수급: <b>${esc(i.verdict.momentum || "-")}</b></div>` : ""}
        ${ds.map((d) => `<div class="extra"><span class="tag">${esc(d.cat)}</span>${ymd(d.date)} ${esc(d.title)}</div>`).join("")}</article>`;
    }).join("");
    const rb = $("#restoreBtn");
    if (rb) rb.onclick = () => {
      const nm = JSON.parse(localStorage.getItem("osori.names") || "{}");
      lost.forEach((w) => (nm[w.code] = w.name));
      localStorage.setItem("osori.names", JSON.stringify(nm));
      state.watch = [...lost.map((w) => w.code), ...state.watch];
      localStorage.setItem("osori.watch", JSON.stringify(state.watch));
      renderWatch();
    };
  }

  // ---------------------------------------------------------------- 종목 상세
  $("#detailBack").onclick = () => { $("#detail").hidden = true; history.replaceState(null, "", location.pathname); };
  async function openDetail(code, name) {
    $("#detail").hidden = false; $("#detail").scrollTop = 0;
    $("#detailTitle").textContent = name || code;
    $("#detailContent").innerHTML = `<div class="empty">불러오는 중…</div>`;
    history.replaceState(null, "", "#" + code);
    let s = state.stockCache[code];
    if (!s) { try { s = await get(`stocks/${code}.json`); state.stockCache[code] = s; } catch { s = null; } }
    if (!s) {
      const q = state.quotes && state.quotes.q[code];
      $("#detailContent").innerHTML = (q ? `<div class="panel" style="margin-bottom:12px"><h4>${esc(q[0])} <small>${esc(q[1])} · ${esc(state.quotes.src)} · ${esc(state.quotes.asof)} 기준</small></h4>
        <div style="font-size:26px;font-weight:800">${num(q[2])}원 <span class="pill ${cls(q[3])}" style="font-size:15px">${pct(q[3])}</span></div></div>` : "") +
        `<div class="empty">이 종목은 이번 갱신의 상세 분석 대상에 들어있지 않습니다.<br>
        (상세 분석은 오늘의 상승·하락 종목, 최근 중요 공시 종목, 등록된 관심종목 목록을 대상으로 10분마다 만들어집니다.)<br><br>
        <a href="https://finance.naver.com/item/main.naver?code=${code}" target="_blank" rel="noopener">네이버 증권에서 보기 ↗</a> ·
        <a href="https://dart.fss.or.kr/dsab007/main.do?option=corp&textCrpNm=${encodeURIComponent(name || code)}" target="_blank" rel="noopener">DART 공시 보기 ↗</a></div>`;
      return;
    }
    $("#detailContent").innerHTML = detailHTML(s);
    bindCharts(s);
  }

  const TAG = { fact: "확인된 사실", outlook: "시장 전망", ai: "AI 추론" };
  const srcLink = (x) => x ? (x.url ? `<a class="s" href="${esc(x.url)}" target="_blank" rel="noopener">[${esc(x.name)}${x.asof ? " · " + esc(x.asof) : ""}]</a>` : `<span class="s">[${esc(x.name)}${x.asof ? " · " + esc(x.asof) : ""}]</span>`) : "";
  const ritems = (arr) => `<ul class="ritems">${arr.map((i) => `<li><span class="tg ${i.t}">${TAG[i.t]}</span>${esc(i.text)}${srcLink(i.src)}</li>`).join("")}</ul>`;
  const stat = (k, v, sub) => `<div class="stat"><div class="k">${k}</div><div class="v">${v ?? NA}${sub ? ` <small>${sub}</small>` : ""}</div></div>`;
  const srcH = (x) => x ? `<small>${esc(x.name)}${x.asof ? "<br>기준 " + esc(x.asof) : ""}</small>` : "";

  function detailHTML(s) {
    const ch = s.chart, fl = s.flow, fin = s.fin, S = s.sources, r = s.report || {};
    const parts = [];
    // 헤더
    parts.push(`<div class="panel"><div class="card-head"><div><div class="nm" style="font-size:22px">${esc(s.name)}</div>
      <div class="meta">${s.code} · ${esc(s.market || "")} · ${esc(s.upjong_name || "")}</div></div>${bmBtn(s.code, s.name)}</div>
      <div style="margin-top:10px"><span class="price-big">${s.price != null ? num(s.price) + "원" : NA}</span>
        <span class="pill ${cls(s.chg_pct)}" style="margin-left:8px">${pct(s.chg_pct)}</span></div>
      <div class="meta">기준 ${esc(S.naver.asof || s.built_at)} · ${esc(S.naver.name)} · 시가총액 ${won(s.mcap)} (${esc(s.mcap_src || "")})</div>
      ${s.one_line ? `<div class="oneline"><span class="tg ai">AI 추론</span><b>한줄 해석</b> · ${esc(s.one_line)}</div>` : ""}
      <div class="legend-tags"><span><span class="tg fact">확인된 사실</span>출처 데이터 그대로</span><span><span class="tg outlook">시장 전망</span>증권사·언론 전망</span><span><span class="tg ai">AI 추론</span>규칙 기반 자동 해석</span></div></div>`);

    // 차트상 현재 위치
    if (ch) {
      const pos = ch.pos52_pct;
      parts.push(`<div class="panel"><h4>차트상 현재 위치 ${srcH(S.naver_chart)}</h4>
        <div id="priceChart"></div>
        <div class="legend"><span><i style="background:var(--ink)"></i>종가</span><span><i style="background:var(--s-ma20)"></i>20일선</span><span><i style="background:var(--s-ma60)"></i>60일선</span><span><i style="background:var(--muted);height:1px;border-top:1px dashed var(--muted)"></i>52주 고/저</span></div>
        <div class="pos-track"><i style="left:${pos ?? 0}%"></i><span style="left:${pos ?? 0}%">현재 ${pos != null ? pos.toFixed(0) + "%" : "-"}</span></div>
        <div class="pos-ends"><span>52주 최저 ${num(ch.low52)}</span><span>52주 최고 ${num(ch.high52)}</span></div>
        <div class="grid2" style="margin-top:12px">
          ${stat("현재가", num(ch.last) + "원", ch.asof)}
          ${stat("52주 고점 대비", `<span class="${cls(ch.from_high_pct)}-t">${pct(ch.from_high_pct)}</span>`)}
          ${stat("52주 최고가", num(ch.high52) + "원", ch.high52_date)}
          ${stat("52주 최저가", num(ch.low52) + "원", ch.low52_date)}
          ${stat("이동평균선", ch.aligned || NA, ch.aligned ? `5:${num(ch.ma["5"])} 20:${num(ch.ma["20"])} 60:${num(ch.ma["60"])} 120:${num(ch.ma["120"])}` : "")}
          ${stat("60일 추세", ch.trend60 ? ch.trend60.label : NA, ch.trend60 ? `회귀 ${pct(ch.trend60.pct)} · 60일 수익률 ${pct(ch.trend60.chg60)}` : "")}
          ${stat("박스권(60일)", ch.box ? (ch.box.is_box ? "박스권" : "박스권 아님") : NA, ch.box ? `${num(ch.box.low)}~${num(ch.box.high)} · 폭 ${ch.box.width_pct}% · 위치 ${ch.box.pos_pct}%${ch.box.breakout ? " · " + ch.box.breakout : ""}` : "")}
          ${stat("최근 거래량 추이", ch.volume.label, `5일 평균 ${num(ch.volume.avg5)}주 = 20일 평균의 ${ch.volume.ratio}%`)}
          ${stat("주가 상승률", `5일 ${pct(ch.returns.d5)}`, `20일 ${pct(ch.returns.d20)} · 60일 ${pct(ch.returns.d60)} · 120일 ${pct(ch.returns.d120)}`)}
          ${stat("20일 평균 거래대금", won(ch.volume.amount20_avg), "종가×거래량 추정")}
        </div>
        <div class="oneline"><span class="tg ai">AI 추론</span><b>한줄 해석</b> · ${esc(ch.comment)}</div></div>`);
    } else parts.push(`<div class="panel"><h4>차트상 현재 위치</h4>${NA}</div>`);

    // 수급
    if (fl) {
      parts.push(`<div class="panel"><h4>외국인 · 기관 수급 ${srcH(S.naver_flow)}</h4>
        <div class="grid2">
          ${stat(`기관 순매수 (최근 ${fl.days}거래일)`, `<span class="${cls(fl.inst_sum)}-t">${fl.inst_label}</span>`, `${num(fl.inst_sum)}주 · 매수일 ${fl.inst_buy_days}/${fl.days}${fl.inst_turn ? " · " + fl.inst_turn : ""}`)}
          ${stat(`외국인 순매수 (최근 ${fl.days}거래일)`, `<span class="${cls(fl.foreign_sum)}-t">${fl.foreign_label}</span>`, `${num(fl.foreign_sum)}주 · 매수일 ${fl.foreign_buy_days}/${fl.days}${fl.foreign_turn ? " · " + fl.foreign_turn : ""}`)}
          ${stat("외국인 지분율 변화", fl.f_ratio_label ? `<span class="${cls(fl.f_ratio_chg)}-t">${fl.f_ratio_label}</span>` : NA, fl.f_ratio_then != null ? `${fl.f_ratio_then}% → ${fl.f_ratio_now}% (${fl.f_ratio_chg > 0 ? "+" : ""}${fl.f_ratio_chg}%p)` : "")}
          ${stat("집계 기간", `${esc(fl.from.slice(5))}~${esc(fl.to.slice(5))}`, "")}
        </div>
        <div style="margin-top:12px;font-size:13px;font-weight:700">일별 순매수 (주)</div>
        <div id="flowChartI"></div><div id="flowChartF"></div>
        <div class="legend"><span><i style="background:var(--s-up)"></i>순매수</span><span><i style="background:var(--s-down)"></i>순매도</span></div>
        <div class="oneline"><span class="tg ai">AI 추론</span><b>한줄 해석</b> · ${esc(fl.comment)}</div></div>`);
    } else parts.push(`<div class="panel"><h4>외국인 · 기관 수급</h4>${NA}</div>`);

    // 최근 이슈
    const news = (s.news || []).map((n) => `<a class="news-item" href="${esc(n.url)}" target="_blank" rel="noopener"><span class="tg outlook">뉴스</span>${esc(n.title)}<small>${esc(n.press || "")} · ${esc(n.time || "")}</small></a>`).join("");
    const discs = (s.disclosures || []).slice(0, 8).map((d) => `<a class="news-item" href="${esc(d.url)}" target="_blank" rel="noopener"><span class="cat ${d.risk}" style="font-size:11px;padding:1px 7px">${esc(d.cat)}</span> ${esc(d.title)}<small>DART · ${ymdFull(d.date)}</small></a>`).join("");
    parts.push(`<div class="panel"><h4>최근 이슈 <small>뉴스: 언론 보도 / 공시: DART</small></h4>${discs}${news}${!discs && !news ? NA : ""}</div>`);

    // 엮인 테마 · 동종업계 흐름
    const th = (s.themes || []).map((t) => `<span class="c">${esc(t.name)} <span class="${cls(t.chg_pct)}-t">${pct(t.chg_pct)}</span></span>`).join("");
    const up = s.upjong;
    const peers = (s.peers || []).map((p) => `<tr data-open="${p.code}" data-name="${esc(p.name)}" style="cursor:pointer"><td>${esc(p.name)}</td><td class="${cls(p.chg_pct)}-t">${pct(p.chg_pct)}</td><td>${won(p.mcap)}</td><td>${p.per ?? "-"}</td><td>${p.pbr ?? "-"}</td></tr>`).join("");
    parts.push(`<div class="panel"><h4>엮인 테마 · 동종업계 흐름 ${srcH(S.naver_theme)}</h4>
      <div class="chips">${th || NA}</div>
      <div style="margin-top:12px;font-size:14px">동일업종 <b>${esc(s.upjong_name || "-")}</b> 오늘 ${up && up.chg_pct != null ? `<b class="${cls(up.chg_pct)}-t">${pct(up.chg_pct)}</b>` : "-"}</div>
      ${peers ? `<div class="scroll-x"><table class="t" style="margin-top:8px"><tr><th>동종 종목</th><th>등락</th><th>시총</th><th>PER</th><th>PBR</th></tr>${peers}</table></div>` : ""}</div>`);

    // 최근 4개 분기 실적
    if (fin) {
      const rows = fin.table.map((q) => q.missing ? `<tr><td>${q.period}</td><td colspan="6" style="text-align:center">데이터 없음</td></tr>` :
        `<tr><td>${q.period}<br><small class="muted">${q.fs}</small></td><td>${won(q.revenue)}<br><small class="${cls(q.rev_yoy)}-t">${pct(q.rev_yoy)}</small></td>
         <td>${won(q.op)}<br><small class="${cls(q.op_yoy)}-t">${q.op_turn || pct(q.op_yoy)}</small></td><td>${won(q.ni)}<br><small class="${cls(q.ni_yoy)}-t">${pct(q.ni_yoy)}</small></td>
         <td>${q.opm != null ? q.opm + "%" : "-"}</td><td><small>${pct(q.rev_qoq)}<br>${pct(q.op_qoq)}</small></td></tr>`).join("");
      parts.push(`<div class="panel"><h4>최근 4개 분기 실적 ${srcH(S.dart_fin)}</h4>
        <div class="scroll-x"><table class="t"><tr><th>분기</th><th>매출<br>(YoY)</th><th>영업이익<br>(YoY)</th><th>순이익<br>(YoY)</th><th>영업<br>이익률</th><th>QoQ<br>매출/영익</th></tr>${rows}</table></div>
        <div class="grid2" style="margin-top:12px">
          ${stat("TTM 매출 증가율", pct(fin.ttm_growth.revenue))}${stat("TTM 영업이익 증가율", pct(fin.ttm_growth.op))}
          ${stat("TTM 순이익 증가율", pct(fin.ttm_growth.ni))}${stat("영업이익률(TTM)", fin.opm_ttm != null ? fin.opm_ttm + "%" : null)}
          ${stat("ROE", fin.roe != null ? fin.roe + "%" : null, "TTM 지배순이익/평균 지배자본")}${stat("ROIC", fin.roic != null ? fin.roic + "%" : null, `세율 ${fin.tax_rate_used}%`)}
          ${stat("PER", fin.per != null ? fin.per + "배" : (fin.per_note ? "산출 불가" : null), fin.per_note || "시총/TTM 지배순이익")}${stat("PBR", fin.pbr != null ? fin.pbr + "배" : null, "시총/지배자본")}
          ${stat("FCF (TTM)", won(fin.fcf), `영업CF ${won(fin.ocf)} − CAPEX ${won(fin.capex)}`)}${stat("부채비율", fin.debt_ratio != null ? fin.debt_ratio + "%" : null, `순현금 ${won(fin.net_cash)}`)}
        </div>${fin.full4 ? "" : '<p class="note">최근 4개 분기 중 일부 데이터가 없어 TTM 지표 일부를 계산하지 않았습니다.</p>'}</div>`);
    } else parts.push(`<div class="panel"><h4>최근 4개 분기 실적</h4>${NA}</div>`);

    // 리스크 (단기/장기)
    const risks = r["하방 리스크"];
    if (risks) parts.push(`<div class="panel"><h4>리스크 요인</h4><div style="font-weight:800;margin-bottom:6px">단기</div>${ritems(risks["단기"])}
      <div style="font-weight:800;margin:12px 0 6px">장기</div>${ritems(risks["장기"])}</div>`);

    // 종합 평가 요약
    if (s.verdict) parts.push(`<div class="panel"><h4>종합 평가 <small>저평가 여부와 상승 가능성은 따로 평가</small></h4><div class="verdict">
      ${stat("저평가 여부", s.verdict.valuation || "판단 불가", s.verdict.fair ? `추정 적정가 ${num(s.verdict.fair[0])}~${num(s.verdict.fair[1])}원` : "")}
      ${stat("주가 상승 가능성(추세·수급)", s.verdict.momentum || "판단 불가")}</div></div>`);

    // 분석 리포트 전체
    const ORDER = ["기업 개요", "핵심 사업 및 매출 구조", "최근 4개 분기 실적", "성장 테마 및 산업 전망", "경쟁사 비교", "밸류에이션", "상승 촉매", "하방 리스크", "투자 아이디어", "종합 평가"];
    const sec = ORDER.filter((k) => r[k]).map((k) => {
      const v = r[k];
      const body = Array.isArray(v) ? ritems(v) : Object.entries(v).map(([kk, vv]) => `<div style="font-weight:700;margin:8px 0 4px">${kk}</div>${ritems(vv)}`).join("");
      return `<details ${k === "기업 개요" ? "open" : ""} style="border-top:1px solid var(--line);padding:10px 0"><summary style="font-weight:800;cursor:pointer">${k}</summary><div style="margin-top:8px">${body}</div></details>`;
    }).join("");
    parts.push(`<div class="panel"><h4>종목 분석 리포트 <small>생성 ${esc(s.built_at)}</small></h4>${sec}</div>`);

    // 출처 및 데이터 기준일
    const srcs = Object.values(S).filter((x) => x).map((x) => `<li>${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.name)}</a>` : esc(x.name)}${x.asof ? ` — 기준 ${esc(x.asof)}` : ""}</li>`).join("");
    parts.push(`<div class="panel"><h4>출처 및 데이터 기준일</h4><ul class="src-list">${srcs}</ul>
      <p class="note">실제 데이터가 없는 항목은 '데이터 없음'으로 표시하며 수치를 만들지 않습니다. 'AI 추론'은 표시된 수치에 정해진 규칙을 적용한 자동 해석이고 투자 권유가 아닙니다. 투자 판단의 책임은 본인에게 있습니다.</p></div>`);
    return parts.join("");
  }

  // ---------------------------------------------------------------- 차트 (SVG, 호버 툴팁)
  const tip = $("#tip");
  const showTip = (e, html) => { tip.innerHTML = html; tip.hidden = false; const x = Math.min(e.clientX + 12, innerWidth - tip.offsetWidth - 8); tip.style.left = x + "px"; tip.style.top = (e.clientY - tip.offsetHeight - 12) + "px"; };
  const hideTip = () => (tip.hidden = true);

  function bindCharts(s) {
    if (s.chart && $("#priceChart")) priceChart($("#priceChart"), s.chart);
    if (s.flow && $("#flowChartI")) {
      flowChart($("#flowChartI"), s.flow.rows, "inst", "기관");
      flowChart($("#flowChartF"), s.flow.rows, "foreign", "외국인");
    }
  }
  function maSeries(c, n) { return c.map((_, i) => (i + 1 >= n ? c.slice(i + 1 - n, i + 1).reduce((a, b) => a + b, 0) / n : null)); }

  function priceChart(el, ch) {
    const data = ch.series, W = 600, H = 220, P = { l: 8, r: 54, t: 12, b: 20 };
    const closes = data.map((d) => d.c);
    const m20 = maSeries(closes, 20), m60 = maSeries(closes, 60);
    const vals = [...closes, ch.high52, ch.low52].filter((v) => v != null);
    const lo = Math.min(...vals) * 0.98, hi = Math.max(...vals) * 1.02;
    const x = (i) => P.l + (i / (data.length - 1)) * (W - P.l - P.r);
    const y = (v) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
    const path = (arr) => arr.map((v, i) => (v == null ? null : `${x(i).toFixed(1)},${y(v).toFixed(1)}`)).filter(Boolean).map((p, i) => (i ? "L" : "M") + p).join("");
    const last = data.length - 1;
    const hl = (v, lab) => `<line x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--muted)" stroke-dasharray="3 3" stroke-width="1"/><text x="${W - P.r + 4}" y="${y(v) + 3}">${lab}</text>`;
    el.innerHTML = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="최근 120거래일 종가와 이동평균선">
      ${hl(ch.high52, "52주高")}${hl(ch.low52, "52주低")}
      <path d="${path(m60)}" fill="none" stroke="var(--s-ma60)" stroke-width="1.5"/>
      <path d="${path(m20)}" fill="none" stroke="var(--s-ma20)" stroke-width="1.5"/>
      <path d="${path(closes)}" fill="none" stroke="var(--ink)" stroke-width="2"/>
      <circle cx="${x(last)}" cy="${y(closes[last])}" r="5" fill="var(--ink)" stroke="var(--card)" stroke-width="2"/>
      <text x="${W - P.r + 4}" y="${y(closes[last]) + 3}" style="fill:var(--ink);font-weight:700">현재</text>
      <text x="${P.l}" y="${H - 4}">${data[0].d.slice(2, 4)}.${data[0].d.slice(4, 6)}.${data[0].d.slice(6)}</text>
      <text x="${W - P.r}" y="${H - 4}" text-anchor="end">${data[last].d.slice(4, 6)}.${data[last].d.slice(6)}</text>
      <line class="xh" x1="0" x2="0" y1="${P.t}" y2="${H - P.b}" stroke="var(--muted)" stroke-width="1" visibility="hidden"/>
      <rect x="0" y="0" width="${W}" height="${H}" fill="transparent"/></svg>`;
    const svg = el.querySelector("svg"), xh = svg.querySelector(".xh");
    const move = (e) => {
      const r = svg.getBoundingClientRect(); const px = (e.clientX - r.left) / r.width * W;
      const i = Math.max(0, Math.min(last, Math.round((px - P.l) / (W - P.l - P.r) * last)));
      xh.setAttribute("x1", x(i)); xh.setAttribute("x2", x(i)); xh.setAttribute("visibility", "visible");
      const d = data[i];
      showTip(e, `${d.d.slice(0, 4)}-${d.d.slice(4, 6)}-${d.d.slice(6)}<br>종가 <b>${num(d.c)}</b>원<br>20일선 ${num(m20[i]) ?? "-"} · 60일선 ${num(m60[i]) ?? "-"}<br>거래량 ${num(d.v)}주`);
    };
    svg.addEventListener("pointermove", move); svg.addEventListener("pointerleave", () => { hideTip(); xh.setAttribute("visibility", "hidden"); });
  }

  function flowChart(el, rows, key, label) {
    const W = 600, H = 90, P = { l: 52, r: 8, t: 8, b: 8 };
    const v = rows.map((r) => r[key] || 0); const m = Math.max(1, ...v.map(Math.abs));
    const bw = (W - P.l - P.r) / v.length; const mid = P.t + (H - P.t - P.b) / 2; const sc = (H - P.t - P.b) / 2 / m;
    el.innerHTML = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${label} 일별 순매수">
      <text x="0" y="${mid + 3}" style="font-weight:700;fill:var(--ink2)">${label}</text>
      <line x1="${P.l}" x2="${W - P.r}" y1="${mid}" y2="${mid}" stroke="var(--line)"/>
      ${v.map((val, i) => { const h = Math.max(1, Math.abs(val) * sc); return `<rect data-i="${i}" x="${P.l + i * bw + 1}" width="${Math.max(1, bw - 2)}" y="${val >= 0 ? mid - h : mid}" height="${h}" rx="2" fill="${val >= 0 ? "var(--s-up)" : "var(--s-down)"}"/>`; }).join("")}
      <rect class="hit" x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent"/></svg>`;
    const svg = el.querySelector("svg");
    svg.addEventListener("pointermove", (e) => {
      const r = svg.getBoundingClientRect(); const px = (e.clientX - r.left) / r.width * W;
      const i = Math.floor((px - P.l) / bw); if (i < 0 || i >= rows.length) return hideTip();
      showTip(e, `${rows[i].date}<br>${label} ${v[i] >= 0 ? "순매수" : "순매도"} <b>${num(v[i])}</b>주<br>종가 ${num(rows[i].close)} (${pct(rows[i].chg_pct)})`);
    });
    svg.addEventListener("pointerleave", hideTip);
  }

  // ---------------------------------------------------------------- 정보
  $("#infoBtn").onclick = () => {
    const m = state.meta || {};
    $("#infoContent").innerHTML = `<h3>오소리 국장 레이더 안내</h3>
      <div class="box"><div class="kv">
        <div><div class="k">마지막 데이터 갱신</div><div class="v">${esc(m.updated_at || "-")} (KST)</div></div>
        <div><div class="k">자동 갱신</div><div class="v">10분마다 (GitHub Actions)</div></div>
        <div><div class="k">이번 갱신 규모</div><div class="v">${m.counts ? `상승 ${m.counts.rise} · 하락 ${m.counts.fall} · 중요 공시 ${m.counts.radar} · 상세 분석 ${m.counts.details}종목` : "-"}</div></div>
      </div></div>
      <div class="box"><div class="bt">데이터 출처</div><ul>
        <li>공시 레이더·재무제표·주식수·CB/BW/유상증자: DART OpenAPI (금융감독원)만 사용</li>
        <li>시세·차트·외국인/기관 수급·테마·업종: 네이버 증권</li>
        <li>기업개요·업종PER·컨센서스: FnGuide(와이즈리포트 제공)</li>
        <li>뉴스: 네이버 증권 종목뉴스 / Google 뉴스</li></ul></div>
      <p class="note">투자 참고용 정보이며 투자 권유가 아닙니다. 데이터 지연·오류가 있을 수 있으니 중요한 판단 전에 원문을 확인하세요.</p>`;
    $("#info").hidden = false;
  };

  loadAll().then(() => { if (location.hash.length === 7) openDetail(location.hash.slice(1)); });
})();
