const fs = require('fs'), E = require('../site/engine.js'), assert = require('assert'); const P = __dirname + '/../';
const cur = JSON.parse(fs.readFileSync(P + 'site/data/current.json')), M = JSON.parse(fs.readFileSync(P + 'site/data/model.json')), C = M.cross;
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
