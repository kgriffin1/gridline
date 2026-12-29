/* What following the app is worth in wins, against starting whoever the platform projects highest. Reads what lineups.py collected and writes totals only.
   Both sides know who ends up inactive, so neither gains from late scratches.
   node pipeline/lineups.js in.json.gz site/data/lineups.json */
const fs = require('fs'), zlib = require('zlib'), E = require('../site/engine.js'), [, , IN, OUT] = process.argv;
const X = JSON.parse(zlib.gunzipSync(fs.readFileSync(IN))), HX = JSON.parse(fs.readFileSync('site/data/weeks.json')), C = JSON.parse(fs.readFileSync('site/data/model.json')).cross, GAMES = 14;
const avg = a => a.reduce((x, y) => x + y, 0) / a.length, SL = ['QB', 'RB', 'RB', 'WR', 'WR', 'TE', 'FLEX', 'FLEX'];
function players(w, f) { // f: which saved format, and the platform's name for it
  const KO = HX.ko[w], V = Object.entries(HX.vw?.[w] || {}).map(([t, x]) => [Date.parse(t), x]).sort((a, b) => a[0] - b[0]), P = {}, pr = X.proj[w], st = X.stat[w], W = [], T = [...new Set(Object.values(KO).map(Date.parse))].sort((a, b) => a - b);
  T.forEach(k => { if (!W.length || k - W[W.length - 1] > 36e5) W.push(k); });
  for (const i of new Set([...Object.keys(HX.wk[w]), ...Object.keys(pr), ...Object.keys(st)])) { const h = HX.wk[w][i], n = HX.pl[i]; if (!n || !['QB', 'RB', 'WR', 'TE'].includes(n[1])) continue; const j = n[1] === 'QB' ? 0 : f.ix, on = !!(h ? h[3] : (st[i] || {}).gp);
    P[i] = { id: i, pos: n[1], has: !!h, team: h && h[0], opp: h && h[1], slot: h && h[2], ko: h ? Date.parse(KO[h[0]]) : null, played: on, mean: on && h ? h[4][j] : 0, sd: on && h ? h[5][j] : 0, pts: (st[i] || {})[f.key] || 0, plat: on ? (pr[i] || {})[f.key] || 0 : 0, vw: h ? V.filter(v => v[1][i]).map(([t, x]) => [t, x[i][0] + (n[1] === 'QB' ? 0 : x[i][1] * f.step), x[i][2] * (h[5][j] / (h[5][n[1] === 'QB' ? 0 : 1] || 1))]) : [] }; }
  return { P, W };
}
/* The app's own win chance for a lineup, from each player's forecast at his kickoff */
function chance(a, b, P) { const L = [...a.map(i => [P[i], 1]), ...b.map(i => [P[i], -1])]; let m = 0, v = 0; L.forEach(([p, s], i) => { m += s * p.mean; v += p.sd * p.sd; for (let j = 0; j < i; j++) { const [q, u] = L[j]; if (p.team && (q.team === p.team || q.team === p.opp)) v += 2 * s * u * p.sd * q.sd * E.rho(p, q, C); } }); return v > 0 ? E.cdf(m / Math.sqrt(v)) : .5; }
function replay(slots, f, deep = 99) {
  const R = [], miss = [[], [], []];
  for (const w of X.weeks) {
    if (!HX.wk[w]) continue; const { P, W } = players(w, f); Object.values(P).forEach(p => { if (p.has && p.played && p.plat >= 5 && p.mean >= 5) { miss[0].push(Math.abs(p.pts - p.plat)); miss[1].push(Math.abs(p.pts - p.mean)); miss[2].push(p.pts - p.plat); } });
    X.leagues.forEach((L, l) => { const T = L[X.weeks.indexOf(w)]; if (!T) return; const best = T.map(t => { t.ids = t.p.filter(i => P[i] && P[i].played).sort((a, b) => P[b].plat + P[b].mean - P[a].plat - P[a].mean).slice(0, deep); return E.top(t.ids.filter(i => P[i].plat > 0), slots, i => P[i].pos, i => P[i].plat); }), val = Object.fromEntries(Object.values(P).map(p => [p.id, p.plat])), sc = ids => ids.reduce((a, i) => a + P[i].pts, 0), win = (a, b) => a > b ? 1 : a === b ? .5 : 0;
      T.forEach((t, k) => { const o = T.findIndex((u, j) => j !== k && u.m != null && u.m === t.m); if (o < 0 || best[k].length < slots.length || best[o].length < slots.length) return; const g = { slots, ids: t.ids, opp: best[o], val }, a = E.follow(g, W, P, C, 'ps'), b = E.follow(g, W, P, C, 'av'), y = sc(best[o]), z = sc(best[k]);
        R.push({ w, l, c: chance(a, best[o], P) - chance(best[k], best[o], P), a: win(sc(a), y), b: win(sc(b), y), z: win(z, y), pa: sc(a) - z, pb: sc(b) - z, n: a.filter(i => !best[k].includes(i)).length, short: slots.length - a.length, nof: best[k].filter(i => !P[i].has).length }); }); });
  }
  const T95 = { 15: 2.131, 14: 2.145, 16: 2.12, 13: 2.16, 12: 2.179 }, est = k => { const wk = [...new Set(R.map(r => r.w))].map(w => avg(R.filter(r => r.w === w).map(k))), m = avg(wk), se = wk.length > 1 ? Math.sqrt(avg(wk.map(x => (x - m) ** 2)) * wk.length / (wk.length - 1) / wk.length) : 0, t = T95[wk.length - 1] || 2.2; return { m, lo: m - t * se, hi: m + t * se, wk }; };
  const r3 = x => +x.toFixed(3), sea = e => [e.m * GAMES, e.lo * GAMES, e.hi * GAMES].map(r3), A = est(r => r.a - r.z), B = est(r => r.b - r.z), PA = est(r => r.pa), PB = est(r => r.pb);
  return { n: R.length, weeks: A.wk.length, wins: sea(A), avg: sea(B), pts: [PA.m, PA.lo, PA.hi].map(r3), ptsAvg: [PB.m, PB.lo, PB.hi].map(r3), claim: r3(avg(R.map(r => r.c)) * GAMES), tried: X.leagues.reduce((n, L) => n + L.reduce((k, T) => k + T.filter(t => t.m != null).length, 0), 0), swaps: r3(avg(R.map(r => r.n))), same: r3(avg(R.map(r => r.n ? 0 : 1))), byWeek: A.wk.map(x => r3(x * GAMES)), base: r3(avg(R.map(r => r.z))), short: r3(avg(R.map(r => r.short))), nof: r3(avg(R.map(r => r.nof))), miss: miss.map(m => r3(avg(m))), players: miss[0].length };
}
if (require.main === module) {
  const half = { key: 'pts_half_ppr', ix: 1, step: 0 }, ppr = { key: 'pts_ppr', ix: 2, step: 1 }, t = Date.now(), main = replay(SL, half); console.log('headline', JSON.stringify(main), Date.now() - t, 'ms');
  for (const [n, s, f, d] of [['14 deep', SL, half, 14], ['full PPR', SL, ppr], ['superflex', [...SL, 'SUPER_FLEX'], half], ['one flex', SL.slice(0, 7), half]]) console.log(n, JSON.stringify(replay(s, f, d)));
  if (OUT) fs.writeFileSync(OUT, JSON.stringify({ season: X.season, first: Math.min(...X.weeks), last: Math.max(...X.weeks), leagues: X.leagues.length, games: GAMES, slots: SL, ...main }));
}
module.exports = { replay, players };
