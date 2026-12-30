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
     mx: team -> week -> [QB, RB, WR, TE], how that week's opponent changes a forecast, in percent (100 = no change). lg: standings and playoff rules, for season()
     m: forecast points per game; gone: team games missed in a row; out: ruled out for the first week; now: this week's own forecast { m, v } */
  function world(job, S, seed = 11) {
    const r = E.rng(seed), W = job.weeks.length, N = job.players.length, n = W * S, w_ = { job, S, W, sh: shape(job.slots), act: [], mu: [], bel: [] }, perm = new Uint16Array(S);
    const lay = () => { for (let i = 0; i < S; i++) perm[i] = i; for (let i = S - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)), t = perm[i]; perm[i] = perm[j]; perm[j] = t; } return perm; };
    for (let i = 0; i < N; i++) { const p = job.players[i], act = new Uint8Array(n), mu = new Float32Array(n), bel = new Float32Array(n); w_.act.push(act); w_.mu.push(mu); w_.bel.push(bel); if (!(p.pos in PI)) continue;
      const [a, b] = DRIFT[p.pos], z = new Float64Array(S), on = new Uint8Array(S), g = Math.min(p.gone || 0, 4), q = lay().slice(), sv = spread(p.pos, p.m); for (let s = 0; s < S; s++) z[s] = Math.sqrt(a) * inv((q[s] + .5) / S);
      let games = 0; for (let w = 0; w < W; w++) { const wk = job.weeks[w], plays = !!(job.plays[p.team] || {})[wk], fx = ((job.mx || {})[p.team]?.[wk]?.[PI[p.pos]] ?? 100) / 100, t2 = a + b * w, sig2 = Math.log(1 + t2 / Math.max(p.m * p.m, 1)), sig = Math.sqrt(sig2), k = games, lam = k * t2 / (k * t2 + sv), u = lay();
        for (let s = 0; s < S; s++) { if (w) z[s] += Math.sqrt(b) * inv((u[s] + .5) / S); const j = w * S + s; if (plays) { const c = !games ? (p.out ? 0 : p.sure ?? FIRST[g]) : on[s] ? STAY : BACK[p.out && g < 4 ? 3 : g]; on[s] = r() < c ? 1 : 0; act[j] = on[s]; }
          let m = Math.max(p.m, .5) * Math.exp(sig * z[s] / Math.sqrt(t2) - sig2 / 2), e = (p.m + lam * (m - p.m)) * fx; m *= fx; if (!w && p.now) { m = p.now.m; e = m; } mu[j] = m; bel[j] = e; } if (plays) games++; } }
    w_.line = job.teams.map(t => lineup(w_, t)); w_.avg = Array.from({ length: W }, (_, w) => { let m = 0, v = 0, q = 0, c = 0; for (const l of w_.line) for (let s = 0; s < S; s++) { const j = w * S + s; m += l.mu[j]; q += l.mu[j] ** 2; v += l.v[j]; c++; } m /= c; return [m, v / c + Math.max(q / c - m * m, 0)]; }); return w_;
  }
  /* Average and variance of a roster's best lineup in every week of every future. Free agents at replacement level fill any hole. */
  function lineup(w_, roster, used = null) {
    const { S, W, sh, act, mu, bel, job } = w_, n = W * S, M = new Float32Array(n), V = new Float32Array(n), R = [[], [], [], []], P = job.players; for (const i of roster) if (P[i].pos in PI) R[PI[P[i].pos]].push(i);
    const L = R.map(x => new Int32Array(x.length + 1)), len = [0, 0, 0, 0], at = [0, 0, 0, 0], rep = POS.map(p => job.rep[p]), rv = POS.map((p, k) => spread(p, rep[k])), qs = new Int32Array(4), cs = new Int32Array(16);
    for (let j = 0; j < n; j++) { let m = sh.kd * 8, v = sh.kd * KDV, nq = 0, nc = 0;
      for (let k = 0; k < 4; k++) { let c = 0; const l = L[k], x = R[k]; for (let a = 0; a < x.length; a++) { const i = x[a]; if (!act[i][j]) continue; const b = bel[i][j]; if (b <= rep[k]) continue; let e = c++; while (e > 0 && bel[l[e - 1]][j] < b) { l[e] = l[e - 1]; e--; } l[e] = i; } len[k] = c; at[k] = 0; }
      const put = k => { if (at[k] < len[k]) { const i = L[k][at[k]++], x = mu[i][j]; m += x; v += spread(POS[k], x); if (k === 0) qs[nq++] = i; else cs[nc++] = i; if (used) used[i][j] = 1; } else { m += rep[k]; v += rv[k]; } };
      for (let k = 0; k < 4; k++) for (let a = 0; a < sh.base[k]; a++) put(k);
      for (const T of sh.flex) { let b = -1, bv = -1; for (const k of T) { const x = at[k] < len[k] ? bel[L[k][at[k]]][j] : rep[k]; if (x > bv) { bv = x; b = k; } } put(b); }
      for (let a = 0; a < nq; a++) for (let c = 0; c < nc; c++) { const x = P[qs[a]], y = P[cs[c]]; if (x.team === y.team) v += 2 * STACK[y.pos] * Math.sqrt(spread('QB', mu[qs[a]][j]) * spread(y.pos, mu[cs[c]][j])); }
      M[j] = m; V[j] = v; } return { mu: M, v: V };
  }
  /* Win chance for team a's lineup in each week. swap: lineups that replace a team's own (both sides of a trade) */
  function odds(w_, a, la, swap = null, each = null) {
    const { S, W, job, line, avg } = w_, out = new Float64Array(W); for (let w = 0; w < W; w++) { const o = job.opp[w][a]; if (o === -2) { out[w] = NaN; continue; } const lb = o >= 0 ? swap && swap[o] || line[o] : null; let t = 0; for (let s = 0; s < S; s++) { const j = w * S + s, d = lb ? (la.mu[j] - lb.mu[j]) / Math.sqrt(la.v[j] + lb.v[j]) : (la.mu[j] - avg[w][0]) / Math.sqrt(la.v[j] + avg[w][1]), p = E.cdf(d); t += p; if (each) each[s] += p; } out[w] = t / S; } return out;
  }
  /* The rest of the season, week by week, with real standings, tie-breaks and the league's own bracket: each team's chance to make the playoffs and to win the title.
     Every future is played out several times with fresh weekly luck. sets: [null for the rosters as they are, or lineups that replace a team's own]; all of them see the same luck, so small changes show up clearly.
     job.lg: { n: playoff teams, rounds: [[weeks]..], reseed, div: [division per team] or null, tie: 'pf' | 'h2h' | 'div', median: true if beating the median is a second win, start: first playoff week,
       rec: [[wins (ties count half), points for, points against]..], vs: [[wins against each team]..], met: [[games]..], done: { week: [scores] } for weeks already played,
       open: { week, opp, mu, v } for the week under way, tree: the real bracket once it's set } */
  const ladder = B => { let L = [1]; while (L.length < B) { const k = L.length * 2 + 1; L = L.flatMap(x => [x, k - x]); } return L; };
  function season(w_, sets, runs = 20000, seed = 29) {
    const { S, W, job, line } = w_, L = job.lg, T = job.teams.length, r = E.rng(seed), K = Math.max(1, Math.round(runs / S)), N = Math.min(L.n, T), at = new Map(job.weeks.map((w, k) => [w, k])), wks = [...(L.open ? [L.open.week] : []), ...job.weeks].sort((a, b) => a - b), reg = wks.filter(w => w < L.start), post = wks.filter(w => w >= L.start), res = sets.map(() => ({ in: new Float64Array(T), title: new Float64Array(T), bye: new Float64Array(T), seed: new Float64Array(T), wins: new Float64Array(T) })), z = new Map(wks.map(w => [w, new Float64Array(T)])), lines = sets.map(x => line.map((l, t) => x?.[t] || l)), luck = new Float64Array(T);
    let spare = null; const g = () => { if (spare != null) { const x = spare; spare = null; return x; } const a = Math.sqrt(-2 * Math.log(1 - r())), b = 2 * Math.PI * r(); spare = a * Math.sin(b); return a * Math.cos(b); };
    let B = 2; while (B < N) B *= 2; const slot = ladder(B), score = (l, t, w, s) => { if (L.open && L.open.week === w) return L.open.mu[t] + Math.sqrt(L.open.v[t]) * z.get(w)[t]; const k = at.get(w); if (k === undefined) return L.done?.[w]?.[t] ?? 0; const j = k * S + s; return l[t].mu[j] + Math.sqrt(l[t].v[j]) * z.get(w)[t]; };
    const win = new Float64Array(T), pf = new Float64Array(T), pa = new Float64Array(T), x = new Float64Array(T), H = L.vs && L.tie !== 'pf' ? L.vs.map(a => a.slice()) : null, all = [...Array(T).keys()];
    for (let q = 0; q < K; q++) for (let s = 0; s < S; s++) { for (const a of z.values()) for (let t = 0; t < T; t++) a[t] = g(); for (let t = 0; t < T; t++) luck[t] = r();
      for (let c = 0; c < sets.length; c++) { const l = lines[c], R = res[c]; for (let t = 0; t < T; t++) { win[t] = L.rec[t][0]; pf[t] = L.rec[t][1]; pa[t] = L.rec[t][2]; if (H) for (let o = 0; o < T; o++) H[t][o] = L.vs[t][o]; }
        for (const w of reg) { const O = L.open?.week === w ? L.open.opp : job.opp[at.get(w)]; for (let t = 0; t < T; t++) { x[t] = score(l, t, w, s); pf[t] += x[t]; }
          for (let t = 0; t < T; t++) { const o = O[t]; if (o >= 0) { const d = x[t] > x[o] ? 1 : x[t] === x[o] ? .5 : 0; win[t] += d; pa[t] += x[o]; if (H) H[t][o] += d; } } if (L.median) { const y = Array.from(x).sort((a, b) => b - a), m = (y[(T >> 1) - 1] + y[T >> 1]) / 2; for (let t = 0; t < T; t++) win[t] += x[t] > m ? 1 : 0; } }
        const cmp = (a, b) => win[b] - win[a] || pf[b] - pf[a] || pa[b] - pa[a] || luck[b] - luck[a]; let seeds;
        if (L.tree) seeds = L.tree.seeds; else {
          const sort = I => { I = I.slice().sort(cmp); if (!H) return I; const out = []; for (let i = 0; i < I.length;) { let j = i; while (j < I.length && Math.abs(win[I[j]] - win[I[i]]) < 1e-9) j++; const G = I.slice(i, j); if (G.length > 1) { const v = new Map(G.map(t => { let a = 0, n = 0; for (let o = 0; o < T; o++) if (o !== t && (L.tie === 'div' ? L.div && L.div[o] === L.div[t] : G.includes(o))) { a += H[t][o]; n += L.met[t][o]; } return [t, n ? a / n : .5]; })); G.sort((a, b) => v.get(b) - v.get(a) || cmp(a, b)); } out.push(...G); i = j; } return out; };
          seeds = sort(all); if (L.div) { const top = [], seen = new Set(); for (const t of seeds) if (!seen.has(L.div[t])) { seen.add(L.div[t]); top.push(t); } seeds = [...top, ...seeds.filter(t => !top.includes(t))]; } }
        for (let t = 0; t < T; t++) { R.wins[t] += win[t]; R.seed[seeds[t]] += t + 1; } const inn = seeds.slice(0, N); for (const t of inn) R.in[t]++; for (let k = 0; k < B - N; k++) R.bye[seeds[k]]++;
        const total = (t, ws) => { let v = 0; for (const w of ws) v += score(l, t, w, s); return v; }, rank = new Map(seeds.map((t, k) => [t, k])), beat = (a, b, ws) => { if (a == null) return b; if (b == null) return a; const u = total(a, ws), v = total(b, ws); return u > v || u === v && rank.get(a) < rank.get(b) ? a : b; };
        if (L.tree) { const M = new Map(); let ch = null; for (const m of L.tree.games) { const side = (t, f) => t != null ? t : f && M.has(f[1]) ? M.get(f[1])[f[0]] : null, a = side(m.a, m.af), b = side(m.b, m.bf), w = m.won ?? beat(a, b, L.rounds[m.r - 1] || []); M.set(m.m, { w, l: w === a ? b : a }); if (m.last) ch = w; } if (ch != null) R.title[ch]++; continue; }
        let A = slot.map(k => k <= N ? inn[k - 1] : null); for (const ws of L.rounds) { if (L.reseed && ws !== L.rounds[0]) { const y = A.filter(t => t != null).sort((a, b) => rank.get(a) - rank.get(b)); A = []; for (let i = 0; i < y.length / 2; i++) A.push(y[i], y[y.length - 1 - i]); } const n = []; for (let i = 0; i < A.length; i += 2) n.push(beat(A[i], A[i + 1], ws)); A = n; } R.title[A[0]]++; } }
    const n = K * S; return res.map(o => ({ in: Array.from(o.in, v => v / n), title: Array.from(o.title, v => v / n), bye: Array.from(o.bye, v => v / n), seed: Array.from(o.seed, v => v / n), wins: Array.from(o.wins, v => v / n) }));
  }
  const sum = x => { let t = 0; for (const v of x) if (v === v) t += v; return t; }, vor = (job, i) => { const p = job.players[i]; return p.pos in PI ? p.m * (p.gone >= 3 ? .6 : 1) - job.rep[p.pos] : 0; };
  function rosters(job, a, b, give, get) { // after the trade; whoever ends up with extra players drops his least useful ones
    const mk = (t, out, inn) => { const r = job.teams[t].filter(i => !out.includes(i)), cut = [], over = inn.length - out.length; if (over > 0) { const c = r.filter(i => job.players[i].pos in PI && !job.players[i].ir).sort((x, y) => vor(job, x) - vor(job, y)); for (const i of c.slice(0, over)) { cut.push(i); r.splice(r.indexOf(i), 1); } } return [r.concat(inn), cut]; }; return [mk(a, give, get), mk(b, get, give)];
  }
  function gains(w_, a, b, give, get, floor = -9) { // quick version for the finder: [change for a, change for b]
    const job = w_.job, [[ra], [rb]] = rosters(job, a, b, give, get); w_.base ||= []; const base = t => w_.base[t] ??= sum(odds(w_, t, w_.line[t])), la = lineup(w_, ra), meet = job.opp.some(o => o[a] === b); if (!meet) { const x = sum(odds(w_, a, la)) - base(a); if (x < floor) return [x, -9]; }
    const lb = lineup(w_, rb), sw = { [a]: la, [b]: lb }; return [sum(odds(w_, a, la, sw)) - base(a), sum(odds(w_, b, lb, sw)) - base(b)];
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
    const keep = opt.keep ?? .02, W0 = job.weeks.length, few = W0 > 5 ? [0, 1, 2, 3, 4].map(k => Math.round(k * (W0 - 1) / 4)) : null, jr = few ? { ...job, weeks: few.map(k => job.weeks[k]), opp: few.map(k => job.opp[k]) } : job, up = few ? W0 / 5 : 1, w1 = world(jr, opt.rough || 14, 5), out = [], use = t => job.teams[t].filter(i => job.players[i].pos in PI && job.players[i].m > job.rep[job.players[i].pos] * .8).sort((x, y) => vor(job, y) - vor(job, x)).slice(0, opt.deep || 11), mine = use(a), pairs = L => L.flatMap((x, i) => L.slice(i + 1).map(y => [x, y])), one = L => L.map(x => [x]);
    const VO = new Map(), val = s => s.reduce((t, i) => { if (!VO.has(i)) VO.set(i, Math.max(vor(job, i), 0)); return t + VO.get(i); }, 0), sets = [...one(mine), ...pairs(mine)].map(s => [s, val(s)]), them = job.teams.map((_, t) => t).filter(t => t !== a && (opt.with == null || opt.with === t)); let done = 0, tried = 0; const rough = [];
    for (const b of them) { const th = use(b), S2 = [...one(th), ...pairs(th)].map(s => [s, val(s)]);
      for (const [g, vg] of sets) for (const [h, vh] of S2) { if (Math.abs(vg - vh) > Math.max(1.5, .25 * Math.max(vg, vh))) continue; if (g.length === h.length && g.map(i => job.players[i].pos).sort().join() === h.map(i => job.players[i].pos).sort().join() && g.length === 1) continue; tried++; const [x, y] = gains(w1, a, b, g, h, -.01); if (x > -.01 && y > -.01) rough.push([b, g, h, x * up, y * up]); }
      say('Checking trades', ++done / them.length * .7); }
    rough.sort((x, y) => Math.min(y[3], y[4]) + .3 * (y[3] + y[4]) - Math.min(x[3], x[4]) - .3 * (x[3] + x[4])); const L = rough.slice(0, opt.fine || 300), w2 = world(job, opt.S || 240, 23); L.forEach(([b, g, h], k) => { const [x, y] = gains(w2, a, b, g, h); if (x >= keep && y >= keep) out.push({ b, give: g, get: h, me: x, them: y }); if (k % 20 === 0) say('Valuing the best ones', .7 + .3 * k / L.length); });
    return { list: out.sort((x, y) => y.me - x.me), tried, passed: rough.length };
  }
  /* Waivers. A player with lk can't be dropped right now, because his game has started. job also has fa: [free agent index..] and open: spare roster spots for team a.
     Who can go: anyone not on injured reserve, plus kickers and defenses beyond the ones the league starts, which are worth nothing here. */
  const futures = job => Math.min(900, Math.max(300, Math.round(6000 / job.weeks.length)));
  function droppable(job, a) { const P = job.players, t = job.teams[a], extra = k => t.filter(i => P[i].pos === k).sort((x, y) => P[y].m - P[x].m).slice(job.slots.filter(s => s === k || k === 'DST' && s === 'DEF').length); return [...t.filter(i => P[i].pos in PI && !P[i].ir), ...extra('K'), ...extra('DST')].filter(i => !P[i].lk); }
  /* job.wk is the week already under way, worked out by the page from the live score: {before, pts, g: {'add|drop': [change in win chance, lineup points, ...]}} */
  const live = (job, add, drop) => job.wk ? job.wk.g[`${add ?? ''}|${drop ?? ''}`] || [0, job.wk.pts] : [0, 0];
  const claim = (w_, a, add, drop) => { w_.base ||= []; const l = w_.job.teams[a].filter(i => i !== drop), b = w_.base[a] ??= sum(odds(w_, a, w_.line[a])); if (add != null) l.push(add); return sum(odds(w_, a, lineup(w_, l))) - b + live(w_.job, add, drop)[0]; };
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
  const api = { season, ladder, waivers, pickup, droppable, world, lineup, odds, gains, analyze, find, rosters, spread, DRIFT, SPREAD, sum }; if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.Trade = api;
})(typeof self !== 'undefined' ? self : this);
