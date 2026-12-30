/* Kickers and defenses under any league's rules. data/kd.json holds real games since 2016, one stat line each. A forecast is a few numbers (th) that say how much each of those games counts:
   weight = exp(th x stats). Every game is scored under the league's rules, and the weighted scores are the forecast. pipeline/kdst.py works out th and has the same scoring; tests/kdst.test.js compares them. */
(function (root) {
  'use strict';
  const KC = ['m19', 'm29', 'm39', 'm49', 'm59', 'm60', 'x19', 'x29', 'x39', 'x49', 'x59', 'x60', 'yds', 'y30', 'xp', 'xpx'], DC = ['sack', 'int', 'fr', 'sfr', 'ff', 'sff', 'safe', 'td', 'sttd', 'blk', 'pa', 'ya', 'tfl', 'qbh', 'pd', 'syd', 'iyd', 'fyd', 'kyd', 'pyd', 'two', 'punt', 'tao', 'stop', 'solo', 'ast'];
  const COL = { K: KC, DST: DC }, IX = { K: Object.fromEntries(KC.map((c, i) => [c, i])), DST: Object.fromEntries(DC.map((c, i) => [c, i])) };
  const STD = { K: { fgm_0_19: 3, fgm_20_29: 3, fgm_30_39: 3, fgm_40_49: 4, fgm_50_59: 5, fgm_60p: 6, fgmiss: -1, xpm: 1, xpmiss: -1 }, DST: { sack: 1, int: 2, fum_rec: 2, def_st_fum_rec: 1, ff: 1, def_st_ff: 1, safe: 2, def_td: 6, def_st_td: 6, blk_kick: 2, pts_allow_0: 10, pts_allow_1_6: 7, pts_allow_7_13: 4, pts_allow_14_20: 1, pts_allow_28_34: -1, pts_allow_35p: -4 } };
  const ONE = { sack: 'sack', int: 'int', safe: 'safe', def_td: 'td', def_st_td: 'sttd', blk_kick: 'blk', tkl_loss: 'tfl', qb_hit: 'qbh', def_pass_def: 'pd', sack_yd: 'syd', int_ret_yd: 'iyd', fum_ret_yd: 'fyd', def_kr_yd: 'kyd', def_pr_yd: 'pyd', def_2pt: 'two', def_forced_punts: 'punt', def_3_and_out: 'tao', def_4_and_stop: 'stop', pts_allow: 'pa', yds_allow: 'ya' };
  const MINE = { K: /^(fgm|fgmiss|xpm|xpmiss)(_|$)/, DST: /^(sack|sack_yd|int|int_ret_yd|fum_rec|fum_ret_yd|ff|safe|blk_kick|tkl|tkl_solo|tkl_ast|tkl_loss|qb_hit|def_(td|st_td|st_ff|st_fum_rec|2pt|pass_def|kr_yd|pr_yd|forced_punts|3_and_out|4_and_stop)|(pts|yds)_allow(_.*)?)$/ };
  const tier = t => { if (t.endsWith('p')) return [+t.slice(0, -1), 1e9]; const a = t.split('_').map(Number), lo = a[0], hi = a[a.length - 1]; return [lo === 0 ? -1e9 : lo, lo === 0 && hi === 100 ? 99 : hi]; };
  /* The part of a league's settings that is about this position; the usual rules where it has none */
  function own(pos, sc) { const o = {}; for (const k in sc || {}) if (sc[k] && MINE[pos].test(k)) o[k] = +sc[k]; return Object.keys(o).length ? o : STD[pos]; }
  const rules = new Map(), tag = (pos, sc) => { const o = own(pos, sc); return pos + JSON.stringify(Object.keys(o).sort().map(k => [k, o[k]])); };
  function rule(pos, sc) {
    const key = tag(pos, sc); if (rules.has(key)) return rules.get(key); const s = own(pos, sc), g = k => s[k] || 0, w = new Float64Array(COL[pos].length), ix = IX[pos], T = [];
    if (pos === 'K') { for (const [b, n, l] of [['19', '_0_19', 0], ['29', '_20_29', 0], ['39', '_30_39', 0], ['49', '_40_49', 0], ['59', '_50_59', 1], ['60', '_60p', 1]]) { w[ix['m' + b]] = g('fgm') + g('fgm' + n) + l * g('fgm_50p'); w[ix['x' + b]] = g('fgmiss') + g('fgmiss' + n) + l * g('fgmiss_50p'); } w[ix.yds] = g('fgm_yds'); w[ix.y30] = g('fgm_yds_over_30'); w[ix.xp] = g('xpm'); w[ix.xpx] = g('xpmiss'); }
    else { for (const k in ONE) w[ix[ONE[k]]] += g(k); w[ix.fr] += g('fum_rec'); w[ix.sfr] += g('def_st_fum_rec') - g('fum_rec'); w[ix.ff] += g('ff'); w[ix.sff] += g('def_st_ff') - g('ff'); w[ix.solo] += .9 * (g('tkl_solo') + g('tkl')); w[ix.ast] += .9 * (g('tkl_ast') + g('tkl')); for (const k in s) { const m = /^(pts|yds)_allow_(.+)$/.exec(k); if (m) T.push([ix[m[1] === 'pts' ? 'pa' : 'ya'], ...tier(m[2]), s[k]]); } }
    const nz = [...w.keys()].filter(i => w[i]), r = { key, std: key === tag(pos, null), score: x => { let v = 0; for (const i of nz) v += w[i] * x[i]; for (const [i, lo, hi, p] of T) if (x[i] >= lo && x[i] <= hi) v += p; return v; } }; rules.set(key, r); return r;
  }
  const aims = { K: x => [x[0] + x[1] + x[2], x[3], x[4] + x[5], x[6] + x[7] + x[8] + x[9] + x[10] + x[11], x[14]], DST: x => [x[0], x[1] + x[2], x[10], x[11]] };
  const U = [.001, ...Array.from({ length: 99 }, (_, i) => (i + 1) / 100), .999];
  let LIB = null; const cache = { K: new Map(), DST: new Map() }, F = {}, shown = new Map();
  function use(lib) { LIB = lib; for (const p of ['K', 'DST']) { F[p] = lib[p].map(aims[p]); cache[p].clear(); } shown.clear(); }
  function weights(pos, th) { const a = F[pos].map(f => { let t = 0; for (let j = 0; j < th.length; j++) t += th[j] * f[j]; return t; }), top = Math.max(...a), w = a.map(x => Math.exp(x - top)), s = w.reduce((x, y) => x + y, 0); return w.map(x => x / s); }
  const quant = (o, v, w, U_) => { let c = 0, k = 0, pc = 0, pv = v[o[0]]; const out = []; for (const i of o) { const m = c + w[i] / 2; while (k < U_.length && U_[k] <= m) { out.push(m > pc ? pv + (v[i] - pv) * Math.max(0, (U_[k] - pc) / (m - pc)) : v[i]); k++; } pc = m; pv = v[i]; c += w[i]; } while (k++ < U_.length) out.push(pv); return out; };
  /* -> {m: average, q: 101 levels in tenths of a point, sd} */
  function curve(pos, th, sc) {
    const r = rule(pos, sc); let S = cache[pos].get(r.key); if (!S) { const v = LIB[pos].map(r.score); S = { v, o: [...v.keys()].sort((a, b) => v[a] - v[b]), by: new Map() }; cache[pos].set(r.key, S); } const k = th.join(); if (S.by.has(k)) return S.by.get(k);
    const w = weights(pos, th); let m = 0, s = 0; S.v.forEach((x, i) => { m += w[i] * x; s += w[i] * x * x; }); const out = { m, sd: Math.sqrt(Math.max(0, s - m * m)), q: quant(S.o, S.v, w, U).map(x => Math.round(x * 10)) }; S.by.set(k, out); return out;
  }
  /* What the forecast expects of each stat: [name, median, average] */
  function stats(pos, th) {
    const k = pos + th.join(); if (shown.has(k)) return shown.get(k); const w = weights(pos, th), L = LIB[pos], i = IX[pos], sum = (...c) => x => c.reduce((a, n) => a + x[i[n]], 0);
    const R = pos === 'K' ? [['Field goals under 40', sum('m19', 'm29', 'm39')], ['Field goals 40–49', sum('m49')], ['Field goals 50+', sum('m59', 'm60')], ['Missed field goals', sum('x19', 'x29', 'x39', 'x49', 'x59', 'x60')], ['Extra points', sum('xp')]] : [['Sacks', sum('sack')], ['Takeaways', sum('int', 'fr')], ['Touchdowns', sum('td', 'sttd')], ['Points allowed', sum('pa')], ['Yards allowed', sum('ya')]];
    const out = R.map(([n, f]) => { const v = L.map(f), o = [...v.keys()].sort((a, b) => v[a] - v[b]); let c = 0, md = v[o[0]]; for (const j of o) { c += w[j]; if (c >= .5) { md = v[j]; break; } } return [n, md, v.reduce((a, x, j) => a + w[j] * x, 0)]; }); shown.set(k, out); return out;
  }
  const api = { use, curve, stats, rule, own, COL, STD, ready: () => !!LIB, custom: (pos, sc) => !rule(pos, sc).std, score: (pos, x, sc) => rule(pos, sc).score(x) }; if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.KD = api;
})(typeof self !== 'undefined' ? self : this);
