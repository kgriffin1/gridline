importScripts('engine.js');
onmessage = e => {
  try { const r = Engine.solve(e.data, (t, f) => postMessage({ say: t, f })); postMessage({ done: r }); }
  catch (x) { postMessage({ error: String(x && x.message || x) }); }
};
