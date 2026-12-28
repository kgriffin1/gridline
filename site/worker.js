importScripts('engine.js', 'trade.js');
onmessage = e => {
  try {
    const d = e.data, say = (t, f) => postMessage({ say: t, f }); if (d.games) return postMessage({ done: Engine.season(d) });
    if (d.trade) return postMessage({ done: d.trade === 'find' ? Trade.find(d.job, d.a, say, { keep: d.keep }) : Trade.analyze(d.job, d.a, d.b, d.give, d.get) });
    postMessage({ done: Engine.solve(d, say) });
  } catch (x) { postMessage({ error: String(x && x.message || x) }); }
};
