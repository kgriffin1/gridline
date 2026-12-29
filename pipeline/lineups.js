/* What following the app is worth in wins, against starting whoever Sleeper projects highest. Reads what lineups.py collected and writes totals only. The same test as the app runs on the selected
   league (rivals in app.js): same roster, the league's own scoring and spots, against what the opponent really started. Both sides know who ends up inactive, so neither gains from late scratches.
   node pipeline/lineups.js in.json.gz [site/data/lineups.json] */
const fs = require('fs'), path = require('path'), zlib = require('zlib'), E = require('../site/engine.js'), [, , IN, OUT] = process.argv, SITE = path.join(__dirname, '../site/');
const read = f => JSON.parse(fs.readFileSync(SITE + 'data/' + f)), HX = read('weeks.json'), C = read('model.json').cross, avg = a => a.reduce((x, y) => x + y, 0) / (a.length || 1);
/* The app's own scoring rules, taken from its source so the two can't drift apart */
const src = fs.readFileSync(SITE + 'app.js', 'utf8'), cut = src.slice(src.indexOf('const REC = {'), src.indexOf('function shift(')), { rules, mix, delta } = new Function(cut.replace(/^(let RS = |const cur = ).*$/gm, '') + '\nreturn { rules, mix, delta };')();
const FI = { QB: ['p4', 'p6'], K: ['all'], DST: ['all'] }, SKILL = ['std', 'half', 'ppr'];
function players(w, s) { // as past() in app.js
  const KO = HX.ko[w], V = Object.entries(HX.vw?.[w] || {}).map(([t, x]) => [Date.parse(t), x]).sort((a, b) => a[0] - b[0]), P = {}, W = []; [...new Set(Object.values(KO).map(Date.parse))].sort((a, b) => a - b).forEach(k => { if (!W.length || k - W[W.length - 1] > 36e5) W.push(k); });
  for (const i in HX.pl) { const pos = HX.pl[i][1] === 'DEF' ? 'DST' : HX.pl[i][1], h = HX.wk[w][i], o = P[i] = { id: i, pos, mean: 0, sd: 0, pts: 0, has: !!h, played: !!(h && h[3]), ko: null, vw: [] }; if (!h) continue; Object.assign(o, { team: h[0], opp: h[1], slot: h[2], ko: Date.parse(KO[h[0]]) || null });
    const F = FI[pos] || SKILL, of = L => mix(Object.fromEntries(F.map((k, j) => [k, L[j]])), pos, s) ?? 0, ms = Object.fromEntries(F.map((k, j) => [k, h[4][j]])), y = h[8], skill = pos !== 'K' && pos !== 'DST', d = skill ? delta({ pos, m: ms, stats: { ints: h[6] ?? undefined, fum: h[7] ?? undefined, ...(y ? { pass_yds: y[0], rush_yds: y[1], rec_yds: y[2], tds: y[3] } : {}) } }, s) : 0, step = pos === 'QB' ? (s.pt - 4) / 2 : skill ? 2 * s.by[pos] - 1 : 0, sd = of(h[5]); if (h[3]) { o.mean = of(h[4]) + d; o.sd = sd; }
    o.vw = V.filter(([, x]) => x[i]).map(([t, x]) => [t, x[i][0] + x[i][1] * step + d, x[i][2] * (sd / (h[5][FI[pos] ? 0 : 1] || 1))]); }
  return { P, W };
}
const points = (t, sc, pos) => { let v = 0; for (const n in t) if (sc[n]) v += t[n] * sc[n]; if (!v && (pos === 'K' || pos === 'DST')) v = t.pts_half_ppr || t.pts_std || 0; return Math.max(0, v); };
/* The app's own win chance for a lineup, from each player's forecast at his kickoff */
function chance(a, b, P) { const L = [...a.map(i => [P[i], 1]), ...b.map(i => [P[i], -1])]; let m = 0, v = 0; L.forEach(([p, s], i) => { m += s * p.mean; v += p.sd * p.sd; for (let j = 0; j < i; j++) { const [q, u] = L[j]; if (p.team && p.sd && q.sd && (q.team === p.team || q.team === p.opp)) v += 2 * s * u * p.sd * q.sd * E.rho(p, q, C); } }); return v > 0 ? E.cdf(m / Math.sqrt(v)) : .5; }
function replay(X) {
  const s = rules(X.scoring), slots = X.slots.filter(k => E.FLEX[k]), R = [], win = (a, b) => a > b ? 1 : a === b ? .5 : 0; let off = 0, seen = 0;
  X.weeks.forEach((w, n) => { if (!HX.wk[w]) return; const { P, W } = players(w, s), val = {}; for (const i in X.proj[w]) if (P[i]) val[i] = points(X.proj[w][i], X.scoring, P[i].pos);
    X.leagues.forEach((L, l) => { const T = L[n] || []; T.forEach(t => { for (const i in t.pp) if (P[i]) P[i].pts = t.pp[i]; });
      for (const t of T) { const o = t.m != null && T.find(u => u !== t && u.m === t.m); if (!o) continue; const sum = ids => ids.reduce((a, i) => a + P[i].pts, 0), on = x => x.s.filter(i => P[i]), ids = t.p.filter(i => P[i] && (P[i].has ? P[i].played : val[i] > 0)), pl = E.top(ids.filter(i => val[i] > 0), slots, i => P[i].pos, i => val[i]);
        const gl = E.follow({ slots, ids, opp: on(o), val }, W, P, C), av = E.follow({ slots, ids, opp: on(o), val }, W, P, C, 'av'), a = sum(gl), b = sum(pl); seen++; if (Math.abs(sum(on(t)) - t.pts) > .05) off++;
        R.push({ w, l, a: win(a, o.pts), b: win(b, o.pts), c: win(t.pts, o.pts), v: win(sum(av), o.pts), pa: a - b, pv: sum(av) - b, pc: a - t.pts, claim: chance(gl, on(o), P) - chance(pl, on(o), P), n: gl.filter(i => !pl.includes(i)).length, short: slots.length - gl.length, shp: slots.length - pl.length }); } }); });
  const G = 14, pv = f => +E.weekly(R.map(r => [r.w, f(r)])).p?.toFixed(4), r3 = x => x == null ? null : +x.toFixed(3), est = (f, k = 1) => { const e = E.weekly(R.map(r => [r.w, f(r)])); return [e.m, e.lo, e.hi].map(x => x == null ? null : r3(x * k)); };
  return { games: G, n: R.length, wins: est(r => r.a - r.b, G), p: pv(r => r.a - r.b), pts: est(r => r.pa), pPts: pv(r => r.pa), pStarted: pv(r => r.a - r.c), avgWins: est(r => r.v - r.b, G), avgPts: est(r => r.pv), overStarted: est(r => r.a - r.c, G), sleeperOverStarted: est(r => r.b - r.c, G), ptsOverStarted: est(r => r.pc), claim: r3(avg(R.map(r => r.claim)) * G), same: r3(avg(R.map(r => r.n ? 0 : 1))), swaps: r3(avg(R.map(r => r.n))), short: r3(avg(R.map(r => r.short))), shortSleeper: r3(avg(R.map(r => r.shp))), scoreOff: r3(off / seen), byWeek: E.weekly(R.map(r => [r.w, r.a - r.b])).wk.map(x => r3(x * G)) };
}
if (require.main === module) {
  const X = JSON.parse(zlib.gunzipSync(fs.readFileSync(IN))), r = replay(X); console.log('result', JSON.stringify(r));
  if (OUT) fs.writeFileSync(OUT, JSON.stringify({ season: X.season, first: Math.min(...X.weeks), last: Math.max(...X.weeks), leagues: X.leagues.length, ...Object.fromEntries(['games', 'n', 'wins', 'p', 'pts', 'pPts', 'overStarted', 'sleeperOverStarted', 'claim', 'same', 'swaps'].map(k => [k, r[k]])) }));
}
module.exports = { replay, players, rules, points };
