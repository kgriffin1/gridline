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
  /* A player whose game is on. Clock part: points so far, plus the share of his pre-game forecast that is left; what can still go either way shrinks with the
     square root of the time left. With live odds, q is his full-game total from current prices, trusted more the earlier it is. Weights tested on ten games, week 16 of 2026.
     low: a different floor, for defenses. s0: points a defense is given at kickoff and loses as the other team scores. */
  function inGame(L, v, u) { const c = Math.max(L.pts + L.left * (L.m0 - (L.s0 || 0)) + Math.sqrt(L.left) * (v - L.m0), L.low ?? L.pts - .5); if (!L.q) return c; const w = .25 + .6 * L.left; return w * Math.max(draw(L.q, u) + (L.d || 0), L.low ?? L.pts - 1) + (1 - w) * c; }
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
          const p = players[ord[i]], v = draw(p.q, cdf(z)); out[ord[i]][s] = p.live ? inGame(p.live, v, cdf(z)) : v;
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
  function search(D, N, players, cand, slots, start, target, must = -1, cap = 250000, few = Math.min(N, 1500), wt = null) { // wt: how much each simulation counts (all the same if left out)
    const by = POS.map(p => cand.filter(i => players[i].pos === p).sort((a, b) => players[b].mean - players[a].mean));
    let use = slots.slice(), M = [];
    const fits = c => c.every((k, i) => k <= by[i].length) && (must < 0 || c[POS.indexOf(players[must].pos)] > 0);
    const comb = (n, k) => { let v = 1; for (let i = 0; i < k; i++) v = v * (n - i) / (i + 1); return v; };
    for (; ;) { M = mixes(use).filter(fits); if (M.length || !use.length) break; const drop = use.findIndex((s, i) => { const u = use.filter((_, j) => j !== i); return mixes(u).some(fits); }); use.splice(drop < 0 ? use.length - 1 : drop, 1); }
    const size = () => M.reduce((a, c) => a + c.reduce((x, k, i) => x * comb(by[i].length, k), 1), 0);
    while (size() > cap) { let w = 0; by.forEach((b, i) => { if (b.length > by[w].length) w = i; }); const L = by[w]; const k = L.length - 1; L.splice(L[k] === must ? k - 1 : k, 1); }
    const n = use.length, buf = Array.from({ length: n + 1 }, () => new Float32Array(few)); buf[0].set(start.subarray(0, few));
    let best = { p: -1, ids: [] }, tried = 0; const pick = [];
    const leafs = (A, d) => { let w = 0; if (wt) { for (let s = 0; s < few; s++) { const v = A[s] + d[s]; if (v > target[s]) w += wt[s]; } return w; } for (let s = 0; s < few; s++) { const v = A[s] + d[s]; w += v > target[s] ? 2 : v === target[s] ? 1 : 0; } return w; };
    const KEEP = 400; let top = [], floor = -1; // finalists: the best 400 on the first 1,500 simulations
    for (const c of M) {
      const seq = []; c.forEach((k, i) => { for (let j = 0; j < k; j++) seq.push([i, j]); });
      if (!seq.length) continue;                            // every spot has kicked off, or nobody is left to fill the open ones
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
    best.tried = tried; best.empty = slots.length - n; best.top = n ? top.slice(0, KEEP).map(x => x[1]) : [[]]; return best;
  }
  /* job: {players, C, N, slots(open), locked(ids already playing in my lineup), bench+starters cand, current, opponents:[[ids]..], fa:[ids]} */
  function solve(job, say = () => { }) {
    const { players, C, slots, locked, cand, current, opponents, fa = [], N = 10000, seed = 11 } = job;
    say('Simulating games');
    const D = job.sims ? job.sims[0] : simulate(players, C, N, seed), tgt = X => { const T = opponents.map(o => sum(X, o, N)); if (T.length === 1) return T[0]; const m = T[0].slice(); for (const t of T) for (let s = 0; s < N; s++) if (t[s] < m[s]) m[s] = t[s]; return m; };
    const T = tgt(D), S = sum(D, locked, N);
    say('Searching lineups'); const best = search(D, N, players, cand, slots, S, T);
    const F = job.sims ? job.sims[1] : simulate(players, C, N, seed + 1000), TF = tgt(F), wp = ids => winp(sum(F, ids, N), TF);
    const full = [...locked, ...best.ids], res = { best: { ids: best.ids, p: wp(full) }, current: { ids: current, p: wp(current) }, tried: best.tried, empty: best.empty };
    if (res.current.p >= res.best.p && current.length >= full.length) res.best = { ids: current.filter(i => !locked.includes(i)), p: res.current.p, same: true };
    explain.C = C; const bench = () => cand.filter(i => !res.best.ids.includes(i)), look = () => explain(F, N, players, [...locked, ...res.best.ids], res.best.ids, bench(), slots, TF, opponents.length === 1 ? opponents[0] : []);
    let kept = false; if (job.fix) { const b = job.fix.filter(i => !locked.includes(i)); res.best = { ids: b, p: wp(job.fix), same: job.fix.length === current.length && job.fix.every(i => current.includes(i)) }; kept = true; } // a lineup chosen for other reasons, taken as it is
    for (const ids of job.also || []) { const q = wp(ids); if (q > res.best.p) { res.best = { ids: ids.filter(i => !locked.includes(i)), p: q }; kept = true; } } // a lineup already known to do better is kept as it is
    // On fresh draws, a lower-average pick must beat the higher-average alternative by more than noise, or the higher average starts
    for (let k = 0; k < 12 && !kept; k++) { const w = look().filter(x => x.gain < .002).sort((x, y) => x.gain - y.gain)[0]; if (!w) break; res.best.ids = res.best.ids.map(i => i === w.id ? w.over : i); res.best.p = wp([...locked, ...res.best.ids]); res.best.same = res.best.ids.every(i => current.includes(i)) && locked.length + res.best.ids.length === current.length; }
    // Never worse than what is set now, and what is set now stays unless a change is worth something: TOL of win chance, or NEAR points of average (in a lopsided matchup nothing moves the chance much)
    const avg = ids => ids.reduce((a, i) => a + players[i].mean, 0), set_ = current.filter(i => !locked.includes(i)), ok = current.length >= full.length && set_.every(i => cand.includes(i));
    if (!job.fix && (res.current.p > res.best.p && current.length >= full.length || ok && !kept && res.best.p - res.current.p < TOL && avg(res.best.ids) - avg(set_) < NEAR)) res.best = { ids: set_, p: res.current.p, same: true };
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
  /* The opponent's best lineup: the one that beats me most often. That depends on my lineup and mine depends on his, so the two are worked out in turns until neither side wants to change. If they never settle, mine is the one with the best worst case and his is the best answer to it (best.loop).
     Every comparison uses the same simulated weeks. job: as for solve, against his current lineup, with all his players in job.players; job.rival: {slots, locked, cand, current} for him.
     first: solve(job). Switching him to his best lineup can then never raise my chance, whichever of my lineups is shown.
     -> best: {ids, r} his lineup against my best one, and solve's answer to it; now: the same against my current lineup, or null if that's no different; cur: a better answer to his current lineup if one turned up */
  function duel(job, first) {
    const { players, C, N = 10000, seed = 11, rival, slots, cand, locked, current } = job, sims = [simulate(players, C, N, seed), simulate(players, C, N, seed + 1000)], F = sims[1], cur = rival.current, same = (a, b) => a.length === b.length && a.every(i => b.includes(i));
    const chance = (a, b) => winp(sum(F, a, N), sum(F, b, N)), solve_ = (T, x) => solve({ ...job, sims, opponents: [T], ...x }), full = r => [...locked, ...r.best.ids];
    const reply = me => { if (!rival.cand.length && !rival.slots.length) return cur; const r = solve({ players, C, N, sims, slots: rival.slots, locked: rival.locked, cand: rival.cand, current: cur, opponents: [me] }), t = [...rival.locked, ...r.best.ids]; return chance(me, cur) - chance(me, t) < (cur.length >= t.length ? TOL : 0) ? cur : t; }; // his current lineup stands unless changing it is worth something
    /* No pair of lineups holds: each side's best answer keeps changing the other's. Then mine is the one with the best worst case, over every lineup he answers with.
       A higher average wins unless a lower one is worth TOL more. Whatever he'd answer to the pick joins his list and the pick is made again, until his answer is already on it. */
    const safest = (his, mine) => {
      const T_ = t => sims.map(X => sum(X, t, N)), D = sims[0], S = sum(D, locked, N), pool = mine.slice(), avg = ids => ids.reduce((a, i) => a + players[i].mean, 0), tg = [];
      const join = t => { const x = T_(t); tg.push(x); for (const ids of search(D, N, players, cand, slots, S, x[0]).top.slice(0, 60)) { const m = [...locked, ...ids]; if (!pool.some(y => same(m, y))) pool.push(m); } };
      his.forEach(join); const done = []; let me, t;
      for (let k = 0; k < 6; k++) {
        pool.forEach((m, i) => { done[i] ??= { m, a: avg(m), n: 0, p: 1, y: T_(m) }; const d = done[i]; for (; d.n < tg.length; d.n++) d.p = Math.min(d.p, (winp(d.y[0], tg[d.n][0]) + winp(d.y[1], tg[d.n][1])) / 2); });
        const top_ = Math.max(...done.map(d => d.p)); const near = done.filter(d => d.p > top_ - TOL), high = near.reduce((a, b) => b.a > a.a + 1e-9 ? b : a), now = near.find(d => same(d.m, current)); me = (now && high.a - now.a < NEAR ? now : high).m; t = reply(me); if (his.some(x => same(t, x))) break; his.push(t); join(t);
      }
      return { me, t };
    };
    let me = full(first), T = cur, loop = true; const mine = [me], his = [cur], has = (L, x) => L.some(y => same(x, y));
    // The lineup set now comes first: if it's still a best answer to his best answer to it, there's nothing to change. Without this, a second pair that holds just as well could be suggested in its place, and then the first one again
    if (current.length >= me.length) { const t = reply(current), m = full(solve_(t, { fa: [] })); if (same(m, current)) { me = current; T = t; loop = false; } else { if (!has(mine, current)) mine.push(current); if (!has(his, t)) his.push(t); } }
    for (let k = 0; loop && k < 6; k++) { const t = reply(me), m = full(solve_(t, { fa: [] })); if (!has(his, t)) his.push(t); T = t; if (same(m, me)) { loop = false; break; } me = m; if (has(mine, m)) break; mine.push(m); }
    if (loop) { const w = safest(his, mine); me = w.me; T = w.t; }
    if (chance(me, T) > chance(me, cur)) T = cur;
    const at_ = same(T, cur), r = loop ? solve_(T, { fix: me }) : at_ ? first : solve_(T), set = current.length > 0 && !same(current, me) ? reply(current) : T; let better = null; if ((loop || !at_) && r.best.p > first.best.p) better = solve_(cur, { also: [full(r)] });
    if (r.best.p > (better || first).best.p) return { best: { ids: cur, r: null }, now: null, cur: null };
    return { best: { ids: T, r: at_ && !loop ? null : r, loop }, now: same(set, T) ? null : { ids: set, r: same(set, cur) ? null : solve_(set, { fix: me }) }, cur: better };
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
  /* Seats a chosen set of players so the spots that can take the most positions go to whoever kicks off last: if someone is scratched late, more of the bench can replace him.
     players[i].ko: kickoff in ms (null: no game). cur: player -> the slot he is in now; between equal kickoffs whoever is in a flex spot stays, newcomers go next, then the lower average. An empty spot is the widest one possible. */
  function place(ids, slots, players, cur = {}) {
    const wide = s => (FLEX[s] || []).length, can = (i, s) => (FLEX[s] || []).includes(players[i].pos), KO = i => players[i].ko ?? -1, stay = i => !cur[i] ? 1.5 : wide(cur[i]);
    const fits = (L, S) => { const by = Array(S.length).fill(-1); const go = (i, seen_) => { for (let k = 0; k < S.length; k++) if (!seen_[k] && can(i, slots[S[k]])) { seen_[k] = 1; if (by[k] < 0 || go(by[k], seen_)) { by[k] = i; return true; } } return false; }; return L.length <= S.length && L.every(i => go(i, [])); };
    let S = slots.map((_, k) => k); if (!fits(ids, S)) return seat(ids, slots, players);
    while (S.length > ids.length) { const k = S.slice().sort((a, b) => wide(slots[b]) - wide(slots[a])).find(k => fits(ids, S.filter(x => x !== k))); S = S.filter(x => x !== k); }
    const at = Array(slots.length).fill(-1); let L = ids.slice().sort((a, b) => KO(b) - KO(a) || stay(b) - stay(a) || players[a].mean - players[b].mean);
    while (L.length) { const i = L.shift(), k = S.slice().sort((a, b) => wide(slots[b]) - wide(slots[a]) || (slots[b] === cur[i]) - (slots[a] === cur[i]) || a - b).find(k => can(i, slots[k]) && fits(L, S.filter(x => x !== k))); at[k] = i; S = S.filter(x => x !== k); }
    return at;
  }
  /* The order to show a lineup in: among spots with the same name, earliest kickoff first, then the higher average, then empty spots */
  function tidy(slots, at, players) {
    const out = at.slice(); for (const s of new Set(slots)) { const K = slots.map((x, k) => x === s ? k : -1).filter(k => k >= 0), V = K.map(k => at[k] ?? -1).sort((a, b) => (a < 0) - (b < 0) || (a < 0 ? 0 : (players[a].ko ?? Infinity) - (players[b].ko ?? Infinity) || players[b].mean - players[a].mean) || 0); K.forEach((k, j) => { out[k] = V[j]; }); }
    return out;
  }
  /* Who should change spots to get from the current slots to place()'s: [{id, from, to, swap}] for each move into a wider spot. swap: who takes his old one */
  function moves(at, slots, cur, players) {
    const wide = s => (FLEX[s] || []).length, now = {}; at.forEach((i, k) => { if (i >= 0) now[i] = slots[k]; }); const used = new Set();
    return Object.keys(now).map(Number).filter(i => cur[i] && wide(now[i]) > wide(cur[i])).map(i => { const L = Object.keys(now).map(Number).filter(j => j !== i && !used.has(j) && now[j] === cur[i] && cur[j] !== now[j]).sort((a, b) => (cur[b] === now[i]) - (cur[a] === now[i])), j = L[0] ?? null; if (j != null) used.add(j); return { id: i, from: cur[i], to: now[i], swap: j, later: j != null && (players[i].ko ?? -1) > (players[j].ko ?? -1) }; });
  }
  /* Highest-scoring legal lineup when every player is worth a fixed number. For a given split of the flex spots the top players
     at each position are always best, so checking every split is exact. val(i) is player i's points; returns the chosen ids. */
  function top(ids, slots, posOf, val) {
    const by = POS.map(p => ids.filter(i => posOf(i) === p).sort((a, b) => val(b) - val(a))); let best = null, bt = -Infinity;
    for (const c of mixes(slots)) { let t = 0, L = []; c.forEach((k, i) => { for (const id of by[i].slice(0, k)) { t += val(id); L.push(id); } }); if (t > bt) { bt = t; best = L; } }
    return best || [];
  }
  /* Lineup decisions, judged one kickoff window at a time with only what was known then.
     p: {id, pos, team, opp, slot, ko, mean, sd, played, pts, vw: [[time, mean, sd]..]}; mean and sd are the forecast locked at his own kickoff. */
  const H3 = 3 * 36e5, TOL = .002, NEAR = .5;                       // a game is over three hours after kickoff; win chances closer than this are a tie
  function seen(p, t) {
    if (p.ko == null) return { mean: 0, sd: 0 }; if (p.ko + H3 <= t) return { mean: p.pts, sd: 0, done: 1 }; if (p.ko - t < H3) return p.played ? p : { mean: 0, sd: 0 };
    let v = null; for (const x of p.vw || []) if (x[0] <= t) v = x; return v ? { mean: v[1], sd: v[2] } : p.played ? p : { mean: 0, sd: 0 };
  }
  const link = (a, b, C) => a.team && (a.team === b.team || a.team === b.opp) ? rho(a, b, C) : 0, opens = (p, W) => { let w = null; for (const t of W) if (t <= p.ko) w = t; return w; };
  /* Every lineup that can still be made (ways: open spots by position), with its win chance and average margin. lockd: ids already playing for me */
  function tries(ways, cand, start, lockd, g, st, P, C, cap) {
    const by = POS.map(p => cand.filter(i => P[i].pos === p).sort((a, b) => st(b).mean - st(a).mean)), M = ways.map(c => c.map((k, i) => Math.min(k, by[i].length))), comb = (n, k) => { let v = 1; for (let i = 0; i < k; i++) v = v * (n - i) / (i + 1); return v; }, size = () => M.reduce((a, c) => a + c.reduce((x, k, i) => x * comb(by[i].length, k), 1), 0);
    while (size() > cap || by.reduce((a, b) => a + b.length, 0) > 30) { let w = -1; by.forEach((b, i) => { if (b.some(x => !start.includes(x)) && (w < 0 || b.length > by[w].length)) w = i; }); if (w < 0) break; for (let k = by[w].length - 1; k >= 0; k--) if (!start.includes(by[w][k])) { by[w].splice(k, 1); break; } const lim = by[w].length; M.forEach(c => { c[w] = Math.min(c[w], lim); }); }
    const L = by.flat(), n = L.length, m = L.map(i => st(i).mean), sd = L.map(i => st(i).sd), base = [...lockd.map(i => [i, 1]), ...g.opp.map(i => [i, -1])]; let m0 = g.base ? -g.base[0] : 0, v0 = g.base ? g.base[1] : 0;
    base.forEach(([i, s], k) => { const a = st(i); m0 += s * a.mean; v0 += a.sd * a.sd; for (let j = 0; j < k; j++) { const [o, u] = base[j], b = st(o); if (a.sd && b.sd) v0 += 2 * s * u * a.sd * b.sd * link(P[i], P[o], C); } });
    const lin = L.map((i, k) => sd[k] * sd[k] + 2 * base.reduce((x, [o, u]) => x + (sd[k] && st(o).sd ? u * sd[k] * st(o).sd * link(P[i], P[o], C) : 0), 0)), cv = L.map((i, a) => L.map((o, b) => a === b || !sd[a] || !sd[b] ? 0 : 2 * sd[a] * sd[b] * link(P[i], P[o], C)));
    const off = []; { let o = 0; by.forEach(b => { off.push(o); o += b.length; }); } const masks = [], ps = [], av = [], pw = (a, v) => v > 1e-9 ? cdf(a / Math.sqrt(v)) : a > 0 ? 1 : a < 0 ? 0 : .5, pick = [], dup = new Set();
    const size_ = c => c.reduce((x, k) => x + k, 0), full = Math.max(0, ...M.map(size_));          // never leave a spot empty that somebody could fill
    for (const c of M) { const key = c.join(); if (size_(c) < full || dup.has(key)) continue; dup.add(key); const seq = []; c.forEach((k, i) => { for (let j = 0; j < k; j++) seq.push(i); });
      (function go(d, from, mask, a, v) { if (d === seq.length) { masks.push(mask); ps.push(pw(a, v)); av.push(a); return; } const q = seq[d], B = by[q], o = off[q]; let rem = 0; for (let e = d; e < seq.length && seq[e] === q; e++) rem++;
        for (let i = from; i <= B.length - rem; i++) { const x = o + i; let e = lin[x]; for (let j = 0; j < d; j++) e += cv[x][pick[j]]; pick[d] = x; go(d + 1, seq[d + 1] === q ? i + 1 : 0, mask | 1 << x, a + m[x], v + e); } })(0, 0, 0, m0, v0); }
    return { L, masks, ps, av };
  }
  /* g: {slots, starters (id or null per slot), opp: [ids], avail: time -> [ids], base: [mean, variance] when there is no opponent}; W: kickoff windows; P: id -> player */
  /* P[i].un: his forecast is a stand-in, because he sat out and none was saved. Until the news was out, starting him isn't judged and he is never the better choice */
  function decisions(g, W, P, C, cap = 40000) {
    const my = g.starters, bad = new Map(), used = new Map(), holes = my.filter(i => i == null).length; let hole = 0;
    for (const t of W) {
      const lockd = my.filter(i => i != null && P[i].ko != null && opens(P[i], W) < t), openSlots = g.slots.filter((s, k) => my[k] == null || !lockd.includes(my[k])), start = my.filter(i => i != null && !lockd.includes(i));
      let cand = [...new Set([...start, ...(g.avail[t] || [])])].filter(i => P[i] && (P[i].ko == null || opens(P[i], W) >= t)), S = new Map(), st = i => { if (!S.has(i)) S.set(i, seen(P[i], t)); return S.get(i); };
      const open_ = i => P[i].un && st(i).mean > 0; cand = cand.filter(i => start.includes(i) || st(i).mean > 0 && !open_(i)); const now = i => P[i].ko != null && opens(P[i], W) === t; if (!cand.some(now) || !openSlots.length) continue;
      const { L, masks, ps } = tries(mixes(openSlots), cand, start, lockd, g, st, P, C, cap);
      const bit = i => 1 << L.indexOf(i), K = L.filter(now).reduce((a, i) => a | bit(i), 0), D = start.filter(now).reduce((a, i) => a | bit(i), 0), cnt = x => { let k = 0; while (x) { x &= x - 1; k++; } return k; };
      const U = start.filter(i => L.includes(i) && open_(i)).reduce((a, i) => a | bit(i), 0), may = k => (masks[k] & U) === U; let top_ = -1; ps.forEach((p, k) => { if (p > top_ && may(k)) top_ = p; }); let O = 0, diff = 99, pO = -1; ps.forEach((p, k) => { if (p < top_ - TOL || !may(k)) return; const d = cnt((masks[k] ^ D) & K); if (d < diff || (d === diff && p > pO)) { diff = d; O = masks[k]; pO = p; } });
      if (!diff) continue; const ids = x => L.filter((_, k) => x >> k & 1), act = start.reduce((a, i) => a | bit(i), 0), extra = ids(D & ~O), miss = ids(O & K & ~D), later = ids(O & ~act & ~K), spot = ids(act & ~O & ~K), same = (a, L_) => L_.find(b => P[b].pos === P[a].pos), cut = (a, x) => a.splice(a.indexOf(x), 1), pairs = [];
      for (const s of extra.slice()) { const o = same(s, miss); if (o) { pairs.push([s, o]); cut(extra, s); cut(miss, o); } } while (extra.length && miss.length) pairs.push([extra.shift(), miss.shift()]);
      for (const s of extra) { const o = same(s, later) ?? later[0]; if (o != null) { pairs.push([s, o]); cut(later, o); } } for (const o of miss) { const s = same(o, spot) ?? spot[spot.length - 1]; pairs.push([s ?? null, o]); if (s != null) cut(spot, s); }
      for (const [s, o] of pairs) {
        const yes = s != null && now(s) ? bit(s) : 0, no = bit(o); let b = -1; masks.forEach((x, k) => { if ((x & yes) === yes && !(x & no) && may(k) && ps[k] > b) b = ps[k]; }); const loss = b < 0 ? top_ : top_ - b, key = s ?? 'hole' + hole; if (s == null && hole >= holes) continue;
        const r = { s, o, t, loss, sm: s == null ? 0 : st(s).mean, om: st(o).mean }, old = [bad.get(key), used.get(o)].filter(Boolean); if (old.some(x => x.loss >= loss)) continue;
        old.forEach(x => { bad.delete(x.key); used.delete(x.o); }); r.key = key; bad.set(key, r); used.set(o, r); if (s == null) hole++;
      }
    }
    return [...bad.values()].sort((a, b) => a.t - b.t || b.loss - a.loss);
  }
  /* The lineup someone would end up with by following the app all week: at each kickoff window the best lineup from what was known then, keeping whoever starts now.
     by 'ps' for the best win chance, 'av' for the highest average. g: {slots, ids: my roster, opp, base} */
  function follow(g, W, P, C, by = 'ps', cap = 40000) {
    const lockd = [], all = mixes(g.slots);
    for (const t of W) {
      const S = new Map(), st = i => { if (!S.has(i)) S.set(i, seen(P[i], t)); return S.get(i); }, cand = g.ids.filter(i => P[i] && P[i].pos && P[i].ko != null && opens(P[i], W) >= t && st(i).mean > 0), now = i => opens(P[i], W) === t; if (!cand.some(now)) continue;
      const have = POS.map(p => lockd.filter(i => P[i].pos === p).length), ways = all.map(c => c.map((k, i) => k - have[i])).filter(c => c.every(k => k >= 0)), r = tries(ways, cand, [], lockd, g, st, P, C, cap), v = r[by]; let b = 0; for (let k = 1; k < v.length; k++) if (v[k] > v[b]) b = k;
      r.L.forEach((i, k) => { if (r.masks[b] >> k & 1 && now(i)) lockd.push(i); });
    }
    if (lockd.length === g.slots.length || !g.val) return lockd; const mine = new Set(lockd), L = top(g.ids.filter(i => P[i] && P[i].pos), g.slots, i => P[i].pos, i => mine.has(i) ? 1e4 : g.val[i] || 0); // nobody we forecast fits: use the other source's pick
    return lockd.every(i => L.includes(i)) ? L : lockd;
  }
  /* Two-sided p value of a t statistic with d degrees of freedom (Abramowitz and Stegun 26.7.3 and 26.7.4, exact for whole d) */
  function pval(t, d) {
    if (!isFinite(t)) return 0; const a = Math.atan(Math.abs(t) / Math.sqrt(d)), c = Math.cos(a) ** 2; let x = d % 2 ? Math.cos(a) : 1, s = d === 1 ? 0 : x; for (let k = d % 2 ? 3 : 2; k <= d - 2; k += 2) { x *= c * (k - 1) / k; s += x; }
    return Math.min(1, Math.max(0, 1 - (d % 2 ? 2 / Math.PI * (a + Math.sin(a) * s) : Math.sin(a) * s)));
  }
  /* Average of L = [[week, value]..] with its 95% range and the p value against no difference. Teams in the same week share players, so a week is one observation, weighted by its number of games */
  function weekly(L) {
    const by = new Map(); for (const [w, v] of L) { const g = by.get(w) || [0, 0]; g[0] += v; g[1]++; by.set(w, g); } const W = [...by.values()], n = W.length, N = L.length, m = L.reduce((s, x) => s + x[1], 0) / (N || 1), wk = W.map(g => g[0] / g[1]); if (n < 3) return { m, lo: null, hi: null, p: null, wk };
    const T = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.16, 2.145, 2.131, 2.12, 2.11], d = n - 1, se = Math.sqrt(W.reduce((s, g) => s + (g[0] - m * g[1]) ** 2, 0) * n / d) / N, e = (T[d - 1] || 1.96 + 2.372 / d + 2.8 / d / d) * se; return { m, lo: m - e, hi: m + e, p: m === 0 ? 1 : pval(m / se, d), wk };
  }
  const season = job => job.games.map(g => decisions(g, job.windows[g.w], job.players[g.w], job.C));
  const api = { rng, inGame, opens, season, decisions, follow, weekly, pval, seen, top, rho, simulate, search, solve, duel, seat, place, tidy, moves, explain, winp, sum, draw, cdf, FLEX, POS };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.Engine = api;
})(typeof self !== 'undefined' ? self : this);
