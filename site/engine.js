/* Simulation + lineup search. Runs in a Web Worker in the browser and in Node for the tests. */
(function (root) {
  'use strict';
  const FLEX = { QB: ['QB'], RB: ['RB'], WR: ['WR'], TE: ['TE'], K: ['K'], DEF: ['DST'], DST: ['DST'], FLEX: ['RB', 'WR', 'TE'], SUPER_FLEX: ['QB', 'RB', 'WR', 'TE'], REC_FLEX: ['WR', 'TE'], WRRB_FLEX: ['RB', 'WR'] };
  const POS = ['QB', 'RB', 'WR', 'TE', 'K', 'DST'];

  function rng(a) { // mulberry32
    return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  }
  function gauss(r) { let s = null; return () => { if (s !== null) { const v = s; s = null; return v; } const m = Math.sqrt(-2 * Math.log(1 - r())), t = 6.283185307179586 * r(); s = m * Math.sin(t); return m * Math.cos(t); }; }
  function cdf(x) { // Phi, error < 7.5e-8
    const k = 1 / (1 + .2316419 * Math.abs(x)), d = .3989422804014327 * Math.exp(-x * x / 2);
    const p = d * k * (.31938153 + k * (-.356563782 + k * (1.781477937 + k * (-1.821255978 + k * 1.330274429))));
    return x > 0 ? 1 - p : p;
  }
  function draw(q, u) { // q: 101 quantiles x10 at .001,.01..,.99,.999
    let i, f;
    if (u <= .001) return q[0] / 10; if (u >= .999) return q[100] / 10;
    if (u < .01) { i = 0; f = (u - .001) / .009; } else if (u >= .99) { i = 99; f = (u - .99) / .009; } else { const t = u * 100; i = Math.floor(t); f = t - i; }
    return (q[i] + f * (q[i + 1] - q[i])) / 10;
  }
  const slotIx = p => p.pos === 'QB' ? 0 : p.pos === 'RB' ? (p.slot > 1 ? 2 : 1) : p.pos === 'WR' ? 2 + Math.min(p.slot || 3, 3) : p.pos === 'TE' ? 6 : p.pos === 'K' ? 7 : 8;
  function rho(a, b, C) {
    const i = slotIx(a), j = slotIx(b);
    if (a.team !== b.team) return C[i][9 + j];
    return i !== j ? C[i][j] : a.pos === 'WR' ? C[4][5] : a.pos === 'RB' ? C[1][2] : 0;
  }
  function chol(R, n) {
    for (let shrink = 1; ; shrink *= .95) {
      const L = new Float64Array(n * n); let ok = true;
      for (let i = 0; i < n && ok; i++) for (let j = 0; j <= i; j++) {
        let s = i === j ? 1 : R[i * n + j] * shrink; for (let k = 0; k < j; k++) s -= L[i * n + k] * L[j * n + k];
        if (i === j) { if (s < 1e-6) { ok = false; break; } L[i * n + i] = Math.sqrt(s); } else L[i * n + j] = s / L[j * n + j];
      }
      if (ok) return L;
    }
  }
  /* Players in the same NFL game are drawn one at a time in a random order. Each row of the Cholesky factor of the
     re-ordered matrix is exactly the conditional normal given everyone already drawn. */
  function simulate(players, C, N, seed, orders = 40) {
    const r = rng(seed), g = gauss(r), out = players.map(() => new Float32Array(N)), games = {};
    players.forEach((p, i) => { if (p.fixed != null) out[i].fill(p.fixed); else (games[[p.team, p.opp].sort().join('@')] ||= []).push(i); });
    for (const ids of Object.values(games)) {
      const n = ids.length, sets = [];
      for (let o = 0; o < (n < 3 ? 2 : orders); o++) {
        const ord = ids.slice(); for (let i = n - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [ord[i], ord[j]] = [ord[j], ord[i]]; }
        const R = new Float64Array(n * n); for (let i = 0; i < n; i++) for (let j = 0; j < i; j++) R[i * n + j] = rho(players[ord[i]], players[ord[j]], C);
        sets.push([ord, chol(R, n)]);
      }
      const e = new Float64Array(n);
      for (let s = 0; s < N; s++) {
        const [ord, L] = sets[Math.floor(r() * sets.length)];
        for (let i = 0; i < n; i++) {
          let z = L[i * n + i] * (e[i] = g()); for (let k = 0; k < i; k++) z += L[i * n + k] * e[k];
          const p = players[ord[i]], v = draw(p.q, cdf(z)); out[ord[i]][s] = p.live ? p.live.pts + p.live.left * v : v;
        }
      }
    }
    return out;
  }
  const sum = (D, ids, N) => { const t = new Float32Array(N); for (const i of ids) { const d = D[i]; for (let s = 0; s < N; s++) t[s] += d[s]; } return t; };
  const winp = (a, b) => { let w = 0; for (let s = 0; s < a.length; s++) w += a[s] > b[s] ? 1 : a[s] === b[s] ? .5 : 0; return w / a.length; };

  function mixes(slots) { // every way flex spots can split across positions
    let set = new Map([['0,0,0,0,0,0', [0, 0, 0, 0, 0, 0]]]);
    for (const s of slots) { const nx = new Map(); for (const c of set.values()) for (const p of FLEX[s] || []) { const d = c.slice(); d[POS.indexOf(p)]++; nx.set(d.join(), d); } set = nx; }
    return [...set.values()];
  }
  /* Exhaustive search over legal starter sets for the open slots. target[s] is the score to beat in simulation s. */
  function search(D, N, players, cand, slots, start, target, must = -1, cap = 250000, few = Math.min(N, 1500)) {
    const by = POS.map(p => cand.filter(i => players[i].pos === p).sort((a, b) => players[b].mean - players[a].mean));
    let use = slots.slice(), M = [];
    const fits = c => c.every((k, i) => k <= by[i].length) && (must < 0 || c[POS.indexOf(players[must].pos)] > 0);
    const comb = (n, k) => { let v = 1; for (let i = 0; i < k; i++) v = v * (n - i) / (i + 1); return v; };
    for (; ;) { M = mixes(use).filter(fits); if (M.length || !use.length) break; const drop = use.findIndex((s, i) => { const u = use.filter((_, j) => j !== i); return mixes(u).some(fits); }); use.splice(drop < 0 ? use.length - 1 : drop, 1); }
    const size = () => M.reduce((a, c) => a + c.reduce((x, k, i) => x * comb(by[i].length, k), 1), 0);
    while (size() > cap) { let w = 0; by.forEach((b, i) => { if (b.length > by[w].length) w = i; }); const L = by[w]; const k = L.length - 1; L.splice(L[k] === must ? k - 1 : k, 1); }
    const n = use.length, buf = Array.from({ length: n + 1 }, () => new Float32Array(few)); buf[0].set(start.subarray(0, few));
    let best = { p: -1, ids: [] }, tried = 0; const pick = [];
    const leafs = (A, d) => { let w = 0; for (let s = 0; s < few; s++) { const v = A[s] + d[s]; w += v > target[s] ? 2 : v === target[s] ? 1 : 0; } return w; };
    const KEEP = 400; let top = [], floor = -1; // finalists: the best 400 on the first 1,500 simulations
    for (const c of M) {
      const seq = []; c.forEach((k, i) => { for (let j = 0; j < k; j++) seq.push([i, j]); });
      (function go(d, from) {
        const [pi] = seq[d], L = by[pi], last = d === n - 1, same = d + 1 < n && seq[d + 1][0] === pi; let rem = 0; for (let e = d; e < n && seq[e][0] === pi; e++) rem++;
        for (let i = from; i <= L.length - rem; i++) {
          const id = L[i]; pick[d] = id;
          if (last) { if (must < 0 || pick.includes(must)) { tried++; const p = leafs(buf[d], D[id]); if (p > floor) { top.push([p, pick.slice()]); if (top.length > 4 * KEEP) { top.sort((a, b) => b[0] - a[0]); top.length = KEEP; floor = top[KEEP - 1][0]; } } } }
          else { const a = buf[d], b = buf[d + 1], x = D[id]; for (let s = 0; s < few; s++) b[s] = a[s] + x[s]; go(d + 1, same ? i + 1 : 0); }
        }
      })(0, 0);
    }
    top.sort((a, b) => b[0] - a[0]); for (const [, ids] of top.slice(0, KEEP)) { const t = start.slice(); for (const i of ids) { const d = D[i]; for (let s = 0; s < N; s++) t[s] += d[s]; } const p = winp(t, target); if (p > best.p) best = { p, ids }; }
    if (!n) best = { p: winp(start, target), ids: [] };
    best.tried = tried; best.empty = slots.length - n; return best;
  }
  /* job: {players, C, N, slots(open), locked(ids already playing in my lineup), bench+starters cand, current, opponents:[[ids]..], fa:[ids]} */
  function solve(job, say = () => { }) {
    const { players, C, slots, locked, cand, current, opponents, fa = [], N = 10000, seed = 11 } = job;
    say('Simulating games');
    const D = simulate(players, C, N, seed), tgt = X => { const T = opponents.map(o => sum(X, o, N)); if (T.length === 1) return T[0]; const m = T[0].slice(); for (const t of T) for (let s = 0; s < N; s++) if (t[s] < m[s]) m[s] = t[s]; return m; };
    const T = tgt(D), S = sum(D, locked, N);
    say('Searching lineups'); const best = search(D, N, players, cand, slots, S, T);
    const F = simulate(players, C, N, seed + 1000), TF = tgt(F), wp = ids => winp(sum(F, ids, N), TF);
    const full = [...locked, ...best.ids], res = { best: { ids: best.ids, p: wp(full) }, current: { ids: current, p: wp(current) }, tried: best.tried, empty: best.empty };
    if (res.current.p >= res.best.p && current.length >= full.length) res.best = { ids: current.filter(i => !locked.includes(i)), p: res.current.p, same: true };
    explain.C = C; const bench = () => cand.filter(i => !res.best.ids.includes(i)), look = () => explain(F, N, players, [...locked, ...res.best.ids], res.best.ids, bench(), slots, TF, opponents.length === 1 ? opponents[0] : []);
    // On fresh draws, a lower-average pick must beat the higher-average alternative by more than noise, or the higher average starts
    for (let k = 0; k < 12; k++) { const w = look().filter(x => x.gain < .002).sort((x, y) => x.gain - y.gain)[0]; if (!w) break; res.best.ids = res.best.ids.map(i => i === w.id ? w.over : i); res.best.p = wp([...locked, ...res.best.ids]); res.best.same = res.best.ids.every(i => current.includes(i)) && locked.length + res.best.ids.length === current.length; }
    const base = [...locked, ...res.best.ids]; res.mine = sum(F, base, N); res.cur = sum(F, current, N); res.opp = TF; res.why = look();
    res.waivers = [];
    // A new player joins the best lineup directly, or together with one more change from the bench
    const legal = new Set(mixes(slots).map(String)), sig = ids => String(POS.map(p => ids.filter(i => players[i].pos === p).length)), start = res.best.ids, tb = sum(D, [...locked, ...start], N), hole = start.length < slots.length, spare = bench();
    const add = f => {
      let b = { p: -1, ids: [] }; const f_ = D[f], m = Math.min(N, 4000);
      const test = (ids, o1, i2, o2) => { if (!legal.has(sig(ids))) return; let w = 0; const a = o1 >= 0 ? D[o1] : null, c = i2 >= 0 ? D[i2] : null, d = o2 >= 0 ? D[o2] : null; for (let s = 0; s < m; s++) { const v = tb[s] + f_[s] - (a ? a[s] : 0) + (c ? c[s] - d[s] : 0); w += v > T[s] ? 2 : v === T[s] ? 1 : 0; } if (w > b.p) b = { p: w, ids }; };
      if (hole && seat([...start, f], slots, players).includes(f) && start.every(i => seat([...start, f], slots, players).includes(i))) return { p: 1, ids: [...start, f] };
      for (const o of start) { const one = start.map(i => i === o ? f : i); test(one, o, -1, -1); for (const x of spare) for (const y of start) if (y !== o) test(one.map(i => i === y ? x : i), o, x, y); }
      return b;
    };
    fa.forEach((f, k) => {
      say('Checking free agents', (k + 1) / fa.length); if (!slots.some(s => (FLEX[s] || []).includes(players[f].pos))) return;
      const b = add(f); if (b.p < 0) return;
      const p = wp([...locked, ...b.ids]), ids = b.ids; res.waivers.push({ id: f, p, gain: p - res.best.p, out: res.best.ids.filter(i => !ids.includes(i)), ids });
    });
    res.waivers.sort((a, b) => b.gain - a.gain); return res;
  }
  /* Why is a starter with a lower average than an eligible bench player still the pick? Split the change in
     z = mean(margin) / sd(margin) into average, own spread, ties to my lineup, and ties to the opponent. */
  function explain(F, N, players, base, open, bench, slots, T, opp) {
    const legal = new Set(mixes(slots).map(String)), sig = ids => String(POS.map(p => ids.filter(i => players[i].pos === p).length)), mean = x => { let t = 0; for (let s = 0; s < N; s++) t += x[s]; return t / N; };
    const cov = (x, y) => { const a = mean(x), b = mean(y); let t = 0; for (let s = 0; s < N; s++) t += (x[s] - a) * (y[s] - b); return t / N; }, tot = sum(F, base, N), out = [], C = explain.C;
    const top = (i, ids, sign) => { let b = null; for (const j of ids) if (j !== i && players[j].fixed == null && players[i].team && (players[j].team === players[i].team || players[j].team === players[i].opp)) { const r = rho(players[i], players[j], C); if (r * sign > .06 && (!b || r * sign > b.r * sign)) b = { id: j, r }; } return b; };
    for (const a of open) {
      const L = bench.filter(b => players[b].mean > players[a].mean + .05 && legal.has(sig(open.map(i => i === a ? b : i)))); if (!L.length) continue; const b = L.reduce((x, y) => players[y].mean > players[x].mean ? y : x), A = F[a], B = F[b], R = new Float32Array(N); for (let s = 0; s < N; s++) R[s] = tot[s] - A[s];
      const alt = new Float32Array(N), ma = new Float32Array(N), mb = new Float32Array(N); for (let s = 0; s < N; s++) { alt[s] = R[s] + B[s]; ma[s] = tot[s] - T[s]; mb[s] = alt[s] - T[s]; }
      const m = (mean(ma) + mean(mb)) / 2, v = (cov(ma, ma) + cov(mb, mb)) / 2, sd = Math.sqrt(v), z = m / sd, phi = .39894 * Math.exp(-z * z / 2), k = -phi * m / (2 * sd * v);
      out.push({ id: a, over: b, gain: winp(tot, T) - winp(alt, T), dog: m < 0, avg: phi * (mean(A) - mean(B)) / sd, own: k * (cov(A, A) - cov(B, B)), mine: k * 2 * (cov(A, R) - cov(B, R)), opp: -k * 2 * (cov(A, T) - cov(B, T)),
        withMine: top(a, base, 1), overMine: top(b, base.filter(i => i !== a), 1), antiOpp: top(a, opp, -1), withOpp: top(a, opp, 1), overOpp: top(b, opp, 1), overAnti: top(b, opp, -1) });
    }
    return out;
  }
  /* Put a set of players back into named slots (most restrictive slot first). */
  function seat(ids, slots, players) {
    const o = slots.map((s, i) => i).sort((a, b) => (FLEX[slots[a]] || []).length - (FLEX[slots[b]] || []).length), at = Array(slots.length).fill(-1);
    const L = ids.slice().sort((a, b) => players[b].mean - players[a].mean);
    (function go(k) { if (k === o.length) return L.every(i => at.includes(i)); for (const i of L) if (!at.includes(i) && (FLEX[slots[o[k]]] || []).includes(players[i].pos)) { at[o[k]] = i; if (go(k + 1)) return true; at[o[k]] = -1; } return L.length < slots.length && go(k + 1); })(0);
    return at;
  }
  /* Highest-scoring legal lineup when every player is worth a fixed number. For a given split of the flex spots the top players
     at each position are always best, so checking every split is exact. val(i) is player i's points; returns the chosen ids. */
  function top(ids, slots, posOf, val) {
    const by = POS.map(p => ids.filter(i => posOf(i) === p).sort((a, b) => val(b) - val(a))); let best = null, bt = -Infinity;
    for (const c of mixes(slots)) { let t = 0, L = []; c.forEach((k, i) => { for (const id of by[i].slice(0, k)) { t += val(id); L.push(id); } }); if (t > bt) { bt = t; best = L; } }
    return best || [];
  }
  const api = { top, rho, simulate, search, solve, seat, explain, winp, sum, draw, cdf, FLEX, POS };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.Engine = api;
})(typeof self !== 'undefined' ? self : this);
