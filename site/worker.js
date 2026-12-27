importScripts('engine.js');
onmessage = e => {
  try { if (e.data.games) return postMessage({ done: Engine.season(e.data) }); const r = Engine.solve(e.data, (t, f) => postMessage({ say: t, f })); postMessage({ done: r }); }
  catch (x) { postMessage({ error: String(x && x.message || x) }); }
};
