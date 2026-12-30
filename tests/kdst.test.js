// kickers and defenses: the app's scoring must match the pipeline's, line by line, and its curves too
const fs = require('fs'), assert = require('assert'), { execFileSync } = require('child_process'), KD = require('../site/kdst.js'), lib = JSON.parse(fs.readFileSync(__dirname + '/../site/data/kd.json')); KD.use(lib);
const R = { K: [{}, { fgm: 3, fgm_yds_over_30: .1, fgmiss: -1, xpm: 1, xpmiss: -2 }, { fgm_yds: .1, xpm: 1 }, { fgm_0_19: 3, fgm_20_29: 3, fgm_30_39: 3, fgm_40_49: 4, fgm_50p: 7, fgmiss_0_19: -3, fgmiss_50p: -.5, xpm: 1 }], DST: [{}, { sack: 1, int: 2, fum_rec: 2, def_st_fum_rec: 1, ff: 1, def_td: 6, def_st_td: 6, safe: 2, blk_kick: 2, pts_allow_0: 5, pts_allow_1_6: 4, pts_allow_14_20: 1, pts_allow_35p: -4, yds_allow_0_100: 5, yds_allow_100_199: 3, yds_allow_200_299: 2, yds_allow_400_449: -3, yds_allow_550p: -7 }, { sack: 2, sack_yd: .1, tkl: .5, tkl_loss: .5, def_3_and_out: 1, def_4_and_stop: 2, def_kr_yd: .04, pts_allow: -.4, pts_allow_14_17: 2, def_forced_punts: .5 }] }, th = { K: [.1, -.2, .3, 0, .15], DST: [.12, .3, -.03, -.002] };
const py = JSON.parse(execFileSync('python3', ['-c', `
import sys,json;sys.path.insert(0,'pipeline')
import kdst as Q,numpy as np
M=Q.load();R=json.loads(sys.argv[1]);T=json.loads(sys.argv[2]);lv=np.r_[.001,np.arange(1,100)/100,.999];out={}
for p in R:
    for i,s in enumerate(R[p]): v=Q.points(p,M.L[p],s or None);m,q=Q.curve(v,M.F[p]@np.array(T[p]),lv);out[p+str(i)]=[[round(float(x),4) for x in v],m,[float(x) for x in q]]
print(json.dumps(out))`, JSON.stringify(R), JSON.stringify(th)], { cwd: __dirname + '/..', maxBuffer: 1e8 }));
for (const p in R) R[p].forEach((s, i) => { const [v, m, q] = py[p + i], c = KD.curve(p, th[p], s); lib[p].forEach((x, j) => assert(Math.abs(KD.score(p, x, s) - v[j]) < 1e-3, p + i + ' line ' + j)); assert(Math.abs(c.m - m) < 1e-6 && c.q.every((x, j) => Math.abs(x / 10 - q[j]) < .11), p + i + ' curve ' + Math.max(...c.q.map((x, j) => Math.abs(x / 10 - q[j])))); });
assert(!KD.custom('K', {}) && !KD.custom('K', KD.STD.K) && KD.custom('K', R.K[1]) && !KD.custom('DST', { rec: 1, pass_td: 4, fum_lost: -2 }) && KD.custom('DST', R.DST[1]));
const s = KD.stats('DST', th.DST); assert(s.length === 5 && s[3][2] > 5 && s[3][2] < 40); console.log('kickers and defenses ok:', s.map(x => x[0] + ' ' + x[2].toFixed(2)).join(', '));
