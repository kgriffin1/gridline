const fs = require('fs'), E = require('../site/engine.js'), assert = require('assert'); const P = __dirname + '/../';
// a finished week, so these checks don't change when the app moves to the next one
const cur = JSON.parse(fs.readFileSync(P + 'data/projections/2026-16.json')), M = JSON.parse(fs.readFileSync(P + 'site/data/model.json')), C = M.cross;
const pick = (d) => d.players.map(p => ({ ...p, q: p.q.half || p.q.p4 || p.q.all, mean: p.m.half ?? p.m.p4 ?? p.m.all }));
const pl = pick(cur), N = 40000, g = (t, pos, sl) => pl.find(p => p.team === t && p.pos === pos && p.slot === sl);
const corr = (a, b) => { const r = x => { const o = [...x.keys()].sort((i, j) => x[i] - x[j]), k = new Float64Array(x.length); o.forEach((i, j) => k[i] = j); return k; }; a = r(a); b = r(b); const m = (a.length - 1) / 2; let s = 0, v = 0; for (let i = 0; i < a.length; i++) { s += (a[i] - m) * (b[i] - m); v += (a[i] - m) ** 2; } return s / v; };
// 1. margins untouched, target correlations hit for every pair regardless of order
{ const s = [g('CIN', 'QB', 1), g('CIN', 'WR', 1), g('CIN', 'WR', 2), g('IND', 'QB', 1), g('IND', 'DST', 1)], D = E.simulate(s, C, N, 3);
  s.forEach((p, i) => { const x = [...D[i]].sort((a, b) => a - b); [10, 50, 90].forEach(k => assert(Math.abs(x[N * k / 100] - p.q[k] / 10) < .45, p.name + k + ' ' + x[N * k / 100] + ' ' + p.q[k] / 10)); });
  const want = [[0, 1, C[0][3]], [0, 2, C[0][4]], [1, 2, C[3][4]], [0, 3, C[0][9]], [0, 4, C[0][17]], [1, 4, C[3][17]]];
  want.forEach(([i, j, r]) => { const h = corr(D[i], D[j]), t = 6 / Math.PI * Math.asin(r / 2); console.log(s[i].name, '/', s[j].name, 'rank corr', h.toFixed(3), 'target', t.toFixed(3)); assert(Math.abs(h - t) < .02); }); }
// 2. search equals brute force
{ const sk = pl.filter(p => p.ko > '2026-12-26T21:00Z'), my = [...sk.filter(p => p.pos === 'QB').slice(3, 5), ...sk.filter(p => p.pos === 'RB').slice(8, 12), ...sk.filter(p => p.pos === 'WR').slice(9, 14), ...sk.filter(p => p.pos === 'TE').slice(4, 6)], op = [...sk.filter(p => p.pos === 'QB').slice(0, 1), ...sk.filter(p => p.pos === 'RB').slice(0, 3), ...sk.filter(p => p.pos === 'WR').slice(0, 3), ...sk.filter(p => p.pos === 'TE').slice(0, 1)];
  const all = [...my, ...op], n = 3000, D = E.simulate(all, C, n, 5), T = E.sum(D, op.map((_, i) => my.length + i), n), slots = ['QB', 'RB', 'RB', 'WR', 'WR', 'TE', 'FLEX', 'SUPER_FLEX'], c = my.map((_, i) => i);
  let b = -1, cnt = 0; for (let m = 0; m < 1 << c.length; m++) { const ids = c.filter(i => m >> i & 1); if (ids.length !== 8) continue; const k = p => ids.filter(i => all[i].pos === p).length, q = k('QB'), r = k('RB'), w = k('WR'), t = k('TE'); if (!(q >= 1 && q <= 2 && r >= 2 && w >= 2 && t >= 1)) continue; cnt++; b = Math.max(b, E.winp(E.sum(D, ids, n), T)); }
  const s = E.search(D, n, all, c, slots, new Float32Array(n), T); console.log('search', s.p.toFixed(4), 'brute force', b.toFixed(4), 'lineups', s.tried, cnt); assert(Math.abs(s.p - b) < 1e-3 && s.tried === cnt);
  const seat = E.seat(s.ids, slots, all); assert(!seat.includes(-1)); }
// 3. full job timing with a big pool
{ const r = pl.filter(p => p.ko > '2026-12-26T21:00Z'), t = Date.now(), mine = r.filter((_, i) => i % 13 === 5).slice(0, 16), opp = r.filter((_, i) => i % 13 === 7).slice(0, 9), fa = r.slice(150, 180), all = [...mine, ...opp, ...fa], id = (a, o) => a.map((_, i) => i + o);
  const s = E.solve({ players: all, C, slots: ['QB', 'RB', 'RB', 'WR', 'WR', 'TE', 'FLEX', 'FLEX', 'SUPER_FLEX'], locked: [], cand: id(mine, 0), current: id(mine, 0).slice(0, 9), opponents: [id(opp, 16)], fa: id(fa, 25) });
  console.log('solve', Date.now() - t, 'ms', 'lineups', s.tried, 'best', s.best.p.toFixed(3), 'top add', s.waivers[0] && all[s.waivers[0].id].name, s.waivers[0]?.gain.toFixed(3)); }
console.log('ok');
// 4. the "why" breakdown names the right driver
{ const Q = (m, s) => Array.from({ length: 101 }, (_, i) => Math.max(0, 10 * (m + s * (i - 50) / 25))), mk = (name, pos, team, opp, slot, m, s) => { const q = Q(m, s); return { name, pos, team, opp, slot, q, mean: m, med: q[50] / 10 }; };
  const base = [mk('QB', 'QB', 'AAA', 'BBB', 1, 20, 8), mk('Mate', 'WR', 'AAA', 'BBB', 1, 12, 7), mk('Other', 'WR', 'CCC', 'DDD', 1, 12.1, 7)];
  const run = (oppPts, extra = []) => { const o = [mk('Opp', 'RB', 'EEE', 'FFF', 1, oppPts, 14), ...extra], pl = [...base, ...o]; return E.solve({ players: pl, C, slots: ['QB', 'WR'], locked: [], cand: [0, 1, 2], current: [0, 2], opponents: [o.map((_, i) => 3 + i)], fa: [], N: 40000 }); };
  const dog = run(50); assert(dog.best.ids.includes(1) && dog.why.length === 1 && dog.why[0].dog && dog.why[0].mine > .003 && dog.why[0].mine > Math.abs(dog.why[0].opp) && dog.why[0].withMine.id === 0, JSON.stringify(dog.why));
  const fav = run(18); assert(fav.best.ids.includes(2) && !fav.why.length, 'favorite avoids the stack'); console.log('why ok, stack worth', (100 * dog.why[0].gain).toFixed(1)); }

// 5. best projected lineup (League tab) equals brute force, and the starter keeps his spot in a tie
{ const r = (() => { let a = 9; return () => (a = a * 16807 % 2147483647) / 2147483647; })(), slots = ['QB', 'RB', 'RB', 'WR', 'WR', 'TE', 'FLEX', 'SUPER_FLEX'];
  for (let k = 0; k < 25; k++) { const L = ['QB', 'QB', 'QB', 'RB', 'RB', 'RB', 'RB', 'WR', 'WR', 'WR', 'WR', 'TE', 'TE'].map(pos => ({ pos, v: r() * 20 })), ids = L.map((_, i) => i); let b = -1;
    for (let m = 0; m < 1 << 13; m++) { const S = ids.filter(i => m >> i & 1); if (S.length !== 8) continue; const c = p => S.filter(i => L[i].pos === p).length; if (c('QB') >= 1 && c('QB') <= 2 && c('RB') >= 2 && c('WR') >= 2 && c('TE') >= 1) b = Math.max(b, S.reduce((a, i) => a + L[i].v, 0)); }
    const t = E.top(ids, slots, i => L[i].pos, i => L[i].v); assert(t.length === 8 && Math.abs(t.reduce((a, i) => a + L[i].v, 0) - b) < 1e-9); }
  assert.deepStrictEqual(E.top([0, 1], ['QB'], () => 'QB', i => i === 1 ? 5 + 1e-6 : 5), [1]); assert.deepStrictEqual(E.top([0], ['QB', 'TE'], () => 'QB', () => 5), [0]); console.log('best projected lineup ok'); }

// 6. decisions are judged at each kickoff with what was known then
{ const H = 36e5, THU = 1e6 * H, SUN = THU + 65 * H, SNF = SUN + 7 * H, W = [THU, SUN, SNF], mk = (id, ko, mean, o = {}) => ({ id, pos: 'WR', team: id, opp: 'x' + id, slot: 1, ko, mean, sd: 6, played: true, pts: 0, vw: [], ...o });
  const run = (L, starters, o = {}) => { const P = Object.fromEntries(L.map(p => [p.id, p])), all = L.filter(p => p.id !== 'OP').map(p => p.id); return E.decisions({ slots: starters.map(() => 'FLEX'), starters, opp: ['OP'], avail: Object.fromEntries(W.map(t => [t, all])), ...o }, W, P, C); }, op = m => mk('OP', SUN, m, { sd: 8 }), at = (m, s = 6) => ({ vw: [[THU, m, s]] });
  // Thursday starter was right on Thursday; the Sunday player only became better later
  assert.strictEqual(run([mk('A', THU, 10), mk('B', SUN, 15, at(8)), op(11)], ['A']).length, 0);
  // and the reverse: wrong on Thursday even though the Sunday player faded
  { const r = run([mk('A', THU, 10, { pts: 9 }), mk('B', SUN, 7, { ...at(14), pts: 4 }), op(11)], ['A']); assert(r.length === 1 && r[0].s === 'A' && r[0].o === 'B' && r[0].t === THU && r[0].om === 14 && r[0].loss > .1); }
  // benching the better Thursday player is one mistake, charged to whoever took the spot
  { const r = run([mk('A', THU, 15), mk('B', SUN, 9, at(9)), op(11)], ['B']); assert(r.length === 1 && r[0].s === 'B' && r[0].o === 'A' && r[0].t === THU); }
  // someone added on Saturday can't make Thursday's pick wrong
  assert.strictEqual(run([mk('A', THU, 10), mk('B', SUN, 15, at(15)), op(11)], ['A'], { avail: { [THU]: ['A'], [SUN]: ['A', 'B'], [SNF]: ['B'] } }).length, 0);
  // saved the spot for a player later ruled out: fine on Thursday, wrong on Sunday if he is left in
  { const L = [mk('A', THU, 10), mk('B', SUN, 14, { ...at(14), played: false }), mk('D', SUN, 6, at(6)), op(11)]; assert.strictEqual(run(L, ['D']).length, 0); const r = run(L, ['B']); assert(r.length === 1 && r[0].s === 'B' && r[0].o === 'D' && r[0].t === SUN && r[0].sm === 0); }
  // the opponent matters: a boom-or-bust player is right for an underdog and wrong for a favorite
  { const L = m => [mk('A', SUN, 10, { sd: 3 }), mk('B', SUN, 9.5, { sd: 9 }), op(m)]; assert.strictEqual(run(L(22), ['B']).length, 0); assert.strictEqual(run(L(22), ['A'])[0].o, 'B'); assert.strictEqual(run(L(3), ['A']).length, 0); assert.strictEqual(run(L(3), ['B'])[0].o, 'A'); }
  // known scores change the answer: after a huge Thursday the safe player is right on Sunday
  { const L = p => [mk('T', THU, 10, { pts: p }), mk('A', SUN, 10, { sd: 3 }), mk('B', SUN, 9.5, { sd: 9 }), op(20)]; assert.strictEqual(run(L(30), ['T', 'A']).filter(x => x.t === SUN).length, 0); assert.strictEqual(run(L(0), ['T', 'A']).filter(x => x.t === SUN)[0].o, 'B'); }
  // an empty spot counts once
  { const r = run([mk('A', SUN, 10), mk('B', SNF, 8), op(20)], ['A', null]); assert(r.length === 1 && r[0].s === null && r[0].o === 'B'); }
  // whole lineups against brute force, with same-game links
  let a = 77; const R = () => (a = a * 16807 % 2147483647) / 2147483647, slots = ['QB', 'RB', 'RB', 'WR', 'WR', 'TE', 'FLEX', 'SUPER_FLEX'], TM = ['T1', 'T2', 'T3', 'T4'], OP_ = { T1: 'T2', T2: 'T1', T3: 'T4', T4: 'T3' };
  for (let k = 0; k < 12; k++) { const g = (id, pos) => { const t = TM[Math.floor(R() * 4)], m = 4 + R() * 14; return { id, pos, team: t, opp: OP_[t], slot: 1 + Math.floor(R() * 3), ko: SUN, mean: m, sd: 3 + R() * 6, played: true, pts: 0, vw: [] }; }, my = ['QB', 'QB', 'RB', 'RB', 'RB', 'RB', 'WR', 'WR', 'WR', 'WR', 'TE', 'TE'].map((p, i) => g('m' + i, p)), th = ['QB', 'RB', 'RB', 'WR', 'WR', 'TE', 'WR', 'QB'].map((p, i) => g('o' + i, p)), P = Object.fromEntries([...my, ...th].map(p => [p.id, p]));
    const win = S => { const L = [...S.map(i => [my[i], 1]), ...th.map(p => [p, -1])]; let m = 0, v = 0; L.forEach(([p, s], i) => { m += s * p.mean; L.forEach(([q, u], j) => { v += s * u * p.sd * q.sd * (i === j ? 1 : q.team === p.team || q.team === p.opp ? E.rho(p, q, C) : 0); }); }); return E.cdf(m / Math.sqrt(v)); }, all = [];
    for (let m = 0; m < 1 << 12; m++) { const S = [...Array(12).keys()].filter(i => m >> i & 1); if (S.length !== 8) continue; const c = p => S.filter(i => my[i].pos === p).length; if (c('QB') >= 1 && c('QB') <= 2 && c('RB') >= 2 && c('WR') >= 2 && c('TE') >= 1) all.push([win(S), S]); } all.sort((x, y) => y[0] - x[0]);
    const go = S => E.decisions({ slots, starters: S.map(i => my[i].id), opp: th.map(p => p.id), avail: { [SUN]: my.map(p => p.id) } }, [SUN], P, C), best = all[0][1]; assert.strictEqual(go(best).length, 0);
    for (const [p, S] of all.filter((_, i) => i % 37 === 5)) { const r = go(S), fixed = S.map(i => my[i].id).map(i => (r.find(x => x.s === i) || { o: i }).o), q = win(fixed.map(i => +i.slice(1))); assert(all[0][0] - q <= .002 + 1e-9, 'making the swaps reaches the best lineup'); assert(r.length === 0 ? all[0][0] - p <= .002 + 1e-9 : all[0][0] - p > .002 - 1e-9); } }
  // following the app: takes the better player at each kickoff, keeps whoever has started, drops one ruled out later, and never leaves a fillable spot empty
  { const go = (L, slots, o = {}) => { const P = Object.fromEntries(L.map(p => [p.id, p])); return E.follow({ slots, ids: L.filter(p => p.id !== 'OP').map(p => p.id), opp: ['OP'], ...o }, W, P, C, o.by).sort().join(); }, FX = ['FLEX'];
    assert.strictEqual(go([mk('A', THU, 10), mk('B', SUN, 15, at(8)), op(11)], FX), 'A'); assert.strictEqual(go([mk('A', THU, 10), mk('B', SUN, 7, at(14)), op(11)], FX), 'B');
    assert.strictEqual(go([mk('A', THU, 10), mk('B', SUN, 14, { ...at(14), played: false }), mk('D', SUN, 6, at(6)), op(11)], FX), 'D'); assert.strictEqual(go([mk('A', SUN, 10, { sd: 3 }), mk('B', SUN, 9.5, { sd: 9 }), op(22)], FX), 'B'); assert.strictEqual(go([mk('A', SUN, 10, { sd: 3 }), mk('B', SUN, 9.5, { sd: 9 }), op(22)], FX, { by: 'av' }), 'A');
    const wild = [mk('A', SUN, 12, { sd: 1 }), mk('T', SUN, 1, { pos: 'TE', sd: 9 }), op(2)]; wild[2].sd = 1; assert.strictEqual(go(wild, ['WR', 'FLEX']), 'A,T'); assert.strictEqual(go([mk('A', SUN, 12), mk('Z', SUN, 0, { played: false }), op(9)], ['FLEX', 'FLEX'], { val: { Z: 3 } }), 'A,Z'); }
  const TP = [[0.5, 1, 0.7048327646991335], [12.71, 1, 0.04998513106758885], [1, 2, 0.4226497308103742], [4.303, 2, 0.0499925249852145], [0.7, 3, 0.5343269983047636], [2.2, 4, 0.09265267017963459], [1.1, 13, 0.2912848977240899], [2.16, 13, 0.05003371211213808], [0.4, 14, 0.6951930118617125], [3.3, 15, 0.004858906575528157], [0, 9, 1.0]]; // t, degrees of freedom, p from scipy
  { const r = E.weekly([[1, 1], [1, 3], [2, 4], [2, 4], [3, 6], [3, 6]]); assert(Math.abs(r.m - 4) < 1e-9 && Math.abs(r.hi - 4 - 4.303 * 2 / Math.sqrt(3)) < 1e-9); }        // weeks average 2, 4, 6: spread 2, two degrees of freedom
  for (const [t, d, p] of TP) assert(Math.abs(E.pval(t, d) - p) < 1e-9, 'p value ' + t + ' ' + d);
  console.log('decisions ok'); }

// 7. nothing left to decide: every spot kicked off, or an open spot with nobody to fill it
{ const Q = Array.from({ length: 101 }, (_, i) => i * 3), mk = (pos, team, o = {}) => ({ name: pos + team, pos, team, opp: 'Z' + team, slot: 1, q: Q, mean: 15, med: 15, ...o }), done = (pos, v) => mk(pos, 'D' + v, { fixed: v, mean: v, started: true });
  const pl = [done('QB', 20), done('WR', 9), mk('WR', 'L', { live: { pts: 5, left: .5, m0: 15 }, started: true }), done('RB', 14), mk('QB', 'O'), mk('WR', 'P')], base = { players: pl, C, opponents: [[4, 5]], N: 4000 };
  const a = E.solve({ ...base, slots: [], locked: [0, 1], cand: [], current: [0, 1], fa: [] }); assert(Math.abs(a.best.p - a.current.p) < 1e-9 && a.best.p > .3 && a.best.p < .9 && a.mine.every(x => x === 29) && !a.why.length && !a.waivers.length);
  const b = E.solve({ ...base, slots: ['RB'], locked: [0, 2], cand: [], current: [0, 2], fa: [] }); assert(b.best.p === b.current.p && b.best.p > 0);
  const c = E.solve({ ...base, players: [...pl, mk('RB', 'F')], slots: ['RB'], locked: [0, 2], cand: [], current: [0, 2], fa: [6] }); assert(c.waivers.length === 1 && c.waivers[0].gain > .05); console.log('nothing left to decide ok'); }

// 8. games in progress
{ const f = E.inGame, L = { pts: 10, left: .5, m0: 12 }, Q = Array.from({ length: 101 }, (_, i) => 100 + i), avg = L => { let t = 0; for (let i = 0; i < 1000; i++) t += f(L, 24 * (i + .5) / 1000, (i + .5) / 1000); return t / 1000; };
  assert(Math.abs(f(L, 12, .5) - 16) < 1e-9 && Math.abs(f(L, 24, .99) - (16 + 12 * Math.SQRT1_2)) < 1e-9 && f(L, 0, .01) === 9.5); // half his forecast is left, 71% of its spread, and points don't come off the board
  const D = { pts: 10, left: 1, m0: 7, s0: 10, low: -5 }; assert(f(D, 7, .5) === 7 && f({ ...D, left: 0, pts: 3 }, 7, .5) === 3 && f({ ...D, left: .5 }, 0, .01) < 5); // a defense starts at 10 and drifts to its forecast
  assert(f({ ...L, left: 0 }, 24, .9) === 10 && Math.abs(avg({ ...L, q: Q }) - (.55 * 15 + .45 * avg(L))) < .05 && Math.abs(avg({ ...L, q: Q, d: 1 }) - avg({ ...L, q: Q }) - .55) < .03); console.log('in-game ok'); }

// 6. trades: exact cases, both-sides gain, and the win formula against drawing every player from a gamma
{ const T = require('../site/trade.js'), plays = Object.fromEntries('ABCDEFGH'.split('').map(t => [t, { 10: true, 11: t !== 'B', 12: true, 13: true }])), mk = (pos, m, k) => ({ pos, m, team: 'ABCDEFGH'[k % 8], gone: 0 });
  const R = [[18, [17, 15, 14, 13], [8, 7, 6], 9], [18, [8, 7, 6], [17, 15, 14, 13], 9], [18, [12, 11, 9], [12, 11, 9], 9], [18, [12, 11, 9], [12, 11, 9], 9]], players = [], teams = R.map(([q, r, w, t]) => { const l = []; [['QB', [q]], ['RB', r], ['WR', w], ['TE', [t]]].forEach(([p, ms]) => ms.forEach(m => { l.push(players.length); players.push(mk(p, m, players.length)); })); return l; });
  const job = { weeks: [10, 11, 12, 13], slots: ['QB', 'RB', 'RB', 'WR', 'WR', 'TE', 'FLEX'], players, teams, opp: [[1, 0, 3, 2], [2, 3, 0, 1], [3, 2, 1, 0], [-1, -1, -1, -1]], plays, rep: { QB: 12, RB: 5, WR: 5, TE: 5 } };
  const w = T.world(job, 200), o = teams.map((_, t) => T.odds(w, t, w.line[t])); [0, 1].forEach(k => assert(Math.abs(o[0][0] + o[1][0] - 1) < 1e-9)); players.forEach((p, i) => { for (let s = 0; s < 200; s++) if (!plays[p.team][11]) assert(!w.act[i][200 + s], 'bye'); });
  const f = T.find(job, 0, () => { }, { keep: .02 }); assert(f.list.length && f.list.every(x => x.me >= .02 && x.them >= .02)); const best = f.list[0], P = i => players[i].pos; assert(best.b === 1 && best.give.some(i => P(i) === 'RB') && best.get.some(i => P(i) === 'WR'));
  const x = T.analyze(job, 0, best.b, best.give, best.get, 800); assert(Math.abs(x.a.gain - best.me) < .08 && Math.abs(x.b.gain - best.them) < .08, x.a.gain + ' ' + best.me); const back = T.analyze(job, best.b, 0, best.get, best.give, 800); assert(Math.abs(back.a.gain - x.b.gain) < 1e-6);
  const r = E.rng(5), nrm = () => Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r()), gam = k => { const d = k - 1 / 3, c = 1 / Math.sqrt(9 * d); for (;;) { const z = nrm(), v = (1 + c * z) ** 3; if (v > 0 && Math.log(1 - r()) < z * z / 2 + d - d * v + d * Math.log(v)) return d * v; } };
  let worst = 0; for (const [A, B] of [[[20, 16, 11, 14, 11, 8, 10], [17, 12, 9, 12, 9, 7, 8]], [[22, 9, 7, 17, 13, 9, 9], [18, 17, 13, 9, 8, 8, 10]], [[15, 8, 7, 9, 7, 5, 6], [22, 18, 14, 17, 13, 10, 12]]]) { const ps = ['QB', 'RB', 'RB', 'WR', 'WR', 'TE', 'RB'], v = L => L.reduce((s, m, i) => s + T.spread(ps[i], m), 0), sm = L => L.reduce((a, b) => a + b, 0), draw = L => L.reduce((s, m, i) => { const q = T.spread(ps[i], m); return s + gam(m * m / q) * q / m; }, 0); let c = 0; const n = 60000; for (let i = 0; i < n; i++) c += draw(A) > draw(B); worst = Math.max(worst, Math.abs(c / n - E.cdf((sm(A) - sm(B)) / Math.sqrt(v(A) + v(B))))); }
  console.log('trades ok, best', best.me.toFixed(2), best.them.toFixed(2), '| win formula within', (100 * worst).toFixed(2), 'points of gamma draws'); assert(worst < .012); }

// 7. waivers: the best add, the best drop, open spots, and the same number in the list and the detail view
{ const T = require('../site/trade.js'), plays = Object.fromEntries('ABCDEFGH'.split('').map(t => [t, { 10: true, 11: true, 12: true }])), players = [], mk = (pos, m, x = {}) => players.push({ pos, m, team: 'ABCDEFGH'[players.length % 8], gone: 0, ...x }) - 1;
  const team = () => [mk('QB', 18), mk('RB', 13), mk('RB', 11), mk('RB', 7), mk('WR', 14), mk('WR', 11), mk('WR', 9), mk('TE', 9), mk('K', 8), mk('DST', 7)], teams = [team(), team(), team(), team()], scrub = mk('WR', 2), hurt = mk('RB', 1, { ir: 1 }), spareK = mk('K', 5); teams[0].push(scrub, hurt); teams[1].push(spareK);
  const star = mk('WR', 17), back = mk('RB', 6), junk = mk('TE', 3), job = { weeks: [10, 11, 12], slots: ['QB', 'RB', 'RB', 'WR', 'WR', 'TE', 'FLEX', 'K', 'DEF'], players, teams, opp: [[1, 0, 3, 2], [2, 3, 0, 1], [-1, -1, -1, -1]], plays, rep: { QB: 12, RB: 5, WR: 5, TE: 5 }, fa: [junk, back, star], open: 0 };
  const r = T.waivers(job, 0), top = r.list[0]; assert(top.add === star && top.drop === scrub && top.gain > .1, JSON.stringify(r.list)); assert(r.list[2].add === junk && Math.abs(r.list[2].gain) < .01); assert(!T.droppable(job, 0).includes(hurt) && T.droppable(job, 1).includes(spareK) && T.droppable(job, 1).filter(i => players[i].pos === 'K').length === 1);
  const d = T.pickup(job, 0, star, scrub); assert(Math.abs(d.a.gain - top.gain) < 1e-9 && d.b === null && d.alts[0][0] === scrub && Math.abs(d.alts[0][1] - top.gain) < 1e-9 && d.alts.at(-1)[1] < d.alts[0][1]);
  const o = T.waivers({ ...job, open: 1 }, 0).list[0]; assert(o.add === star && o.drop === null && o.gain >= top.gain - 1e-9); // the week already under way is added on top, can change which drop is best, and works with no later weeks
  const g = Object.fromEntries([junk, back, star].flatMap(f => T.droppable(job, 0).map(d => [f + '|' + d, [d === scrub ? -.3 : f === back ? .2 : 0, 100]]))); g['|' + scrub] = [-.3, 90]; const lw = { ...job, wk: { before: .5, pts: 95, g } }, L = T.waivers(lw, 0).list, bk = L.find(x => x.add === back); assert(L.every(x => x.drop !== scrub)); assert(bk.gain > .1); const e = T.pickup(lw, 0, back, bk.drop); assert(Math.abs(e.a.gain - bk.gain) < 1e-9 && e.a.before.length === 4 && Math.abs(e.a.after[0] - .7) < 1e-9 && Math.abs(T.sum(e.a.after) - T.sum(e.a.before) - e.a.gain) < 1e-9);
  const z = { ...lw, weeks: [], opp: [] }, y = T.waivers(z, 0).list[0]; assert(y.add === back && Math.abs(y.gain - .2) < 1e-9); const q = T.pickup(z, 0, back, y.drop).a; assert(q.pts[0] === 95 && q.pts[1] === 100 && q.better === 1 && q.before.length === 1);
  console.log('waivers ok, best adds', top.gain.toFixed(2)); }

// seating: the latest kickoffs go in the widest spots
{ const mk = (...L) => L.map(([pos, ko, mean]) => ({ pos, ko, mean })), S = ['QB', 'RB', 'RB', 'WR', 'WR', 'TE', 'FLEX', 'FLEX', 'SUPER_FLEX'], P_ = mk(['QB', 1, 20], ['RB', 1, 15], ['RB', 4, 14], ['WR', 8, 18], ['WR', 1, 12], ['TE', 9, 8], ['WR', 4, 11], ['RB', 1, 9], ['QB', 1, 17], ['WR', 9, 5]);
  const ids = [0, 1, 2, 3, 4, 5, 6, 7, 8], at = E.place(ids, S, P_), pos = at.map(i => P_[i].pos); assert(ids.every(i => at.includes(i)) && S.every((s, k) => E.FLEX[s].includes(pos[k])) && pos[8] === 'QB' && at[5] === 5 && at.slice(6, 8).includes(3)); // two QBs: one must sit in superflex; the only TE can't leave his spot; the 8 o'clock WR goes to flex
  // every legal seating: none has later kickoffs, widest spot first
  const key = a => S.map((s, k) => [E.FLEX[s].length, P_[a[k]].ko]).sort((x, y) => y[0] - x[0] || y[1] - x[1]).map(x => x[1]); let best = null; (function go(k, a) { if (k === S.length) { const v = key(a); if (!best || v.some((x, j) => x > best[j] && v.slice(0, j).every((y, m) => y === best[m]))) best = v; return; } for (const i of ids) if (!a.includes(i) && E.FLEX[S[k]].includes(P_[i].pos)) go(k + 1, [...a, i]); })(0, []); assert.deepStrictEqual(key(at), best);
  // already right: no moves, however equal kickoffs are seated; one swap when flex holds the early man
  const F = ['RB', 'WR', 'WR', 'FLEX'], Q = mk(['RB', 1, 10], ['WR', 1, 10], ['WR', 4, 9], ['WR', 4, 15]), mv = cur => E.moves(E.place([0, 1, 2, 3], F, Q, cur), F, cur, Q);
  assert(mv({ 0: 'RB', 1: 'WR', 2: 'WR', 3: 'FLEX' }).length === 0 && mv({ 0: 'RB', 1: 'WR', 3: 'WR', 2: 'FLEX' }).length === 0); const m = mv({ 0: 'RB', 1: 'FLEX', 2: 'WR', 3: 'WR' }); assert(m.length === 1 && m[0].id === 2 && m[0].swap === 1 && m[0].to === 'FLEX' && m[0].later);
  const h = E.place([0, 1, 3], F, Q); assert(h[3] === -1 && h[0] === 0); // an open spot is the flex
  assert.deepStrictEqual(E.tidy(F, [0, 3, 1, 2], Q), [0, 1, 3, 2]); console.log('flex spots ok'); }
