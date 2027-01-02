/* Trades, valued in expected wins. Runs in the worker and in Node for the tests.
   Every player gets a season's worth of possible futures: a true level that drifts away from the forecast, a chance of being active each week, and the spread of one game's score around his level.
   Lineup totals are close to normal, so win chances use a formula; tests/engine.test.js checks it against drawing every player from a gamma.
   Each team starts its best available lineup every week, going by what a manager would know by then. A trade is worth the change in expected wins over the games left.
   The constants were measured on 2017-2026 play: see research/trades.md */
(function (root) {
  'use strict';
  const E = typeof module !== 'undefined' && module.exports ? require('./engine.js') : root.Engine, POS = ['QB', 'RB', 'WR', 'TE'], PI = { QB: 0, RB: 1, WR: 2, TE: 3 };
  const DRIFT = { QB: [4.5, .67], RB: [7.4, .46], WR: [4.4, .55], TE: [3.4, .3] };      // variance of true level around the forecast: now, and added per week
  const SPREAD = { QB: [32, 1.2], RB: [1, 4.1], WR: [-4, 5], TE: [-7.5, 5] };           // variance of one game's score: a + b x level
  const FIRST = [.94, .38, .29, .26, .16], STAY = .915, BACK = [.3, .27, .27, .25, .15]; // active next game by games missed; active again after playing; back after sitting
  const STACK = { WR: .27, TE: .25, RB: .05 }, KDV = 24, TAKE = { FLEX: [1, 2, 3], SUPER_FLEX: [0, 1, 2, 3], REC_FLEX: [2, 3], WRRB_FLEX: [1, 2] }, WIDE = ['WRRB_FLEX', 'REC_FLEX', 'FLEX', 'SUPER_FLEX'];
  const spread = (pos, m) => Math.max(SPREAD[pos][0] + SPREAD[pos][1] * m, 9);
  function shape(slots) { const base = [0, 0, 0, 0]; let kd = 0; const flex = []; for (const s of slots) if (s in PI) base[PI[s]]++; else if (TAKE[s]) flex.push(s); else kd++; flex.sort((a, b) => WIDE.indexOf(a) - WIDE.indexOf(b)); return { base, flex: flex.map(s => TAKE[s]), kd }; }
  const inv = p => { // normal quantile (Acklam)
    const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239], b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572], c = [-.007784894002430293, -.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783], d = [.007784695709041462, .3224671290700398, 2.445134137142996, 3.754408661907416];
    if (p < .02425) { const q = Math.sqrt(-2 * Math.log(p)); return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1); } if (p > .97575) return -inv(1 - p);
    const q = p - .5, r = q * q; return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
  };
  /* job: { weeks: [..], slots, players: [{ pos, team, m, gone, out, now }], teams: [[player index..]..], opp: [week][team] -> team or -1, plays: team -> week -> true, rep: { QB: .. } }
     repw: the free agent who fills an empty spot, week by week ([{ QB: .. }, ..]), since byes and matchups change who that is. rep is the average, and is used alone when repw is missing
     mx: team -> week -> [QB, RB, WR, TE], how that week's opponent changes a forecast, in percent (100 = no change). lg: standings and playoff rules, for season()
     m: forecast points per game; gone: team games missed in a row; out: ruled out for the first week; now: this week's own forecast { m, v } */
  const NQ = {};
  function world(job, S, seed = 11) {
    const W = job.weeks.length, N = job.players.length, n = W * S, w_ = { job, S, W, sh: shape(job.slots), act: [], mu: [], bel: [] }, T = NQ[S] ||= Float64Array.from({ length: S }, (_, i) => inv((i + .5) / S)), deal = (r, d) => { d.set(T); for (let i = S - 1; i > 0; i--) { const j = r() * (i + 1) | 0, t = d[i]; d[i] = d[j]; d[j] = t; } return d; }, u = new Float64Array(S), z = new Float64Array(S), on = new Uint8Array(S);
    for (let i = 0; i < N; i++) { const p = job.players[i], act = new Uint8Array(n), mu = new Float32Array(n), bel = new Float32Array(n); w_.act.push(act); w_.mu.push(mu); w_.bel.push(bel); if (!(p.pos in PI)) continue;
      const r = E.rng(E.hash((p.id ?? '#' + i) + '/' + seed)), [a, b] = DRIFT[p.pos], g = Math.min(p.gone || 0, 4), sv = spread(p.pos, p.m), ra = Math.sqrt(a), rb = Math.sqrt(b); deal(r, z); on.fill(0); for (let s = 0; s < S; s++) z[s] *= ra; // his own stream of luck, by ID, so his futures are the same in every league
      let games = 0; for (let w = 0; w < W; w++) { const wk = job.weeks[w], plays = !!(job.plays[p.team] || {})[wk], fx = ((job.mx || {})[p.team]?.[wk]?.[PI[p.pos]] ?? 100) / 100, t2 = a + b * w, sig2 = Math.log(1 + t2 / Math.max(p.m * p.m, 1)), sc = Math.sqrt(sig2 / t2), k = games, lam = k * t2 / (k * t2 + sv), top = Math.max(p.m, .5) * Math.exp(-sig2 / 2), now = !w && p.now; if (w) deal(r, u);
        for (let s = 0; s < S; s++) { if (w) z[s] += rb * u[s]; const j = w * S + s; if (plays) { const c = !games ? (p.out ? 0 : p.sure ?? FIRST[g]) : on[s] ? STAY : BACK[p.out && g < 4 ? 3 : g]; act[j] = on[s] = r() < c ? 1 : 0; } else r();
          if (now) { mu[j] = bel[j] = p.now.m; continue; } const m = top * Math.exp(sc * z[s]); bel[j] = (p.m + lam * (m - p.m)) * fx; mu[j] = m * fx; } if (plays) games++; } }
    w_.line = job.teams.map(t => lineup(w_, t)); w_.avg = Array.from({ length: W }, (_, w) => { let m = 0, v = 0, q = 0, c = 0; for (const l of w_.line) for (let s = 0; s < S; s++) { const j = w * S + s; m += l.mu[j]; q += l.mu[j] ** 2; v += l.v[j]; c++; } m /= c; return [m, v / c + Math.max(q / c - m * m, 0)]; }); return w_;
  }
  /* Average and variance of a roster's best lineup in every week of every future. Free agents at replacement level fill any hole. */
  function lineup(w_, roster, used = null) {
    const { S, W, sh, act, mu, bel, job } = w_, n = W * S, M = new Float32Array(n), V = new Float32Array(n), R = [[], [], [], []], P = job.players; for (const i of roster) if (P[i].pos in PI) R[PI[P[i].pos]].push(i);
    const L = R.map(x => new Int32Array(x.length + 1)), len = [0, 0, 0, 0], at = [0, 0, 0, 0], RW = job.weeks.map((_, w) => POS.map(p => job.repw?.[w]?.[p] ?? job.rep[p])), VW = RW.map(r => r.map((x, k) => spread(POS[k], x))), qs = new Int32Array(4), cs = new Int32Array(16);
    for (let j = 0; j < n; j++) { let m = sh.kd * 8, v = sh.kd * KDV, nq = 0, nc = 0; const rep = RW[(j / S) | 0], rv = VW[(j / S) | 0];
      for (let k = 0; k < 4; k++) { let c = 0; const l = L[k], x = R[k]; for (let a = 0; a < x.length; a++) { const i = x[a]; if (!act[i][j]) continue; const b = bel[i][j]; if (b <= rep[k]) continue; let e = c++; while (e > 0 && bel[l[e - 1]][j] < b) { l[e] = l[e - 1]; e--; } l[e] = i; } len[k] = c; at[k] = 0; }
      const put = k => { if (at[k] < len[k]) { const i = L[k][at[k]++], x = mu[i][j]; m += x; v += spread(POS[k], x); if (k === 0) qs[nq++] = i; else cs[nc++] = i; if (used) used[i][j] = 1; } else { m += rep[k]; v += rv[k]; } };
      for (let k = 0; k < 4; k++) for (let a = 0; a < sh.base[k]; a++) put(k);
      for (const T of sh.flex) { let b = -1, bv = -1; for (const k of T) { const x = at[k] < len[k] ? bel[L[k][at[k]]][j] : rep[k]; if (x > bv) { bv = x; b = k; } } put(b); }
      for (let a = 0; a < nq; a++) for (let c = 0; c < nc; c++) { const x = P[qs[a]], y = P[cs[c]]; if (x.team === y.team) v += 2 * STACK[y.pos] * Math.sqrt(spread('QB', mu[qs[a]][j]) * spread(y.pos, mu[cs[c]][j])); }
      M[j] = m; V[j] = v; } return { mu: M, v: V };
  }
  /* A roster solved once, ready for players to be added. For every future it keeps the best few at each position in order, and thr: how good a newcomer has to look at each position to get into the lineup. Below that, nothing changes,
     and that's most futures for most players, so adding someone costs a small part of solving the roster again. */
  const SPARE = 3; // kept beyond the starters, so that up to three players can be taken away without going back to the whole roster
  function prep(w_, roster) {
    const { S, W, sh, act, bel, job } = w_, n = W * S, P = job.players, cap = [0, 1, 2, 3].map(k => sh.base[k] + sh.flex.filter(T => T.includes(k)).length), R = [[], [], [], []]; for (const i of roster) if (P[i].pos in PI) R[PI[P[i].pos]].push(i);
    w_.rw ||= job.weeks.map((_, w) => POS.map(p => job.repw?.[w]?.[p] ?? job.rep[p])); w_.fill ||= filler(w_); w_.tl ||= [0, 1, 2, 3].map(() => new Int32Array(24));
    const o = { cap, wide: cap.map(c => c + SPARE), top: cap.map(c => new Int16Array(n * (c + SPARE)).fill(-1)), thr: cap.map(() => new Float32Array(n)), out: cap.map(() => new Int16Array(n)), mu: new Float32Array(n), v: new Float32Array(n), nq: cap[0], qb: new Int16Array(n * cap[0]).fill(-1) }, l = cap.map(c => new Int32Array(c + SPARE + 1)), len = [0, 0, 0, 0];
    for (let j = 0; j < n; j++) { const rep = w_.rw[(j / S) | 0];
      for (let k = 0; k < 4; k++) { let c = 0; const x = R[k], L = l[k], C = o.wide[k]; for (let a = 0; a < x.length; a++) { const i = x[a]; if (!act[i][j]) continue; const b = bel[i][j]; if (b <= rep[k] || c === C && b <= bel[L[C - 1]][j]) continue; let e = c < C ? c++ : C - 1; while (e > 0 && bel[L[e - 1]][j] < b) { L[e] = L[e - 1]; e--; } L[e] = i; } len[k] = c; }
      settle(w_, o, j, l, len); } return o;
  }
  const c0 = [0, 0, 0, 0], c1 = [0, 0, 0, 0];
  function settle(w_, o, j, l, len) { // one future: the lineup, and for each position the man a newcomer would replace
    const { S, sh, bel } = w_, rep = w_.rw[(j / S) | 0], { cap, nq } = o, F = w_.fill, at = (k, a) => a < len[k] ? bel[l[k][a]][j] : rep[k], count = (c, x) => { for (let k = 0; k < 4; k++) c[k] = sh.base[k]; for (const T of sh.flex) { let b = -1, bv = -1; for (const k of T) { const v = k === x ? c[k] ? at(k, c[k] - 1) : Infinity : at(k, c[k]); if (v > bv) { bv = v; b = k; } } c[b]++; } };
    for (let k = 0; k < 4; k++) { const C = o.wide[k], t = o.top[k], L = l[k]; for (let a = 0; a < C; a++) t[j * C + a] = a < len[k] ? L[a] : -1; }
    count(c0, -1); for (let k = 0; k < 4; k++) { if (!cap[k]) { o.thr[k][j] = Infinity; continue; } count(c1, k); let d = k; for (let p = 0; p < 4; p++) if (c1[p] < c0[p]) d = p; o.thr[k][j] = c0[d] ? at(d, c0[d] - 1) : rep[k]; o.out[k][j] = c0[d] && c0[d] - 1 < len[d] ? l[d][c0[d] - 1] : -1 - d; }
    for (let a = 0; a < nq; a++) o.qb[j * nq + a] = a < c0[0] && a < len[0] ? l[0][a] : -1; F(j, l, len); o.mu[j] = F.m; o.v[j] = F.v;
  }
  /* A prepared roster with up to three players taken away */
  function less(w_, o, gone) {
    const { S, W, job } = w_, n = W * S, G = gone.filter(i => job.players[i].pos in PI), K = [0, 1, 2, 3].filter(k => G.some(i => PI[job.players[i].pos] === k)), l = w_.tl, len = [0, 0, 0, 0], q = { cap: o.cap, wide: o.wide, top: o.top.map(x => x.slice()), thr: o.thr.map(x => x.slice()), out: o.out.map(x => x.slice()), mu: o.mu.slice(), v: o.v.slice(), nq: o.nq, qb: o.qb.slice() }; if (!G.length) return q;
    for (let j = 0; j < n; j++) { let has = false; for (const k of K) { const C = o.wide[k], t = o.top[k]; for (let a = j * C; a < j * C + C && t[a] >= 0; a++) if (G.includes(t[a])) { has = true; break; } if (has) break; } if (!has) continue;
      for (let k = 0; k < 4; k++) { const C = o.wide[k], t = o.top[k], L = l[k]; let c = 0; for (let a = j * C; a < j * C + C && t[a] >= 0; a++) if (!G.includes(t[a])) L[c++] = t[a]; len[k] = c; } settle(w_, q, j, l, len); } return q;
  }
  /* The best lineup's average and variance in one future, from each position's players in order */
  function filler(w_) {
    const { S, sh, mu, bel, job } = w_, P = job.players, RW = w_.rw, VW = RW.map(r => r.map((x, k) => spread(POS[k], x))), at = [0, 0, 0, 0], qs = new Int32Array(4), cs = new Int32Array(16);
    const F = (j, L, len) => { let m = sh.kd * 8, v = sh.kd * KDV, nq = 0, nc = 0; const w = (j / S) | 0, rep = RW[w], rv = VW[w]; at[0] = at[1] = at[2] = at[3] = 0;
      const put = k => { if (at[k] < len[k]) { const i = L[k][at[k]++], x = mu[i][j]; m += x; v += spread(POS[k], x); if (k === 0) qs[nq++] = i; else cs[nc++] = i; } else { m += rep[k]; v += rv[k]; } };
      for (let k = 0; k < 4; k++) for (let a = 0; a < sh.base[k]; a++) put(k);
      for (const T of sh.flex) { let b = -1, bv = -1; for (const k of T) { const x = at[k] < len[k] ? bel[L[k][at[k]]][j] : rep[k]; if (x > bv) { bv = x; b = k; } } put(b); }
      for (let a = 0; a < nq; a++) for (let c = 0; c < nc; c++) { const x = P[qs[a]], y = P[cs[c]]; if (x.team === y.team) v += 2 * STACK[y.pos] * Math.sqrt(spread('QB', mu[qs[a]][j]) * spread(y.pos, mu[cs[c]][j])); }
      F.m = m; F.v = v; }; return F;
  }
  /* A prepared roster with players added: hit(future, average, variance) is called for each future that changes */
  function join(w_, o, adds, hit) {
    const { S, W, act, bel, job } = w_, n = W * S, X = adds.filter(i => job.players[i].pos in PI).map(i => [i, PI[job.players[i].pos]]), l = w_.tl ||= [0, 1, 2, 3].map(() => new Int32Array(24)), len = [0, 0, 0, 0], F = w_.fill; if (!X.length) return;
    const P = job.players, RW = w_.rw, { mu } = w_, { nq, qb } = o, tie = (c, k, q, j) => 2 * STACK[POS[k]] * Math.sqrt(spread('QB', mu[q][j]) * spread(POS[k], mu[c][j]));
    for (let j = 0; j < n; j++) { let on = 0, i = 0, k = 0; for (let a = 0; a < X.length; a++) { const y = X[a][0]; if (act[y][j] && bel[y][j] > o.thr[X[a][1]][j]) { on++; i = y; k = X[a][1]; } } if (!on) continue;
      if (on === 1 && k) { // one newcomer for one man, no quarterback involved: change the average, the variance and the links to the quarterbacks
        const d = o.out[k][j]; if (d < 0 ? d < -1 : P[d].pos !== 'QB') { const x = mu[i][j], z = d < 0 ? -1 - d : PI[P[d].pos], y = d < 0 ? RW[(j / S) | 0][z] : mu[d][j]; let v = o.v[j] + spread(POS[k], x) - spread(POS[z], y); for (let a = j * nq; a < j * nq + nq && qb[a] >= 0; a++) { const g = qb[a]; if (P[g].team === P[i].team) v += tie(i, k, g, j); if (d >= 0 && P[g].team === P[d].team) v -= tie(d, z, g, j); } hit(j, o.mu[j] + x - y, v); continue; } }
      for (let k = 0; k < 4; k++) { const C = o.wide[k], t = o.top[k], L = l[k]; let c = 0; for (let a = j * C; a < j * C + C && t[a] >= 0; a++) L[c++] = t[a]; len[k] = c; }
      for (const [i, k] of X) { const b = bel[i][j]; if (!act[i][j] || b <= o.thr[k][j]) continue; const L = l[k]; let e = len[k]++; while (e > 0 && bel[L[e - 1]][j] < b) { L[e] = L[e - 1]; e--; } L[e] = i; }
      F(j, l, len); hit(j, F.m, F.v); }
  }
  /* The other way round: expected wins without one of the prepared players. Only the futures where he'd start change. */
  function minus(w_, t, o, i) {
    const base = wins(w_, t, o), { S, W, bel, job, line, avg } = w_, n = W * S, k = PI[job.players[i].pos], l = w_.tl ||= [0, 1, 2, 3].map(() => new Int32Array(24)), len = [0, 0, 0, 0], F = w_.fill, C0 = o.wide[k], T0 = o.top[k]; let x = 0; if (k === undefined) return base;
    for (let j = 0; j < n; j++) { let has = false; for (let a = j * C0; a < j * C0 + C0 - SPARE; a++) if (T0[a] === i) { has = true; break; } if (!has) continue; const w = (j / S) | 0, b = job.opp[w][t]; if (b === -2) continue;
      for (let q = 0; q < 4; q++) { const C = o.wide[q], y = o.top[q], L = l[q]; let c = 0; for (let a = j * C; a < j * C + C && y[a] >= 0; a++) if (y[a] !== i) L[c++] = y[a]; len[q] = c; } F(j, l, len); const lb = b >= 0 ? line[b] : null; x += E.cdf(lb ? (F.m - lb.mu[j]) / Math.sqrt(F.v + lb.v[j]) : (F.m - avg[w][0]) / Math.sqrt(F.v + avg[w][1])) - o.p[j]; }
    return base + x / S;
  }
  /* Team t's expected wins with a prepared roster, kept future by future so that only the changed ones are worked out again */
  function wins(w_, t, o) {
    if (o.p && o.of === t) return o.wins; const { S, W, job, line, avg } = w_, p = new Float64Array(W * S); let x = 0; for (let w = 0; w < W; w++) { const b = job.opp[w][t]; if (b === -2) continue; const lb = b >= 0 ? line[b] : null; for (let s = 0; s < S; s++) { const j = w * S + s; x += p[j] = E.cdf(lb ? (o.mu[j] - lb.mu[j]) / Math.sqrt(o.v[j] + lb.v[j]) : (o.mu[j] - avg[w][0]) / Math.sqrt(o.v[j] + avg[w][1])); } } o.p = p; o.of = t; return o.wins = x / S;
  }
  function plus(w_, t, o, adds) { // expected wins with players added
    const base = wins(w_, t, o), { S, job, line, avg } = w_; let x = 0; join(w_, o, adds, (j, m, v) => { const w = (j / S) | 0, b = job.opp[w][t]; if (b === -2) return; const lb = b >= 0 ? line[b] : null; x += E.cdf(lb ? (m - lb.mu[j]) / Math.sqrt(v + lb.v[j]) : (m - avg[w][0]) / Math.sqrt(v + avg[w][1])) - o.p[j]; }); return base + x / S;
  }
  const ready = (w_, key, roster) => { const M = w_.pre ||= new Map(); let o = M.get(key); if (!o) M.set(key, o = prep(w_, roster())); return o; };
  const added = (w_, o, adds) => { const mu = o.mu.slice(), v = o.v.slice(); join(w_, o, adds, (j, m, x) => { mu[j] = m; v[j] = x; }); return { mu, v }; };
  /* Win chance for team a's lineup in each week. swap: lineups that replace a team's own (both sides of a trade) */
  function odds(w_, a, la, swap = null, each = null) {
    const { S, W, job, line, avg } = w_, out = new Float64Array(W); for (let w = 0; w < W; w++) { const o = job.opp[w][a]; if (o === -2) { out[w] = NaN; continue; } const lb = o >= 0 ? swap && swap[o] || line[o] : null; let t = 0; for (let s = 0; s < S; s++) { const j = w * S + s, d = lb ? (la.mu[j] - lb.mu[j]) / Math.sqrt(la.v[j] + lb.v[j]) : (la.mu[j] - avg[w][0]) / Math.sqrt(la.v[j] + avg[w][1]), p = E.cdf(d); t += p; if (each) each[s] += p; } out[w] = t / S; } return out;
  }
  /* The rest of the season, week by week, with real standings, tie-breaks and the league's own bracket: each team's chance to make the playoffs and to win the title.
     Every future is played out several times with fresh weekly luck. sets: [null for the rosters as they are, or lineups that replace a team's own]; all of them see the same luck, so small changes show up clearly.
     job.lg: { n: playoff teams, rounds: [[weeks]..], reseed, div: [division per team] or null, tie: 'pf' | 'h2h' | 'div', median: true if beating the median is a second win, start: first playoff week,
       rec: [[wins (ties count half), points for, points against]..], vs: [[wins against each team]..], met: [[games]..], done: { week: [scores] } for weeks already played,
       open: { week, opp, mu, v } for the week under way, tree: the real bracket once it's set } */
  /* o: { me, week, add }: my result in that week is forced (add: wins, 0 to 2 with a median game), so the value of winning it can be read off. Also returns my chances of 1st, 2nd and 3rd (place), and need: the week total that would
     leave me with the most regular-season points, one per future */
  const ladder = B => { let L = [1]; while (L.length < B) { const k = L.length * 2 + 1; L = L.flatMap(x => [x, k - x]); } return L; };
  function season(w_, sets, runs = 20000, seed = 29, o = null) {
    const { S, W, job, line } = w_, L = job.lg, T = job.teams.length, r = E.rng(seed), K = Math.max(1, Math.round(runs / S)), N = Math.min(L.n, T), at = new Map(job.weeks.map((w, k) => [w, k])), wks = [...(L.open ? [L.open.week] : []), ...job.weeks].sort((a, b) => a - b), reg = wks.filter(w => w < L.start), post = wks.filter(w => w >= L.start), res = sets.map(() => ({ in: new Float64Array(T), title: new Float64Array(T), bye: new Float64Array(T), seed: new Float64Array(T), wins: new Float64Array(T), place: [0, 0, 0], need: [] })), z = new Map(wks.map(w => [w, new Float64Array(T)])), lines = sets.map(x => line.map((l, t) => x?.[t] || l)), luck = new Float64Array(T);
    const G_ = NQ.g ||= Float64Array.from({ length: 65536 }, (_, i) => inv((i + .5) / 65536)), g = () => G_[r() * 65536 | 0];
    let B = 2; while (B < N) B *= 2; const slot = ladder(B), score = (l, t, w, s) => { if (L.open && L.open.week === w) return L.open.mu[t] + Math.sqrt(L.open.v[t]) * z.get(w)[t]; const k = at.get(w); if (k === undefined) return L.done?.[w]?.[t] ?? 0; const j = k * S + s; return l[t].mu[j] + Math.sqrt(l[t].v[j]) * z.get(w)[t]; };
    const win = new Float64Array(T), pf = new Float64Array(T), pa = new Float64Array(T), x = new Float64Array(T), H = L.vs && L.tie !== 'pf' ? L.vs.map(a => a.slice()) : null, all = [...Array(T).keys()];
    for (let q = 0; q < K; q++) for (let s = 0; s < S; s++) { for (const a of z.values()) for (let t = 0; t < T; t++) a[t] = g(); for (let t = 0; t < T; t++) luck[t] = r();
      for (let c = 0; c < sets.length; c++) { const l = lines[c], R = res[c]; for (let t = 0; t < T; t++) { win[t] = L.rec[t][0]; pf[t] = L.rec[t][1]; pa[t] = L.rec[t][2]; if (H) for (let o = 0; o < T; o++) H[t][o] = L.vs[t][o]; }
        let mine = null; for (const w of reg) { const O = L.open?.week === w ? L.open.opp : job.opp[at.get(w)]; for (let t = 0; t < T; t++) { x[t] = score(l, t, w, s); pf[t] += x[t]; } const f = o && o.week === w; if (f) mine = x[o.me];
          for (let t = 0; t < T; t++) { const b = O[t]; if (b >= 0) { const d = f && (t === o.me || b === o.me) ? +((o.add > 0) === (t === o.me)) : x[t] > x[b] ? 1 : x[t] === x[b] ? .5 : 0; win[t] += d; pa[t] += x[b]; if (H) H[t][b] += d; } } if (L.median) { const y = Array.from(x).sort((a, b) => b - a), m = (y[(T >> 1) - 1] + y[T >> 1]) / 2; for (let t = 0; t < T; t++) win[t] += (f && t === o.me ? o.add > 1 : x[t] > m) ? 1 : 0; } }
        if (mine != null) { let b = -Infinity; for (let t = 0; t < T; t++) if (t !== o.me && pf[t] > b) b = pf[t]; R.need.push(b - pf[o.me] + mine); }
        const cmp = (a, b) => win[b] - win[a] || pf[b] - pf[a] || pa[b] - pa[a] || luck[b] - luck[a]; let seeds;
        if (L.tree) seeds = L.tree.seeds; else {
          const sort = I => { I = I.slice().sort(cmp); if (!H) return I; const out = []; for (let i = 0; i < I.length;) { let j = i; while (j < I.length && Math.abs(win[I[j]] - win[I[i]]) < 1e-9) j++; const G = I.slice(i, j); if (G.length > 1) { const v = new Map(G.map(t => { let a = 0, n = 0; for (let o = 0; o < T; o++) if (o !== t && (L.tie === 'div' ? L.div && L.div[o] === L.div[t] : G.includes(o))) { a += H[t][o]; n += L.met[t][o]; } return [t, n ? a / n : .5]; })); G.sort((a, b) => v.get(b) - v.get(a) || cmp(a, b)); } out.push(...G); i = j; } return out; };
          seeds = sort(all); if (L.div) { const top = [], seen = new Set(); for (const t of seeds) if (!seen.has(L.div[t])) { seen.add(L.div[t]); top.push(t); } seeds = [...top, ...seeds.filter(t => !top.includes(t))]; } }
        for (let t = 0; t < T; t++) { R.wins[t] += win[t]; R.seed[seeds[t]] += t + 1; } const inn = seeds.slice(0, N); for (const t of inn) R.in[t]++; for (let k = 0; k < B - N; k++) R.bye[seeds[k]]++;
        const total = (t, ws) => { let v = 0; for (const w of ws) v += score(l, t, w, s); return v; }, rank = new Map(seeds.map((t, k) => [t, k])), beat = (a, b, ws) => { if (a == null) return b; if (b == null) return a; if (o && (a === o.me || b === o.me) && ws.includes(o.week)) return (o.add > 0) === (a === o.me) ? a : b; const u = total(a, ws), v = total(b, ws); return u > v || u === v && rank.get(a) < rank.get(b) ? a : b; };
        if (L.tree) { const M = new Map(); let ch = null; for (const m of L.tree.games) { const side = (t, f) => t != null ? t : f && M.has(f[1]) ? M.get(f[1])[f[0]] : null, a = side(m.a, m.af), b = side(m.b, m.bf), w = m.won ?? beat(a, b, L.rounds[m.r - 1] || []); M.set(m.m, { w, l: w === a ? b : a }); if (m.last) { ch = w; if (o) { if (w === o.me) R.place[0]++; else if (o.me === (w === a ? b : a)) R.place[1]++; } } } const h = o && L.tree.third; if (h) { const side = (t, f) => t != null ? t : f && M.has(f[1]) ? M.get(f[1])[f[0]] : null; if ((h.won ?? beat(side(h.a, h.af), side(h.b, h.bf), L.rounds[h.r - 1] || [])) === o.me) R.place[2]++; } if (ch != null) R.title[ch]++; continue; }
        let A = slot.map(k => k <= N ? inn[k - 1] : null), semi = []; for (const ws of L.rounds) { if (L.reseed && ws !== L.rounds[0]) { const y = A.filter(t => t != null).sort((a, b) => rank.get(a) - rank.get(b)); A = []; for (let i = 0; i < y.length / 2; i++) A.push(y[i], y[y.length - 1 - i]); } const n = []; for (let i = 0; i < A.length; i += 2) n.push(beat(A[i], A[i + 1], ws)); if (o) { const out = n.map((w, i) => w === A[2 * i] ? A[2 * i + 1] : A[2 * i]); if (n.length === 2) semi = out; if (n.length === 1) { if (n[0] === o.me) R.place[0]++; else if (out[0] === o.me) R.place[1]++; if (semi.length && beat(semi[0], semi[1], ws) === o.me) R.place[2]++; } } A = n; } R.title[A[0]]++; } }
    const n = K * S; return res.map(o => ({ in: Array.from(o.in, v => v / n), title: Array.from(o.title, v => v / n), bye: Array.from(o.bye, v => v / n), seed: Array.from(o.seed, v => v / n), wins: Array.from(o.wins, v => v / n), place: o.place.map(v => v / n), need: o.need }));
  }
  const sum = x => { let t = 0; for (const v of x) if (v === v) t += v; return t; }, vor = (job, i) => { const p = job.players[i]; return p.pos in PI ? p.m * (p.gone >= 3 ? .6 : 1) - job.rep[p.pos] : 0; };
  function rosters(job, a, b, give, get) { // after the trade; whoever ends up with extra players drops his least useful ones
    const mk = (t, out, inn) => { const r = job.teams[t].filter(i => !out.includes(i)), cut = [], over = inn.length - out.length; if (over > 0) { const c = r.filter(i => job.players[i].pos in PI && !job.players[i].ir).sort((x, y) => vor(job, x) - vor(job, y)); for (const i of c.slice(0, over)) { cut.push(i); r.splice(r.indexOf(i), 1); } } return [r.concat(inn), cut]; }; return [mk(a, give, get), mk(b, get, give)];
  }
  function gains(w_, a, b, give, get, floor = -9) { // quick version for the finder: [change for a, change for b]
    const job = w_.job, all = t => ready(w_, 'all' + t, () => job.teams[t]), base = t => wins(w_, t, all(t)), side = (t, out, inn) => { const M = w_.cut ||= new Map(), over = Math.max(0, inn.length - out.length), k = t + '|' + out + '|' + over; let o = M.get(k); if (!o) { const keep = new Set(rosters(job, t, t, out, inn)[0][0]); M.set(k, o = less(w_, all(t), job.teams[t].filter(i => !keep.has(i)))); } return o; }, A = side(a, give, get), meet = job.opp.some(o => o[a] === b);
    if (!meet) { const x = plus(w_, a, A, get) - base(a); return x < floor ? [x, -9] : [x, plus(w_, b, side(b, get, give), give) - base(b)]; }
    // they still meet: the other side's new lineup counts in those weeks only, so a deal that's clearly bad without it can be dropped here
    if (floor > -9) { const x = plus(w_, a, A, get) - base(a); if (x < floor - .04) return [x, -9]; const y = plus(w_, b, side(b, get, give), give) - base(b); if (y < floor - .04) return [x, y]; }
    const la = added(w_, A, get), lb = added(w_, side(b, get, give), give), sw = { [a]: la, [b]: lb }; return [sum(odds(w_, a, la, sw)) - base(a), sum(odds(w_, b, lb, sw)) - base(b)];
  }
  function analyze(job, a, b, give, get, S = 800, extra = 0) { // extra: wins from the week already under way, for a claim
    const w_ = world(job, S), W = w_.W, solo = b == null, [[ra, ca], [rb, cb]] = solo ? [[job.teams[a].filter(i => !give.includes(i)).concat(get), []], [[], []]] : rosters(job, a, b, give, get), U0 = {}, U1 = {}, moved = [...give, ...get], n = W * S, blank = o => { for (const i of [...ra, ...rb, ...job.teams[a], ...(solo ? [] : job.teams[b])]) o[i] ||= new Uint8Array(n); return o; }; blank(U0); blank(U1);
    lineup(w_, job.teams[a], U0); if (!solo) lineup(w_, job.teams[b], U0); const la = lineup(w_, ra, U1), lb = solo ? null : lineup(w_, rb, U1), sw = solo ? null : { [a]: la, [b]: lb }, side = (t, l) => { const e0 = new Float64Array(S), e1 = new Float64Array(S), before = odds(w_, t, w_.line[t], null, e0), after = odds(w_, t, l, sw, e1), d = Array.from(e1, (x, i) => x - e0[i]).sort((x, y) => x - y), pts = x => { let v = 0; for (let j = 0; j < n; j++) v += x.mu[j]; return v / n; }; return { before: [...before], after: [...after], gain: sum(after) - sum(before), range: [d[Math.floor(.1 * S)], d[Math.floor(.5 * S)], d[Math.floor(.9 * S)]], better: d.filter(x => x + extra > 0).length / S, pts: [pts(w_.line[t]), pts(l)] }; };
    const fate = job.lg ? season(w_, [null, sw || { [a]: la }]) : null, pick = t => fate && { in: fate.map(o => o.in[t]), title: fate.map(o => o.title[t]) };
    const who = i => { const st = (U, j0 = 0, j1 = n) => { let c = 0; for (let j = j0; j < j1; j++) c += U[i][j]; return c; }, lv = [], wk = []; for (let s = 0; s < S; s++) { let m = 0, k = 0, c = 0; for (let w = 0; w < W; w++) { const j = w * S + s; if ((job.plays[job.players[i].team] || {})[job.weeks[w]]) { m += w_.mu[i][j]; k++; } c += U1[i][j]; } lv.push(k ? m / k : 0); wk.push(c); } const ix = lv.map((_, s) => s).sort((x, y) => lv[x] - lv[y]), near = f => { const c = Math.floor(f * S), z = ix.slice(Math.max(0, c - Math.ceil(S * .05)), c + Math.ceil(S * .05)); return [z.reduce((t, s) => t + lv[s], 0) / z.length, z.reduce((t, s) => t + wk[s], 0) / z.length]; };
      return { i, before: job.weeks.map((_, w) => st(U0, w * S, w * S + S) / S), after: job.weeks.map((_, w) => st(U1, w * S, w * S + S) / S), active: job.weeks.map((_, w) => { let c = 0; for (let s = 0; s < S; s++) c += w_.act[i][w * S + s]; return c / S; }), worlds: [near(.1), near(.5), near(.9)] }; };
    return { a: { ...side(a, la), cut: ca, fate: pick(a) }, b: solo ? null : { ...side(b, lb), cut: cb, fate: pick(b) }, moved: moved.filter(i => job.players[i].pos in PI).map(who) };
  }
  /* Every 1-for-1, 2-for-1, 1-for-2 and 2-for-2 deal with every team. A rough pass on a few futures throws out most of them; the rest are valued again on many. Kept only when both sides gain. */
  function find(job, a, say = () => { }, opt = {}) {
    const keep = opt.keep ?? .02, W0 = job.weeks.length, few = W0 > 5 ? [0, 1, 2, 3, 4].map(k => Math.round(k * (W0 - 1) / 4)) : null, jr = few ? { ...job, weeks: few.map(k => job.weeks[k]), opp: few.map(k => job.opp[k]), repw: job.repw && few.map(k => job.repw[k]) } : job, up = few ? W0 / 5 : 1, w1 = world(jr, opt.rough || 24, 5), out = [], use = t => job.teams[t].filter(i => job.players[i].pos in PI && job.players[i].m > job.rep[job.players[i].pos] * .8).sort((x, y) => vor(job, y) - vor(job, x)).slice(0, opt.deep || 11), mine = use(a), pairs = L => L.flatMap((x, i) => L.slice(i + 1).map(y => [x, y])), one = L => L.map(x => [x]);
    const VO = new Map(), val = s => s.reduce((t, i) => { if (!VO.has(i)) VO.set(i, Math.max(vor(job, i), 0)); return t + VO.get(i); }, 0), sets = [...one(mine), ...pairs(mine)].map(s => [s, val(s)]), them = job.teams.map((_, t) => t).filter(t => t !== a && (opt.with == null || opt.with === t)); let done = 0, tried = 0; const rough = [];
    for (const b of them) { const th = use(b), S2 = [...one(th), ...pairs(th)].map(s => [s, val(s)]);
      for (const [g, vg] of sets) for (const [h, vh] of S2) { if (Math.abs(vg - vh) > Math.max(1.5, .25 * Math.max(vg, vh))) continue; if (g.length === h.length && g.map(i => job.players[i].pos).sort().join() === h.map(i => job.players[i].pos).sort().join() && g.length === 1) continue; tried++; const [x, y] = gains(w1, a, b, g, h, -.01); if (x > -.01 && y > -.01) rough.push([b, g, h, x * up, y * up]); }
      say('Checking trades', ++done / them.length * .7); }
    rough.sort((x, y) => Math.min(y[3], y[4]) + .3 * (y[3] + y[4]) - Math.min(x[3], x[4]) - .3 * (x[3] + x[4])); const mid = world(job, 50, 41), L = rough.slice(0, opt.fine || 300).filter(([b, g, h], k) => { const [x, y] = gains(mid, a, b, g, h, -.03); if (k % 20 === 0) say('Valuing the best ones', .7 + .1 * k / 300); return x > -.03 && y > -.03; }), w2 = world(job, opt.S || 240, 23); L.forEach(([b, g, h], k) => { const [x, y] = gains(w2, a, b, g, h); if (x >= keep && y >= keep) out.push({ b, give: g, get: h, me: x, them: y }); if (k % 20 === 0) say('Valuing the best ones', (.8 + .2 * k / L.length)); });
    return { list: out.sort((x, y) => y.me - x.me), tried, passed: rough.length };
  }
  /* Waivers. A player with lk can't be dropped right now, because his game has started. job also has fa: [free agent index..] and open: spare roster spots for team a.
     Who can go: anyone not on injured reserve, plus kickers and defenses beyond the ones the league starts, which are worth nothing here. */
  const futures = job => Math.min(900, Math.max(300, Math.round(6000 / job.weeks.length)));
  function droppable(job, a) { const P = job.players, t = job.teams[a], extra = k => t.filter(i => P[i].pos === k).sort((x, y) => P[y].m - P[x].m).slice(job.slots.filter(s => s === k || k === 'DST' && s === 'DEF').length); return [...t.filter(i => P[i].pos in PI && !P[i].ir), ...extra('K'), ...extra('DST')].filter(i => !P[i].lk); }
  /* job.wk is the week already under way, worked out by the page from the live score: {before, pts, g: {'add|drop': [change in win chance, lineup points, ...]}} */
  const live = (job, add, drop) => job.wk ? job.wk.g[`${add ?? ''}|${drop ?? ''}`] || [0, job.wk.pts] : [0, 0];
  const without = (w_, a, all, drop) => { const M = w_.cut ||= new Map(), k = a + '-' + drop; let o = M.get(k); if (!o) M.set(k, o = less(w_, all, [drop])); return o; };
  const claim = (w_, a, add, drop) => { w_.base ||= []; const all = ready(w_, 'all' + a, () => w_.job.teams[a]), b = w_.base[a] ??= wins(w_, a, all), v = add == null ? drop == null ? b : minus(w_, a, all, drop) : plus(w_, a, drop == null ? all : without(w_, a, all, drop), [add]); return v - b + live(w_.job, add, drop)[0]; };
  /* Best drop first. Within a hair of each other, the spare kicker or defense goes, then the player with the lowest forecast. */
  const order = job => { const k = i => i == null ? -2 : job.players[i].pos in PI ? job.players[i].m : -1; return L => { const s = L.slice().sort((x, y) => y[1] - x[1]), top = s.filter(x => x[1] > s[0][1] - 3e-4).sort((x, y) => k(x[0]) - k(y[0])); return [...top, ...s.filter(x => !top.includes(x))]; }; };
  function waivers(job, a, say = () => { }, opt = {}) {
    const sort = order(job), w1 = world(job, opt.rough || 60, 5), can = droppable(job, a), drops = job.open > 0 ? [null] : sort(can.map(i => [i, claim(w1, a, null, i)])).slice(0, 8).map(x => x[0]); if (!drops.length) return { list: [], tried: 0 };
    const n = job.fa.length, some = job.fa.map((f, k) => { const L = sort(drops.map(d => [d, claim(w1, a, f, d)])).slice(0, 3); if (k % 5 === 0) say('Trying every free agent', .5 * k / n); return [f, L]; }), w2 = world(job, opt.S || futures(job), 11);
    const list = some.map(([f, L], k) => { const [d, g] = sort(L.map(([d]) => [d, claim(w2, a, f, d)]))[0]; if (k % 5 === 0) say('Valuing them over the season', .5 + .5 * k / n); return { add: f, drop: d, gain: g }; });
    return { list: list.sort((x, y) => Math.abs(y.gain - x.gain) > 1e-9 ? y.gain - x.gain : job.players[y.add].m - job.players[x.add].m), tried: n * drops.length };
  }
  /* One claim in full, with every other player who could be dropped for him */
  function pickup(job, a, add, drop) { const S = futures(job), w_ = world(job, S), can = droppable(job, a), k = job.wk, [x, p] = live(job, add, drop), W = job.weeks.length, r = analyze(job, a, null, drop == null ? [] : [drop], [add], S, x), A = r.a; if (k) { A.before.unshift(k.before); A.after.unshift(k.before + x); A.gain += x; A.range = A.range.map(v => v + x); A.pts = [k.pts, p].map((v, i) => (v + (W ? A.pts[i] * W : 0)) / (W + 1)); } return { ...r, alts: order(job)(can.map(i => [i, claim(w_, a, add, i)])) }; }
  /* The trade value chart: what each player would add to an average team. He joins every roster in turn and that team drops whoever it would miss least, so a deal that sends more players than it gets back has its cost built in.
     For the team that already has him, it's what they'd lose without him. Opponents' rosters stay as they are. Returns per player the average (v) and every team's own figure (by), in expected wins over job.weeks. */
  function chart(job, say = () => { }, opt = {}) {
    const P = job.players, W = job.weeks.length, w_ = world(job, opt.S || Math.min(400, Math.max(120, Math.round(2400 / W))), 17), full = job.teams.map((r, t) => ready(w_, 'all' + t, () => r)), base = full.map((o, t) => wins(w_, t, o)), skill = i => P[i].pos in PI;
    const spare = job.teams.map((r, t) => { const c = r.filter(i => skill(i) && !P[i].ir).sort((x, y) => vor(job, x) - vor(job, y)).slice(0, 5); let b = null, bv = -Infinity; for (const i of c) { const v = minus(w_, t, full[t], i); if (v > bv + 1e-4) { bv = v; b = i; } } return r.filter(i => i !== b); });
    const ids = [...new Set([...job.teams.flat(), ...(job.fa || [])])].filter(skill), out = ids.map((i, k) => { const by = job.teams.map((r, t) => r.includes(i) ? base[t] - minus(w_, t, full[t], i) : plus(w_, t, ready(w_, t, () => spare[t]), [i]) - base[t]); if (k % 8 === 0) say('Trying every player on every team', k / ids.length); return { i, v: by.reduce((a, b) => a + b, 0) / by.length, by }; });
    return { list: out.sort((x, y) => y.v - x.v), W };
  }
  const api = { chart, season, ladder, waivers, pickup, droppable, world, lineup, odds, gains, analyze, find, rosters, spread, DRIFT, SPREAD, sum }; if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.Trade = api;
})(typeof self !== 'undefined' ? self : this);
