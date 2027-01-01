importScripts('engine.js', 'trade.js', 'portfolio.js');
onmessage = e => {
  try {
    const d = e.data, say = (t, f) => postMessage({ say: t, f }); if (d.follow) return postMessage({ done: d.follow.map(g => Engine.follow(g, d.windows[g.w], d.players[g.w], d.C)) }); if (d.stakes) { const { job, me, week } = d.stakes; if (!job.lg) throw Error('No playoff settings found in one of your leagues'); const w = Trade.world(job, 250), r = [0, 1, ...(job.lg.median && week < job.lg.start ? [2] : [])].map(add => Trade.season(w, [null], 10000, 29, { me, week, add })[0]), n = r[0].need.sort((a, b) => a - b); return postMessage({ done: r.map((x, k) => ({ place: x.place, in: x.in[me], title: x.place[0], need: k ? null : n.length ? Array.from({ length: 400 }, (_, i) => n[Math.floor((i + .5) / 400 * n.length)]) : [] })) }); } if (d.portfolio) { self.pf = Portfolio.prepare(d.portfolio, say); return postMessage({ done: self.pf(d.portfolio.a) }); } if (d.risk != null) return postMessage({ done: self.pf(d.risk) }); if (d.duel) return postMessage({ done: Engine.duel(d.duel, d.first) }); if (d.games) return postMessage({ done: Engine.season(d) });
    if (d.trade) return postMessage({ done: d.trade === 'waive' ? Trade.waivers(d.job, d.a, say) : d.trade === 'chart' ? Trade.chart(d.job, say) : d.trade === 'pickup' ? Trade.pickup(d.job, d.a, d.add, d.drop) : d.trade === 'find' ? Trade.find(d.job, d.a, say, { keep: d.keep }) : Trade.analyze(d.job, d.a, d.b, d.give, d.get) });
    postMessage({ done: Engine.solve(d, say) });
  } catch (x) { postMessage({ error: String(x && x.message || x) }); }
};
