/* What following the app is worth in wins, against the lineups managers really started. Reads what crawl.py collected and writes totals only. The same test as the app runs on the selected league
   (rivals in app.js): same roster, the league's own scoring and spots, against what the opponent really scored. The app only knows what was known at each kickoff, so it can hold a spot for
   someone who is scratched too late to replace, as managers do. Some managers also left in someone they could have replaced, or an empty spot. The app can't do that, so the published test counts only the weeks when every spot was filled by someone who played. A looser version also counts
   the weeks when a starter was scratched with nobody left to replace him (forgot); it is printed for comparison, and not published because it favors the app. Kickers and defenses are forecast under each league's own rules (kdst.js).
   Playoff games count when they are for the title. Consolation games don't: many of those teams have stopped setting lineups, and in some leagues the loser is the one who moves on.
   node pipeline/lineups.js crawl.jsonl.gz [site/data/lineups.json] */
const fs = require('fs'), path = require('path'), zlib = require('zlib'), E = require('../site/engine.js'), [, , IN, OUT] = process.argv, SITE = path.join(__dirname, '../site/');
const read = f => JSON.parse(fs.readFileSync(SITE + 'data/' + f)), WEEKS = read('weeks.json'), C = read('model.json').cross, NAMES = read('names.json'), avg = a => a.reduce((x, y) => x + y, 0) / (a.length || 1);
/* The app's own scoring rules, taken from its source so the two can't drift apart */
const src = fs.readFileSync(SITE + 'app.js', 'utf8'), cut = src.slice(src.indexOf('const REC = {'), src.indexOf('function shift(')), { rules, mix, delta } = new Function(cut.replace(/^(let RS = |const cur = ).*$/gm, '') + '\nreturn { rules, mix, delta };')();
const OLD = !!process.env.HINDSIGHT; // also run it the old way, to compare
const ours = y => y === WEEKS.season ? WEEKS : { wk: {} };
/* Kicker and defense forecasts are stored with the others; they need the library of games they are made from */
const KDS = {}, load = lib => { const f = require.resolve('../site/kdst.js'); delete require.cache[f]; const K = require(f); K.use(lib); return K; };
function kick(y) { const o = KDS[y] ||= { K: load(read('kd.json')), th: null, n: 0 }; if (++o.n % 200 === 0) o.K.use(read('kd.json')); return o; } // starting afresh now and then keeps the memory down
const FI = { QB: ['p4', 'p6'], K: ['all'], DST: ['all'] }, SKILL = ['std', 'half', 'ppr'];
function players(HX, w, s, sc) { // as past() in app.js
  const KO = HX.ko[w], V = Object.entries(HX.vw?.[w] || {}).map(([t, x]) => [Date.parse(t), x]).sort((a, b) => a[0] - b[0]), P = {}, W = [], kd = kick(HX.season); [...new Set(Object.values(KO).map(Date.parse))].sort((a, b) => a - b).forEach(k => { if (!W.length || k - W[W.length - 1] > 36e5) W.push(k); });
  const S0 = HX.sc?.[w] || {}; for (const i in HX.pl) { const pos = HX.pl[i][1] === 'DEF' ? 'DST' : HX.pl[i][1], un = !HX.wk[w][i] && !!S0[i], h = HX.wk[w][i] || S0[i], o = P[i] = { id: i, pos, mean: 0, sd: 0, pts: 0, has: !!h && !un, un, played: !!(h && h[3]), ko: null, vw: [] }; if (!h) continue; Object.assign(o, { team: h[0], opp: h[1], slot: h[2], ko: Date.parse(KO[h[0]]) || null });
    const F = FI[pos] || SKILL, of = L => mix(Object.fromEntries(F.map((k, j) => [k, L[j]])), pos, s) ?? 0, ms = Object.fromEntries(F.map((k, j) => [k, h[4][j]])), y = h[8], skill = pos !== 'K' && pos !== 'DST'; let d = skill ? delta({ pos, m: ms, stats: { ints: h[6] ?? undefined, fum: h[7] ?? undefined, ...(y ? { pass_yds: y[0], rush_yds: y[1], rec_yds: y[2], tds: y[3] } : {}) } }, s) : 0; const step = pos === 'QB' ? (s.pt - 4) / 2 : skill ? 2 * s.by[pos] - 1 : 0, th = skill ? null : kd.th ? kd.th[pos]?.[w]?.[h[0]] : h[9], c = th ? kd.K.curve(pos, th, sc) : null, sd = c ? c.sd : of(h[5]); if (c) d = c.m - of(h[4]); if (h[3]) { o.mean = of(h[4]) + d; o.sd = sd; }
    if (un) { const a = h[4], sk = pos === 'QB' ? [a[0], a[1] - a[0]] : [a[1], (a[2] - a[0]) / 2], known = o.ko - (h[10] ? 40 : 3) * 36e5; o.vw = V.filter(([t]) => o.ko - t >= 3 * 36e5).map(([t]) => t >= known ? [t, 0, 0] : [t, sk[0] + sk[1] * step + d, sd]); continue; }
    o.vw = V.filter(([, x]) => x[i]).map(([t, x]) => [t, x[i][0] + x[i][1] * step + d, x[i][2] * (sd / (h[5][FI[pos] ? 0 : 1] || 1))]); }
  return { P, W };
}
/* The app's own win chance for a lineup, from each player's forecast at his kickoff */
function chance(a, b, P) { const L = [...a.map(i => [P[i], 1]), ...b.map(i => [P[i], -1])]; let m = 0, v = 0; L.forEach(([p, s], i) => { m += s * p.mean; v += p.sd * p.sd; for (let j = 0; j < i; j++) { const [q, u] = L[j]; if (p.team && p.sd && q.sd && (q.team === p.team || q.team === p.opp)) v += 2 * s * u * p.sd * q.sd * E.rho(p, q, C); } }); return v > 0 ? E.cdf(m / Math.sqrt(v)) : .5; }
/* What makes a league season unusual, as a list of reasons. An ordinary one has standard, half or full PPR, 4- or 6-point passing TDs, and the usual points for yards, touchdowns and two-point tries. Interceptions and fumbles
   can be worth anything, and so can everything kickers and team defenses do, because the forecasts are made for each league's own rules. */
const USUAL = { rec: [0, .5, 1], pass_td: [4, 6], pass_yd: [.04], rush_yd: [.1], rec_yd: [.1], rush_td: [6], rec_td: [6], pass_2pt: [0, 2], rush_2pt: [0, 2], rec_2pt: [0, 2] }, FREE = /^(pass_int|pass_int_td)$/, SPOTS = ['QB', 'RB', 'WR', 'TE', 'K', 'DEF', 'FLEX', 'SUPER_FLEX', 'REC_FLEX', 'WRRB_FLEX', 'BN', 'IR', 'TAXI'];
function odd(Y) {
  const sc = Y.scoring, o = new Set(), near = (v, L) => L.some(x => Math.abs(x - v) < 1e-6); if (!near(sc.rec || 0, USUAL.rec)) o.add('points per catch'); if (!near(sc.pass_td || 0, USUAL.pass_td)) o.add('passing TDs');
  for (const k of ['pass_yd', 'rush_yd', 'rec_yd']) if (!near(sc[k] || 0, USUAL[k])) o.add('points per yard'); for (const k of ['rush_td', 'rec_td']) if (!near(sc[k] || 0, USUAL[k])) o.add('other TDs'); for (const k of ['pass_2pt', 'rush_2pt', 'rec_2pt']) if (!near(sc[k] || 0, USUAL[k])) o.add('two-point tries');
  for (const k in sc) if (sc[k] && !USUAL[k] && !FREE.test(k)) { if (k === 'bonus_rec_te') o.add('tight end premium'); else if (/^bonus_rec_(rb|wr)$/.test(k)) o.add('other catch premium'); else if (/^bonus_fd_|^(pass|rush|rec)_fd$/.test(k)) o.add('first downs'); else if (/^bonus_(pass|rush|rec)_yd_\d+$/.test(k)) o.add('yardage bonuses'); else if (/^(rush_att|pass_att|pass_cmp|pass_inc|rec_tgt|pass_sack|pass_sack_yds)$/.test(k)) o.add('attempts, targets or sacks'); else if (/^(kr|pr|st_kr|st_pr)_yd$/.test(k)) o.add('return yards'); else if (/^(bonus_|pass_|rush_|rec_)/.test(k)) o.add('long-play or volume bonuses'); }
  if (Y.slots.some(x => !SPOTS.includes(x))) o.add('individual defenders'); if (Y.n < 8 || Y.n > 14) o.add('under 8 or over 14 teams'); return [...o];
}
const memo = new Map(), board = (y, w, s, key) => { const k = y + ':' + w + ':' + key; if (!memo.has(k)) { if (memo.size > 40) memo.clear(); memo.set(k, players(ours(y), w, s, JSON.parse(key))); } return memo.get(k); };
/* Spots a manager could have filled and didn't: empty, or held by someone who sat out, while a teammate who did play, hadn't kicked off yet and had a forecast was on the bench. He may have needed to move one other starter to make room.
   Someone scratched when nobody was left to take his place isn't forgetting: that can happen to the app too. Nor can a spot be judged when it's unknown whether its player was active (no forecast, no points). */
function forgot(x, keep, slots, P, W) {
  const st = keep.map(k => { const i = x.s[k]; return i && i !== '0' ? i : null; }), fits = (i, k) => (E.FLEX[slots[k]] || []).includes(P[i].pos), open = (i, t) => P[i].ko != null && E.opens(P[i], W) >= t, bench = x.p.filter(i => P[i] && P[i].has && P[i].played && P[i].mean > 0 && !st.includes(i));
  return st.some((i, k) => { if (i && (P[i].has ? P[i].played : P[i].pts)) return false; if (i && !P[i].pos) return false; if (!i || P[i].ko == null) return true; const t = E.opens(P[i], W); // on a bye, or nobody knows
    return bench.some(b => open(b, t) && (fits(b, k) || st.some((j, m) => m !== k && j && P[j].pos && open(j, t) && fits(j, k) && fits(b, m)))); });
}
/* One league season, {season, slots, scoring, weeks: {week: teams}}. Adds a row per team and week to R: a and c are wins for the app's lineup and the one he started, pa the app's extra points */
function run(Y, l, R) {
  const s = rules(Y.scoring), key = JSON.stringify(Y.scoring), all = Y.slots.filter(k => !['BN', 'IR', 'TAXI'].includes(k)), keep = all.map((k, i) => i).filter(i => E.FLEX[all[i]]), slots = keep.map(i => all[i]), win = (a, b) => a > b ? 1 : a === b ? .5 : 0;
  for (const w in Y.weeks) { if (!ours(Y.season).wk[w]) continue; const { P, W } = board(Y.season, w, s, key), T = Y.weeks[w];
    const who = i => P[i] ||= { id: i, pos: (p => p === 'DEF' ? 'DST' : p || null)(NAMES[i]?.[1]), mean: 0, sd: 0, pts: 0, has: false, played: false, ko: null, vw: [] }, st = x => keep.map(k => x.s[k]).filter(i => i && i !== '0'), on = x => st(x).filter(i => who(i).pos);
    T.forEach(t => { for (const i in t.pp) who(i).pts = t.pp[i]; });
    for (const t of T) { const o = t.m != null && T.find(u => u !== t && u.m === t.m); if (!o || !(o.pts > 0) || t.cup === 0) continue; const sum = ids => ids.reduce((a, i) => a + P[i].pts, 0), S = st(t), mine = t.pts, them = o.pts, rest = mine - S.reduce((a, i) => a + who(i).pts, 0); // what individual defenders and corrections added
      const bare = new Set(S.filter(i => !who(i).has && !P[i].un && P[i].pos)), ids = t.p.filter(i => P[i] && (P[i].has || P[i].un || bare.has(i))), was = t.p.filter(i => P[i] && (P[i].has ? P[i].played : S.includes(i) && P[i].pos)), gl = E.follow({ slots, ids, opp: on(o), val: Object.fromEntries([...bare].map(i => [i, 1])) }, W, P, C), a = sum(gl) + rest; // someone we never forecast stays in when nobody else fits
      const gh = OLD ? E.follow({ slots, ids: was, opp: on(o), val: Object.fromEntries(S.filter(i => !P[i].has && P[i].pos).map(i => [i, 1])) }, W, P, C) : gl, ah = sum(gh) + rest;      // the test before January 1, 2027, which never considered anyone who ended up inactive
      R.push({ w: Y.season * 100 + +w, l, a: win(a, them), c: win(mine, them), pa: a - mine, ah: win(ah, them), pah: ah - mine, fg: forgot(t, keep, slots, P, W), n: gl.filter(i => !S.includes(i)).length, short: slots.length - gl.length, full: S.length === slots.length && S.every(i => P[i].has ? P[i].played : P[i].pts), g: Y.tags, ok: Y.ok, cup: !!t.cup }); } }
}
function sums(R) {
  const G = 17, r3 = x => x == null ? null : +x.toFixed(3), est = (f, k = 1) => { const e = E.weekly(R.map(r => [r.w, f(r)])); return [[e.m, e.lo, e.hi].map(x => x == null ? null : r3(x * k)), e.p == null ? null : +e.p.toFixed(4)]; }, [wins, p] = est(r => r.a - r.c, G), [pts, pPts] = est(r => r.pa);
  return { games: G, n: R.length, weeks: new Set(R.map(r => r.w)).size, leagues: new Set(R.map(r => r.l)).size, wins, p, pts, pPts, same: r3(avg(R.map(r => r.n ? 0 : 1))), swaps: r3(avg(R.map(r => r.n))), short: r3(avg(R.map(r => r.short))), cup: R.filter(r => r.cup).length };
}
async function main() {
  const R = []; let l = 0; const hind = L => L.map(r => ({ ...r, a: r.ah, pa: r.pah })); for await (const line of require('readline').createInterface({ input: fs.createReadStream(IN).pipe(zlib.createGunzip()), crlfDelay: Infinity })) { if (!line) continue; // a league with its earlier seasons on each line; only this season has forecasts
    JSON.parse(line).filter(Y => Y.season === WEEKS.season).forEach(Y => { const o = odd(Y); Y.ok = !o.length; Y.tags = ['every league', o.length ? 'unusual' : 'ordinary', ...o, ...(o.length ? [] : ['ordinary, ' + (Y.slots.includes('SUPER_FLEX') || Y.slots.filter(x => x === 'QB').length > 1 ? 'superflex' : 'one quarterback'), 'ordinary, ' + { 0: 'standard', .5: 'half PPR', 1: 'full PPR' }[Y.scoring.rec || 0], 'ordinary, ' + Y.kind])]; run(Y, l, R); }); l++; }
  const show = (g, L) => { const z = sums(L), f = sums(L.filter(r => r.full)); console.log([g, z.leagues, z.n, JSON.stringify(z.wins), z.p, JSON.stringify(z.pts), 'everyone played:', f.n, JSON.stringify(f.wins), f.p, JSON.stringify(f.pts)].join(' | ')); };
  console.log('leagues, team weeks, wins [range], p, points a week [range]'); for (const g of new Set(R.flatMap(r => r.g))) show(g, R.filter(r => r.g.includes(g)));
  const now = R.filter(r => r.ok); if (OLD) for (const [t, k] of [['every week', () => 1], ['everyone played', r => r.full], ['nobody forgotten', r => !r.fg]]) { const L = now.filter(k); show('ordinary, ' + t + ', known at the time', L); show('ordinary, ' + t + ', hindsight', hind(L)); }
  show('ordinary, nobody forgotten', now.filter(r => !r.fg)); const slim = L => Object.fromEntries(Object.entries(sums(L)).filter(([k]) => k !== 'short')); show('ordinary, regular season', now.filter(r => !r.cup)); show('ordinary, title games', now.filter(r => r.cup)); console.log('spots left empty per lineup', sums(now).short);
  const out = { crawl: { now: { ...slim(now), full: slim(now.filter(r => r.full)) } } }; console.log(JSON.stringify(out)); if (OUT) fs.writeFileSync(OUT, JSON.stringify(out));
}
if (require.main === module) main();
module.exports = { odd, run, forgot, sums, players, rules };
