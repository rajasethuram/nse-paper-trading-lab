// The dark website on the free host: there is no server behind it. screens.py worked out every answer before, online.py locked the files,
// and this script opens them and gives them to the page instead of the server. The few answers that depend on what somebody types are worked out here.
(() => {
const LOCKED = location.hostname.endsWith(".github.io"), FRESH = 120000;
const kept = {get: () => { try { return localStorage.getItem("lab-key"); } catch { return null; } }, set: v => { try { localStorage.setItem("lab-key", v); } catch {} }};
const files = {};                                                                       // name: {at, x: promise}
let key = (/k=([\w-]{43})/.exec(location.hash) || [])[1] || kept.get(), asking = null;

async function read(name) {
  const r = await fetch(name + (LOCKED ? ".bin" : ".json"), {cache: "no-cache"});
  if (!r.ok) throw `${name}: ${r.status}`;
  return open(r);
}
async function open(r) {
  if (!LOCKED) return r.json();
  const b = new Uint8Array(await r.arrayBuffer());
  for (;;) {
    if (!key) await unlock();
    try {
      const raw = Uint8Array.from(atob(key.replace(/-/g, "+").replace(/_/g, "/") + "="), c => c.charCodeAt(0));
      const plain = await crypto.subtle.decrypt({name: "AES-GCM", iv: b.slice(0, 12)}, await crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["decrypt"]), b.slice(12));
      kept.set(key);
      return new Response(new Blob([plain]).stream().pipeThrough(new DecompressionStream("gzip"))).json();
    } catch { key = null; }
  }
}
// The key comes with the private link, behind the # sign: the browser keeps it and never sends it anywhere.
function unlock() {
  return asking ||= new Promise(done => {
    const el = document.createElement("div");
    el.id = "locked"; el.style.cssText = "position:fixed;inset:0;z-index:50;background:var(--bg);display:grid;place-items:center;padding:24px";
    el.innerHTML = `<form class="card" style="max-width:440px;width:100%"><h1 style="font-size:24px;margin:0 0 8px">This page is locked</h1><p class="sub" style="margin:0 0 14px">Open your private link once on this device. Or paste it here:</p><input class="q" aria-label="Private link" autocomplete="off" autocapitalize="off" spellcheck="false" style="width:100%;font-size:16px;min-height:44px"><button class="askbtn" style="margin-top:12px;min-height:44px">Open</button></form>`;
    document.body.append(el);
    el.querySelector("form").onsubmit = e => { e.preventDefault(); const m = /([\w-]{43})\s*$/.exec(el.querySelector("input").value); if (m) { key = m[1]; el.remove(); asking = null; done(); } };
  });
}
function file(name) {
  const f = files[name], old = f && Date.now() - f.at > (name === "now" || name === "market" ? FRESH : 15 * FRESH);
  if (f && !old) return f.x;
  const x = read(name);
  files[name] = {at: Date.now(), x};
  x.catch(() => { if (f) files[name] = f; else delete files[name]; });                   // no connection for a moment: what is here stays
  return f ? x.catch(() => f.x) : x;
}

// ---------- live prices: live_feed.py writes a small file every minute, with a new name each time. It is laid over the full files ----------
const RAW = LOCKED ? `https://raw.githubusercontent.com/${location.hostname.split(".")[0]}/${location.pathname.split("/")[1]}/live/` : "live/", END = LOCKED ? ".bin" : ".json", laid = {};
let live = null, seenAt = 0, searching = false;
const missed = {};
const india = () => new Date(Date.now() + 198e5), hours = () => { const d = india(), m = d.getUTCHours() * 60 + d.getUTCMinutes(); return d.getUTCDay() % 6 && m >= 556 && m < 960; };
async function newest() {
  const slot = Math.floor((Date.now() - 38000) / 60000);                                  // a name that is asked for too early stays unknown for five minutes
  for (let n = slot; n > slot - 6 && n > seenAt; n--) { if (missed[n] > 2) continue; const r = await fetch(RAW + "live-" + n + END); if (r.ok) return [n, r]; missed[n] = (missed[n] || 0) + 1; }
  if (seenAt || !LOCKED) return null;                                                     // a longer pause of the server: ask GitHub what the newest one is
  const list = await fetch(`https://api.github.com/repos/${RAW.split("/").slice(3, 5).join("/")}/contents/?ref=live`); if (!list.ok) return null;
  const n = Math.max(0, ...(await list.json()).map(f => +(/^live-(\d+)/.exec(f.name) || [])[1] || 0));
  return n ? [n, await fetch(RAW + "live-" + n + END)] : null;
}
async function tick() {
  if (searching || document.hidden || !hours() || LOCKED && !key) return;
  searching = true;
  try {
    const got = await newest(); if (!got || !got[1].ok) return;
    const x = await open(got[1]); seenAt = got[0];
    if (x.at.slice(0, 10) !== india().toISOString().slice(0, 10)) return;
    const full = (await file("now"))["/api/summary"].updated || "";
    if (x.from > full) delete files.now;                                                  // the full files are newer than the ones here
    live = x; dispatchEvent(new Event("lab-live"));
  } catch (e) { console.warn("live", e); } finally { searching = false; }
}
setInterval(tick, 10000); document.addEventListener("visibilitychange", tick);
const LAY = {
  market: x => live.market.at > x.at ? {...x, ...live.market} : x,
  records: x => (x[0].updated || "") >= live.now.updated ? x : x.map(r => r.k === "now" ? {...r, ...live.now} : r.k === "day" && r.day === live.day.day ? live.day : r),
  minutes: async x => {
    const out = {...x}, from = Date.parse(live.at.slice(0, 10) + "T00:00:00Z") / 1000, rest = live.bars ? await (files["bars-" + live.bars] ||= {x: fetch(RAW + "bars-" + live.bars + END).then(open)}).x.catch(() => ({})) : {};
    for (const [s, rows] of [...Object.entries(rest), ...Object.entries(live.minutes)]) if (rows.length && rows.at(-1)[0] >= ((x[s] || []).at(-1) || [0])[0]) out[s] = [...(x[s] || []).filter(b => b[0] < from), ...rows];
    return out;
  },
  now: x => {
    if ((x["/api/summary"].updated || "") >= live.at) return x;
    const out = {...x, ...live.answers}, m = live.market, day = live.at.slice(0, 10), ours = new Set((live.day.trades || []).map(t => t.s));
    for (const [u, a] of Object.entries(live.answers)) if (a.part) out[u] = {...x[u], ...a.part};
    for (const [u, a] of Object.entries(live.answers)) if (a.same) out[u] = out[a.same]; else if (a.more) out[u] = {...a, candles: (x[u] || {}).candles ? x[u].candles.filter(c => c.time < a.candles[0].time).concat(a.candles) : null};
    for (const u of Object.keys(x)) if (u.startsWith("/api/map")) {
      const one = u.endsWith("=1d"), stocks = x[u].stocks.map(s => { const p = m.s[s.s]; return p ? {...s, close: p[0], chg: one ? p[1] : Math.round(((1 + s.chg / 100) * p[0] / s.close - 1) * 1e4) / 100, val: one ? p[2] : s.val, traded: s.traded || ours.has(s.s)} : s; });
      out[u] = {...x[u], date: day, stocks, up: stocks.filter(s => s.chg > 0).length, down: stocks.filter(s => s.chg < 0).length};
    }
    return out;
  },
};
async function seen(name) {                                                               // a full file with the newest minute on top
  const x = await file(name); if (!live || !LAY[name]) return x;
  const l = laid[name]; if (l && l.x === x && l.live === live) return l.y;
  const y = await LAY[name](x); laid[name] = {x, live, y}; return y;
}
const shelf = s => String([...s].reduce((a, c) => a + c.charCodeAt(0), 0) % 32).padStart(2, "0");
const copy = x => structuredClone(x), no = why => Promise.reject(why);

async function find(name, url) { const x = (await seen(name))[url]; return x === undefined ? undefined : copy(x); }

// ---------- candles ----------
const INDEX = {"NIFTY 50": "Nifty 50", "NIFTY BANK": "Bank Nifty", "INDIA VIX": "Fear index"};
async function daily(sym) {
  const box = await file("c-" + shelf(sym)), p = box.s[sym], out = [];
  if (p) {
    const [step, size, [from, ...gaps], c, o, h, l, v] = p, none = new Set(gaps), f = x => Math.round(x * step) / 100;
    let at = from, close = 0;
    c.forEach((d, i) => { while (none.has(at)) at++; close += d; const a = close + o[i]; out.push({time: box.days[at++], open: f(a), high: f(Math.max(a, close) + h[i]), low: f(Math.min(a, close) - l[i]), close: f(close), volume: v[i] * size}); });
  }
  return out;
}
async function newestCandle(sym, c) {                                                      // the price of this moment is the end of today's candle
  const m = await seen("market"), i = m.index.find(x => x[0] === INDEX[sym]), now = i ? [i[1], i[2], 0] : m.s[sym], day = m.at.slice(0, 10), last = c.at(-1);
  if (!now || !last || last.time > day) return c;
  const p = now[0], v = Math.round(now[2] * 1e7 / p);
  if (last.time === day) return [...c.slice(0, -1), {...last, high: Math.max(last.high, p), low: Math.min(last.low, p), close: p, volume: v || last.volume}];
  return [...c, {time: day, open: last.close, high: Math.max(last.close, p), low: Math.min(last.close, p), close: p, volume: v}];
}
async function chart(sym, q) {
  sym = sym.toUpperCase();
  const all = await seen("now"), tf = q.get("tf") || "1d", day = q.get("day"), bars = (await seen("minutes"))[sym];
  const base = copy(all[`/api/chart/${sym}?tf=1d`] || {symbol: sym, candles: null, trades: [], idea: null}), step = {"1m": 60, "5m": 300, "15m": 900}[tf];
  base.has_intraday = !!bars;
  if (!step) { base.tf = "1d"; base.candles = await newestCandle(sym, base.candles || await daily(sym)); if (q.get("days")) base.candles = base.candles.slice(-Math.max(+q.get("days"), 250)); return base; }
  if (day && all[`/api/chart/${sym}?tf=5m&day=${day}`] && tf === "5m") return copy(all[`/api/chart/${sym}?tf=5m&day=${day}`]);
  const days = [...new Set((bars || []).map(b => Math.floor(b[0] / 86400)))].slice(-Math.max(1, +q.get("days") || 5)), want = day ? Date.parse(day + "T00:00:00Z") / 864e5 : null, out = [];
  for (const [t, o, h, l, c, v] of bars || []) {
    const d = Math.floor(t / 86400);
    if (want != null ? d !== want : !days.includes(d)) continue;
    const at = t - t % step, x = out.at(-1);
    if (x && x.time === at) { x.high = Math.max(x.high, h); x.low = Math.min(x.low, l); x.close = c; x.volume += v || 0; } else out.push({time: at, open: o, high: h, low: l, close: c, volume: v || 0});
  }
  return {...base, tf, candles: out};
}
async function quotes(list) {
  const m = await seen("market"), out = {};
  for (const s of list) {
    const i = INDEX[s] && m.index.find(x => x[0] === INDEX[s]), x = i ? [i[1], i[2]] : m.s[s];
    if (x) out[s] = {price: x[0], prev: Math.round(x[0] / (1 + x[1] / 100) * 100) / 100, chg_pct: x[1], asof: m.at.replace("T", " ")};
  }
  return out;
}
async function search(q) {
  q = q.trim().toUpperCase(); if (!q) return [];
  const {s} = await file("stocks"), rank = (k, x) => k === q ? 0 : k.startsWith(q) ? 1 : x[0].toUpperCase().includes(q) ? 2 : 3;
  return Object.entries(s).map(([k, x]) => [rank(k, x), k, x]).filter(r => r[0] < 3).sort((a, b) => a[0] - b[0] || b[2][2] - a[2][2]).slice(0, 12).map(([, k, x]) => ({symbol: k, close: x[3], turnover: x[2] * 1e7}));
}

// ---------- the ask box: the rules of ask.py ----------
const WHERE = {chart: "#chart", map: "#map", heat: "#map", replay: "#replay", bubble: "#home", "swing": "#momentum", "day trade": "#intraday", intraday: "#intraday", news: "#news", lab: "#lab", test: "#lab", "f&o": "#fno", option: "#fno", report: "#journal", diary: "#journal", history: "#trades", guess: "#calls",
  loss: "#losses", fix: "#fixes", rule: "#rules", word: "#words", days: "#days", "big trader": "#bets"};
const EX = ["how did I do today", "best trade this week", "worst trade this month", "what am I holding", "CUPID", "how is the market", "which method works best", "open the heat map"];
const STOP = new Set("how did do the was why what is are today week month best worst trade trades open show me my and for on of it in market skipped about tell holding nifty map chart replay news lab this ever win rate method".split(" "));
const rs = x => x == null ? "—" : (x < 0 ? "−₹" : "₹") + Math.abs(x).toLocaleString("en-IN", {maximumFractionDigits: 2});
const back = n => new Date(Date.now() + 198e5 - n * 864e5).toISOString().slice(0, 10);
async function ask(q) {
  const l = q.toLowerCase().trim();
  if (!l) return {kind: "help", title: "Ask me about your trades", lines: ["Try one of these:"], examples: EX};
  for (const [k, go] of Object.entries(WHERE)) if (/\b(open|go to|show)\b/.test(l) && l.includes(k)) return {kind: "nav", title: "Opening " + k, lines: [], go};
  const [all, m, book] = await Promise.all([seen("now"), seen("market"), file("stocks")]), T = copy(all["/api/trades"]), nm = x => typeof nice === "function" ? nice(x).replace(/<[^>]+>/g, "") : x;
  const line = t => `**${t.symbol}** (${nm(t.setup)}, ${t.entry_time.slice(0, 10)}): ${rs(t.net_pnl)}`, done = T.filter(t => t.net_pnl != null);
  const sym = (q.match(/[A-Za-z0-9&-]{2,}/g) || []).sort((a, b) => b.length - a.length).filter(w => !STOP.has(w.toLowerCase())).map(w => w.toUpperCase()).find(w => book.s[w] || m.s[w]);
  const held = [["Swing book", all["/api/momentum-book"]], ["Calm trial", (all["/api/momentum-book"] || {}).calm]].flatMap(([b, x]) => ((x || {}).positions || []).map(p => ({...p, b})));
  if (sym) {
    const x = m.s[sym], mine = T.filter(t => t.symbol === sym), own = held.filter(p => p.symbol === sym), idea = (all["/api/predictions"] || []).find(p => p.symbol === sym), lines = [];
    if (book.s[sym]?.[0]) lines.push(book.s[sym][0]);
    if (x) lines.push(`Price **${rs(x[0])}** at ${m.at.slice(11)} on ${m.at.slice(0, 10)} (${x[1] >= 0 ? "+" : ""}${x[1]}% that day).`);
    own.forEach(p => lines.push(`${p.b}: ${p.qty} shares bought at ${rs(p.avg_price)}, now **${rs(p.pnl)}**.`));
    if (idea?.status === "blocked") lines.push(`The latest idea (${idea.session_date}) was **skipped**: ${idea.status_note}.`);
    lines.push(mine.length ? `The lab traded it **${mine.length}** time${mine.length > 1 ? "s" : ""}, total ${rs(mine.reduce((a, t) => a + (t.net_pnl || 0), 0))} after charges.` : own.length ? "" : "The lab has never traded it.");
    return {kind: "stock", title: sym, lines: lines.filter(Boolean), symbol: sym, cards: mine.slice(0, 3), go: "#chart/" + encodeURIComponent(sym), go_label: "Open full chart"};
  }
  if (/method|setup|strategy|works|win rate/.test(l)) {
    const by = {}; done.forEach(t => { const b = by[t.setup] ||= [0, 0, 0]; b[0]++; b[1] += t.net_pnl > 0; b[2] += t.net_pnl; });
    return {kind: "list", title: "Buy methods, best to worst (after charges)", lines: Object.entries(by).sort((a, b) => b[1][2] - a[1][2]).map(([k, [n, w, p]]) => `**${nm(k)}**: ${n} trade${n > 1 ? "s" : ""}, ${Math.round(w / n * 100)}% won, total ${rs(p)}`)};
  }
  if (/\b(best|worst|biggest|top)\b/.test(l)) {
    const [w, from] = l.includes("today") ? ["today", back(0)] : l.includes("month") ? ["this month", back(31)] : /ever|all/.test(l) ? ["so far", "2000"] : ["this week", back(7)], bad = l.includes("worst");
    const r = done.filter(t => t.entry_time.slice(0, 10) >= from).sort((a, b) => bad ? a.net_pnl - b.net_pnl : b.net_pnl - a.net_pnl).slice(0, 5);
    return r.length ? {kind: "list", title: `${bad ? "Worst" : "Best"} trades ${w}`, lines: r.map(line), symbol: r[0].symbol, cards: r.slice(0, 3)} : {kind: "list", title: "No finished trades " + w, lines: []};
  }
  if (/hold|open position|own|positions/.test(l)) {
    const o = T.filter(t => !t.exit_time);
    return {kind: "list", title: `Holding ${held.length + o.length} stocks`, lines: [...o.map(t => `**${t.symbol}** ${t.direction === "SHORT" ? "sold first" : "bought"} ${t.entry_time.slice(0, 10)} at ${rs(t.entry_price)}`), ...held.sort((a, b) => a.pnl - b.pnl).map(p => `**${p.symbol}** (${p.b.toLowerCase()}): ${rs(p.pnl)}`)], go: "#momentum", go_label: "Open the swing book"};
  }
  if (/market|nifty|breadth/.test(l)) {
    const n = m.index.find(x => x[0] === "Nifty 50"), v = Object.values(m.s), up = v.filter(x => x[1] > 0).length;
    return {kind: "market", title: "The market", lines: [n ? `Nifty 50 ${n[2] >= 0 ? "rose" : "fell"} **${Math.abs(n[2])}%** to ${n[1].toLocaleString("en-IN")} (${m.at.replace("T", " ")}).` : "", `**${up} of ${v.length}** stocks went up (${Math.round(up / v.length * 100)}%).`].filter(Boolean), symbol: "NIFTY 50", go: "#map", go_label: "Open the heat map"};
  }
  if (/today|how did|profit|loss|p&l|pnl|result|yesterday/.test(l)) {
    const days = [...new Set(T.filter(t => t.style === "intraday").map(t => t.entry_time.slice(0, 10)))].sort(), day = l.includes("yesterday") ? days.filter(d => d < back(0)).at(-1) : days.at(-1), r = T.filter(t => t.style === "intraday" && t.entry_time.startsWith(day)).sort((a, b) => b.net_pnl - a.net_pnl);
    const f = r.filter(t => t.net_pnl != null), net = f.reduce((a, t) => a + t.net_pnl, 0);
    return {kind: "list", title: "How the day went", lines: f.length ? [`On **${day}** the day trades ${net >= 0 ? "made" : "lost"} **${rs(Math.abs(net))}** ${f.some(t => t.exit_reason === "now") ? "so far, they are still running" : "after charges"}: ${f.length} trades, ${f.filter(t => t.net_pnl > 0).length} in profit.`, `Best: ${line(f[0])}.`, `Worst: ${line(f.at(-1))}.`] : [`The ${r.length} day trades of ${day} are still running. Their profit so far stands on the first page.`], cards: f.length > 1 ? [f[0], f.at(-1)] : r.slice(0, 3)};
  }
  return {kind: "help", title: "I didn't catch that", lines: ["I answer questions about your own trades, ideas and the market. Try:"], examples: EX};
}

// ---------- the one door ----------
async function get(address) {
  const u = new URL(address, "http://x"), p = decodeURIComponent(u.pathname), q = u.searchParams, url = p + (u.search ? "?" + decodeURIComponent(u.search.slice(1)) : ""), sym = p.split("/").pop();
  if (p.startsWith("/api/chart/")) return chart(sym, q);
  if (p === "/api/quotes") return quotes(q.get("s").split(","));
  if (p === "/api/search") return search(q.get("q"));
  if (p === "/api/ask") return ask(q.get("q") || "");
  if (p.startsWith("/api/fno/")) return await find("options", p) ?? {error: `No futures or options for ${sym}. NSE has them for about 210 companies and 5 indices.`};
  if (p === "/api/strategies") return await find("strategies", p) ?? no("not here yet");
  if (/^\/api\/(profile|pattern|results)\//.test(p)) {
    const x = await find("page-" + shelf(sym), p);
    return x ?? (p.includes("results") ? {symbol: sym, quarters: []} : p.includes("pattern") ? no("no patterns") : {error: `${sym} is traded too little for a full page. Its candles are on the Chart page.`});
  }
  if (p.startsWith("/api/replay/")) return await find("evening", p) ?? {error: "This day is replayed in the evening, after the market has closed."};
  const live = await find("now", url) ?? await find("now", p);
  if (live !== undefined) return live;
  return await find("evening", url) ?? await find("evening", p) ?? no("not here");
}
window.LAB = {get, seen, tick, get key() { return key; }};

// ---------- the pages only the online website has: days with reasons, losses, repairs, tests, rules, words. They live in more.html ----------
const MORE = [["market", "Market now", "What goes up and down at this moment"], ["days", "Every day explained", "What we traded each day, why, and what we learned"], ["losses", "Losses explained", "The cause of every loss"], ["fixes", "What was fixed", "Each repair, and what it changed"],
  ["tests", "All tested ideas", "Every idea, and whether it passed"], ["rules", "Our rules", "How we trade, in plain words"], ["words", "Words", "Trading words with a small test"], ["bets", "Big traders", "What funds and big buyers do"]];
const WAS = {stocks: "stock", all: "trades"};                                             // addresses of the green website that stood here before
window.LAB.route = hash => {
  let h = decodeURIComponent((hash || "").replace(/^#/, "")), m;
  if (!h || h.startsWith("k=")) return "home";
  if (m = /^stock-(.+)$/.exec(h)) h = "chart/" + encodeURIComponent(m[1]);
  if (m = /^day-(.+)$/.exec(h)) h = "days/" + m[1];
  h = WAS[h] || h;
  const [id, arg] = h.split("/"), s = document.getElementById(id), f = s && s.querySelector("iframe");
  if (f) { const to = id === "days" && arg ? "day-" + arg : id; if (!f.src) f.src = "more.html#" + to; else if (f.contentWindow.location.hash !== "#" + to) f.contentWindow.location.replace("#" + to); }
  return s ? h : "home";
};
window.LAB.open = h => { const x = h.replace(/^#/, ""); location.hash = {swing: "momentum", home: "home"}[x] || x; };         // a link inside such a page
{
  const menu = document.querySelector("nav .menu"), end = document.body;
  menu.insertAdjacentHTML("afterbegin", MORE.map(([id, t, w]) => `<a href="#${id}">${t}<small>${w}</small></a>`).join(""));
  for (const [id, t] of MORE) { const s = document.createElement("section"); s.id = id; s.hidden = true; s.innerHTML = `<iframe title="${t}" style="display:block;width:100%;border:0;min-height:80vh;background:var(--bg)"></iframe>`; end.insertBefore(s, document.querySelector("section").nextSibling); }
}
})();
