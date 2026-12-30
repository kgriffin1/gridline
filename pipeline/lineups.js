/* What following the app is worth in wins, against starting whoever Sleeper projects highest. Reads what lineups.py collected and writes totals only. The same test as the app runs on the selected
   league (rivals in app.js): same roster, the league's own scoring and spots, against what the opponent really started. Both sides know who ends up inactive, so neither gains from late scratches.
   node pipeline/lineups.js in.json.gz [site/data/lineups.json] */
const fs = require('fs'), path = require('path'), zlib = require('zlib'), E = require('../site/engine.js'), [, , IN, OUT] = process.argv, SITE = path.join(__dirname, '../site/');
const read = f => JSON.parse(fs.readFileSync(SITE + 'data/' + f)), WEEKS = read('weeks.json'), PAST = {}, C = read('model.json').cross, avg = a => a.reduce((x, y) => x + y, 0) / (a.length || 1);
/* The app's own scoring rules, taken from its source so the two can't drift apart */
const src = fs.readFileSync(SITE + 'app.js', 'utf8'), cut = src.slice(src.indexOf('const REC = {'), src.indexOf('function shift(')), { rules, mix, delta } = new Function(cut.replace(/^(let RS = |const cur = ).*$/gm, '') + '\nreturn { rules, mix, delta };')();
/* Our forecasts for a season: this one's, or an earlier one rebuilt from rankings by past.py */
const ours = y => y === WEEKS.season ? WEEKS : PAST[y] ||= JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, `../data/past/${y}.json.gz`))));
const FI = { QB: ['p4', 'p6'], K: ['all'], DST: ['all'] }, SKILL = ['std', 'half', 'ppr'];
function players(HX, w, s) { // as past() in app.js
  const KO = HX.ko[w], V = Object.entries(HX.vw?.[w] || {}).map(([t, x]) => [Date.parse(t), x]).sort((a, b) => a[0] - b[0]), P = {}, W = []; [...new Set(Object.values(KO).map(Date.parse))].sort((a, b) => a - b).forEach(k => { if (!W.length || k - W[W.length - 1] > 36e5) W.push(k); });
  for (const i in HX.pl) { const pos = HX.pl[i][1] === 'DEF' ? 'DST' : HX.pl[i][1], h = HX.wk[w][i], o = P[i] = { id: i, pos, mean: 0, sd: 0, pts: 0, has: !!h, played: !!(h && h[3]), ko: null, vw: [] }; if (!h) continue; Object.assign(o, { team: h[0], opp: h[1], slot: h[2], ko: Date.parse(KO[h[0]]) || null });
    const F = FI[pos] || SKILL, of = L => mix(Object.fromEntries(F.map((k, j) => [k, L[j]])), pos, s) ?? 0, ms = Object.fromEntries(F.map((k, j) => [k, h[4][j]])), y = h[8], skill = pos !== 'K' && pos !== 'DST', d = skill ? delta({ pos, m: ms, stats: { ints: h[6] ?? undefined, fum: h[7] ?? undefined, ...(y ? { pass_yds: y[0], rush_yds: y[1], rec_yds: y[2], tds: y[3] } : {}) } }, s) : 0, step = pos === 'QB' ? (s.pt - 4) / 2 : skill ? 2 * s.by[pos] - 1 : 0, sd = of(h[5]); if (h[3]) { o.mean = of(h[4]) + d; o.sd = sd; }
    o.vw = V.filter(([, x]) => x[i]).map(([t, x]) => [t, x[i][0] + x[i][1] * step + d, x[i][2] * (sd / (h[5][FI[pos] ? 0 : 1] || 1))]); }
  return { P, W };
}
const points = (t, sc, pos) => { let v = 0; for (const n in t) if (sc[n]) v += t[n] * sc[n]; if (!v && (pos === 'K' || pos === 'DST')) v = t.pts_half_ppr || t.pts_std || 0; return Math.max(0, v); };
/* The app's own win chance for a lineup, from each player's forecast at his kickoff */
function chance(a, b, P) { const L = [...a.map(i => [P[i], 1]), ...b.map(i => [P[i], -1])]; let m = 0, v = 0; L.forEach(([p, s], i) => { m += s * p.mean; v += p.sd * p.sd; for (let j = 0; j < i; j++) { const [q, u] = L[j]; if (p.team && p.sd && q.sd && (q.team === p.team || q.team === p.opp)) v += 2 * s * u * p.sd * q.sd * E.rho(p, q, C); } }); return v > 0 ? E.cdf(m / Math.sqrt(v)) : .5; }
const memo = new Map(), board = (y, w, s, key) => { const k = y + ':' + w + ':' + key; if (!memo.has(k)) { if (memo.size > 40) memo.clear(); memo.set(k, players(ours(y), w, s)); } return memo.get(k); };
/* One league season, {season, slots, scoring, weeks: {week: teams}}, against proj: {week: {player: projected stats}}. Adds a row per team and week to R */
function run(Y, proj, l, R, miss) {
  const s = rules(Y.scoring), key = JSON.stringify(Y.scoring), slots = Y.slots.filter(k => E.FLEX[k]), win = (a, b) => a > b ? 1 : a === b ? .5 : 0;
  for (const w in Y.weeks) { if (!ours(Y.season).wk[w] || !proj[w]) continue; const { P, W } = board(Y.season, w, s, key), T = Y.weeks[w], val = {}; for (const i in proj[w]) if (P[i]) val[i] = points(proj[w][i], Y.scoring, P[i].pos);
    T.forEach(t => { for (const i in t.pp) if (P[i]) P[i].pts = t.pp[i]; }); if (miss) T.forEach(t => t.p.forEach(i => { const p = P[i]; if (p && p.played && p.mean >= 6 && val[i] >= 6) { miss[0] += Math.abs(p.pts - p.mean); miss[1] += Math.abs(p.pts - val[i]); miss[2]++; } }));
    for (const t of T) { const o = t.m != null && T.find(u => u !== t && u.m === t.m); if (!o || !(o.pts > 0)) continue; const sum = ids => ids.reduce((a, i) => a + P[i].pts, 0), on = x => x.s.filter(i => P[i]), rest = t.pts - sum(on(t)), ids = t.p.filter(i => P[i] && (P[i].has ? P[i].played : val[i] > 0)), pl = E.top(ids.filter(i => val[i] > 0), slots, i => P[i].pos, i => val[i]);
      const gl = E.follow({ slots, ids, opp: on(o), val }, W, P, C), av = E.follow({ slots, ids, opp: on(o), val }, W, P, C, 'av'), a = sum(gl) + rest, b = sum(pl) + rest;
      R.push({ w: Y.season * 100 + +w, l, a: win(a, o.pts), b: win(b, o.pts), c: win(t.pts, o.pts), v: win(sum(av) + rest, o.pts), pa: a - b, pv: sum(av) + rest - b, pc: a - t.pts, claim: chance(gl, on(o), P) - chance(pl, on(o), P), n: gl.filter(i => !pl.includes(i)).length, short: slots.length - gl.length, shp: slots.length - pl.length, idp: Y.slots.length }); } }
}
function sums(R) {
  const G = 14, r3 = x => x == null ? null : +x.toFixed(3), wk = f => E.weekly(R.map(r => [r.w, f(r)])), est = (f, k = 1) => { const e = wk(f); return [e.m, e.lo, e.hi].map(x => x == null ? null : r3(x * k)); }, pv = f => { const p = wk(f).p; return p == null ? null : +p.toFixed(4); };
  return { games: G, n: R.length, weeks: new Set(R.map(r => r.w)).size, leagues: new Set(R.map(r => r.l)).size, wins: est(r => r.a - r.b, G), p: pv(r => r.a - r.b), pts: est(r => r.pa), pPts: pv(r => r.pa), avgWins: est(r => r.v - r.b, G), pAvg: pv(r => r.v - r.b), avgPts: est(r => r.pv), overStarted: est(r => r.a - r.c, G), sleeperOverStarted: est(r => r.b - r.c, G), ptsOverStarted: est(r => r.pc), claim: r3(avg(R.map(r => r.claim)) * G), same: r3(avg(R.map(r => r.n ? 0 : 1))), swaps: r3(avg(R.map(r => r.n))), short: r3(avg(R.map(r => r.short))), shortSleeper: r3(avg(R.map(r => r.shp))) };
}
/* lineups.py's file: one contest, every league with the same rules */
const contest = X => { const R = []; X.leagues.forEach((L, l) => run({ season: X.season, slots: X.slots, scoring: X.scoring, weeks: Object.fromEntries(X.weeks.map((w, n) => [w, L[n] || []])) }, X.proj, l, R)); return R; };
async function main() {
  const old = fs.existsSync(SITE + 'data/lineups.json') ? (o => o.wins ? { contest: o } : o)(read('lineups.json')) : {}, slim = r => Object.fromEntries(['games', 'n', 'weeks', 'leagues', 'wins', 'p', 'pts', 'pPts', 'overStarted', 'sleeperOverStarted', 'claim', 'same', 'swaps'].map(k => [k, r[k]])); let out;
  if (/jsonl/.test(IN)) { // crawl.py's file: a league with its earlier seasons on each line, and Sleeper's projections beside it
    const R = [], M = {}; const proj = JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(path.dirname(IN), 'projections.json.gz')))); let l = 0; for await (const line of require('readline').createInterface({ input: fs.createReadStream(IN).pipe(zlib.createGunzip()), crlfDelay: Infinity })) { if (!line) continue; JSON.parse(line).forEach(Y => run(Y, proj[Y.season], l, R, M[Y.season] ||= [0, 0, 0])); l++; }
    const is = y => R.filter(r => Math.floor(r.w / 100) === y), now = sums(is(WEEKS.season)), past = sums(R.filter(r => r.w < WEEKS.season * 100)), all = sums(R);
    console.log('this season', JSON.stringify(now)); console.log('earlier', JSON.stringify(past)); console.log('all', JSON.stringify(all)); for (const y of Object.keys(M).sort()) { const z = sums(is(+y)), m = M[y]; console.log(y, 'average miss: ours', (m[0] / m[2]).toFixed(3), 'Sleeper', (m[1] / m[2]).toFixed(3), JSON.stringify([z.n, z.leagues, z.weeks, z.wins, z.p, z.pts])); }
    const ys = Object.keys(M).map(Number).filter(y => y < WEEKS.season); out = { ...old, crawl: { now: slim(now), past: { ...slim(past), first: Math.min(...ys), last: Math.max(...ys) }, all: slim(all) } };
  } else { const X = JSON.parse(zlib.gunzipSync(fs.readFileSync(IN))), r = sums(contest(X)); console.log('result', JSON.stringify(r)); out = { ...old, contest: { first: Math.min(...X.weeks), last: Math.max(...X.weeks), ...slim(r) } }; }
  if (OUT) fs.writeFileSync(OUT, JSON.stringify(out));
}
if (require.main === module) main();
module.exports = { run, sums, contest, players, rules, points };
