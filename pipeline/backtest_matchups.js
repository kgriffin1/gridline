// Random fantasy matchups replayed on past weeks: did teams we gave X% actually win X%?
const fs = require('fs'), E = require('../site/engine.js'), P = __dirname + '/../', C = JSON.parse(fs.readFileSync(P + 'site/data/model.json')).cross;
const I = C.map((r, i) => r.map((_, j) => i === j ? 1 : 0)), acc = {}; JSON.parse(fs.readFileSync(P + 'site/data/accuracy.json')).forEach(r => { if (r[5]) { const g = r[7].half || r[7].p4 || r[7].all; acc[[r[1], r[2], r[3]]] = g[4]; } });
const need = ['QB', 'RB', 'RB', 'WR', 'WR', 'WR', 'TE', 'K', 'DST'], cut = { QB: 26, RB: 40, WR: 55, TE: 20, K: 24, DST: 24 }; let s = 1; const r = () => { s = (s * 48271) % 2147483647; return s / 2147483647; };
const rows = [], weeks = new Set();
for (const f of fs.readdirSync(P + 'data/projections').sort()) {
  const d = JSON.parse(fs.readFileSync(P + 'data/projections/' + f)), pl = d.players.map(p => ({ ...p, q: p.q.half || p.q.p4 || p.q.all, mean: p.m.half ?? p.m.p4 ?? p.m.all, act: acc[[d.week, p.name, p.pos]] })).filter(p => p.act != null); if (pl.length < 250) continue; weeks.add(d.week);
  const by = {}; Object.keys(cut).forEach(k => by[k] = pl.filter(p => p.pos === k).slice(0, cut[k]));
  const D = E.simulate(pl, C, 4000, d.week), D0 = E.simulate(pl, I, 4000, d.week + 50), ix = new Map(pl.map((p, i) => [p, i]));
  for (let m = 0; m < 1500; m++) {
    const used = new Set(), mk = () => { let q; return need.map(k => { let L = by[k].filter(p => !used.has(p)); if (k === 'WR' && q && r() < .35) { const t = L.filter(p => p.team === q.team); if (t.length) L = t; } const p = L[Math.floor(r() * L.length)]; used.add(p); if (k === 'QB') q = p; return p; }); };
    const a = mk(), b = mk(), S = (X, t) => E.sum(X, t.map(p => ix.get(p)), 4000), act = t => t.reduce((x, p) => x + p.act, 0), aa = act(a), bb = act(b); if (aa === bb) continue;
    rows.push([E.winp(S(D, a), S(D, b)), E.winp(S(D0, a), S(D0, b)), aa > bb ? 1 : 0]);
  }
}
const ll = k => -rows.reduce((x, v) => { const p = Math.min(.995, Math.max(.005, v[k])); return x + (v[2] ? Math.log(p) : Math.log(1 - p)); }, 0) / rows.length;
const F = rows.flatMap(v => [[v[0], v[2]], [1 - v[0], 1 - v[2]]]), B = []; for (let i = 0; i < 10; i++) { const x = F.filter(v => v[0] >= i / 10 && v[0] < (i + 1) / 10 + (i === 9 ? 1 : 0)); if (x.length > 40) B.push([+(x.reduce((a, v) => a + v[0], 0) / x.length).toFixed(3), +(x.reduce((a, v) => a + v[1], 0) / x.length).toFixed(3), x.length]); }
const out = { n: rows.length, weeks: weeks.size, bins: B, ll_corr: +ll(0).toFixed(4), ll_ind: +ll(1).toFixed(4) }; fs.writeFileSync(P + 'site/data/winprob.json', JSON.stringify(out)); console.log(JSON.stringify(out));
