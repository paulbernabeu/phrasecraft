"""START detector (READ-ONLY): learn the user's START from allin1 sections + stem energy, measured against the
user's own START cues (~1200 tracks of the author's library), cross-validated by track (GroupKFold).

Candidates = every bar line of the Serato grid in the first MAX_BARS bars. Features per candidate: bar index and
phrase position (k mod 4/8/16 from bar 1 of the file), allin1 boundary / label change nearby, beat/bass/vocal/other
energy jump (next 4/8 bars vs previous 4/8), level vs track p75; since 0.6.0 (VERSION 2) also the bar-level stem
picture: how much the sound changes at the bar (novelty over 4/8/16 bars), whether what starts there comes back later
in the track (the body of the song repeats, an intro does not), the vocal entry and the first bar at full energy.
Per track: argmax of the classifier score.
Usage: .venv/bin/python start_eval.py [--rebuild] [--save [--report]]
"""
import glob, json, os, re, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'base'))
import tags
import out_eval as E

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths
CACHE = os.path.join(paths.MODELS, 'start_features.npz')
MAX_BARS = 64
VERSION = 2         # layout of features(): bump when it changes -> older detectors and feature caches are retrained
N_FEATURES = 61
STEMS = ('drums', 'bass', 'vocals', 'other')
LAST = ''


def make_model():
    """the detector's classifier (chosen 2026-12-18 on 1 200 tracks: +2 to +8 points of exact START, 'sure' quarter
    from 90 to 94 %; no class weighting, so its scores are better calibrated for the 'sure' threshold)."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    return HistGradientBoostingClassifier(max_iter=500, learning_rate=0.03, max_leaf_nodes=31, l2_regularization=1.0,
                                          random_state=0)


def usable(model):
    """a saved detector made with the current features (older ones would fail or mislead: they are retrained)."""
    return bool(model) and model.get('version', 1) == VERSION


def grid_curve(ba, end):
    """grid sampled every 10 ms: (times, beat index at each time), to read the grid fast in both directions."""
    tt = np.arange(0, end + 0.01, 0.01)
    return tt, np.array([ba(t) for t in tt])


def bar_times(ba, end, curve=None):
    tt, bb = curve or grid_curve(ba, end)
    return lambda k: float(np.interp(4 * k, bb, tt))


def bar_levels(A, hop, curve):
    """median level of each stem in each bar of the grid (dB against the track's p75): rows = bars from bar 0."""
    S = np.array([A[s] for s in STEMS]); tt, bb = curve
    bar = np.interp(np.arange(S.shape[1]) * hop, tt, bb) / 4
    nb = int(min(np.nanmax(bar), 200)) + 1; idx = np.floor(bar)
    B = np.full((nb, len(STEMS)), np.nan)
    for k in range(nb):
        m = idx == k
        if m.any(): B[k] = np.median(S[:, m], axis=1)
    return np.nan_to_num(B, nan=np.nanmin(S)) - np.percentile(S, 75, axis=1)


def shape_features(Bn, bars):
    """per candidate bar: novelty over 4/8/16 bars (size of the change, overall rise, beat rise, vocal rise), how well
    the 8 bars from here (and the 8 before) come back later in the track, distance to the vocal entry and to the
    first 4 bars at full energy."""
    nb = len(Bn); tot = Bn.mean(1); voc = Bn[:, 2]
    kv = next((k for k in range(nb - 1) if voc[k] > -6 and voc[k + 1] > -6), 999)
    full = next((k for k in range(nb - 3) if (tot[k:k + 4] > -4).all()), 999)

    def block(a, b):
        a, b = max(a, 0), min(b, nb)
        return Bn[a:b].mean(0) if b > a else np.full(len(STEMS), -30.0)

    def comes_back(a):
        if a < 0 or a + 8 > nb: return 0.0
        x = Bn[a:a + 8].ravel(); best = 0.0
        for j in range(a + 8, nb - 8, 4):
            best = max(best, float(np.exp(-np.mean(np.abs(x - Bn[j:j + 8].ravel())) / 3)))
        return best

    F = []
    for k in bars:
        f = []
        for w in (4, 8, 16):
            d = block(k, k + w) - block(k - w, k); f += [np.linalg.norm(d), d.sum(), d[0], d[2]]
        here, before = comes_back(k), comes_back(k - 8)
        f += [here, before, here - before, k - kv, k == kv, k - full, k == full]
        F.append(f)
    return np.array(F, float).reshape(len(bars), 19)


def features(r, ba):
    """-> (X [n_cand, f], bars [n_cand])"""
    end = r['segments'][-1]['end']; curve = grid_curve(ba, end); tof = bar_times(ba, end, curve)
    k0 = max(0, int(np.ceil(ba(0) / 4)))
    segs = [s for s in r['segments'] if s['label'] not in ('start', 'end', 'silence')]
    bnd = [(ba(s['start']) / 4, s['label'], segs[i - 1]['label'] if i else 'none') for i, s in enumerate(segs)]
    first_body = next((b for b, lab, _ in bnd if lab != 'intro'), None)
    rms = r['stem_rms']; hop = r.get('stem_hop', 0.25)
    A = {s: np.array(rms[s]) for s in STEMS}; ref = {s: np.percentile(A[s], 75) for s in STEMS}
    med = lambda s, t0, t1: float(np.median(A[s][int(t0 / hop):max(int(t1 / hop), int(t0 / hop) + 1)])) if t1 > t0 else -100.0
    X, bars = [], []
    for k in range(k0, MAX_BARS + 1):
        t = tof(k)
        if t >= end - 8: break
        near = min(bnd, key=lambda x: abs(x[0] - k))
        f = [k, k % 4 == 0, k % 8 == 0, k % 16 == 0, t, t / end,
             abs(near[0] - k), abs(near[0] - k) < 0.6, near[1] != 'intro' and near[2] in ('intro', 'none') and abs(near[0] - k) < 1.5,
             (abs(first_body - k) if first_body is not None else 99), (first_body is not None and abs(first_body - k) < 0.6)]
        for s in STEMS:
            n4, p4 = med(s, t, tof(k + 4)), med(s, tof(max(k - 4, 0)), t)
            n8, p8 = med(s, t, tof(k + 8)), med(s, tof(max(k - 8, 0)), t)
            f += [n4 - p4, n8 - p8, n4 - ref[s], p4 - ref[s]]
        for s in STEMS:
            f += [med(s, t, tof(k + 16)) - med(s, tof(max(k - 16, 0)), t)]
        X.append(f); bars.append(k)
    X = np.array(X, float); bars = np.array(bars)
    if not len(bars): return X, bars
    # sequence features: first bar where beat / bass / vocals reach their full level, music onset
    extra = []
    tot = sum(10 ** (A[s] / 10) for s in STEMS); totdb = 10 * np.log10(tot + 1e-10)
    onset_t = next((i * hop for i, v in enumerate(totdb) if v > np.percentile(totdb, 75) - 25), 0.0)
    k_on = ba(onset_t) / 4
    for si, s in enumerate(STEMS):
        lvl = X[:, 11 + 4 * si + 2]            # n4 - ref
        full = np.where(lvl > -3)[0]
        kf = bars[full[0]] if len(full) else 999
        extra.append(np.column_stack([bars - kf, bars == kf]))
    on = np.column_stack([bars - k_on, (bars - round(k_on)) % 8 == 0, (bars - round(k_on)) % 16 == 0])
    shape = shape_features(bar_levels(A, hop, curve), bars)
    return np.column_stack([X] + extra + [on, shape]), bars


def ground_truth():
    """every analysed track (results/<engine>/*.json): build() keeps those whose cues hold a validated 'START'
    (the user's own, or an app 'START ?' renamed START in Serato) -> the detector learns from the user's corrections."""
    out = []
    for f in glob.glob(os.path.join(paths.RESULTS, E.ENGINE, '*.json')):
        with open(f, 'rb') as fh: head = fh.read(600).decode('utf8', 'ignore')
        m = re.search(r'"path": "((?:[^"\\]|\\.)*)"', head)
        if m and '"error"' not in head: out.append(json.loads('"' + m.group(1) + '"'))
    return sorted(out)


def build(dst=CACHE):
    Xs, ys, gs, meta = [], [], [], []
    for p in ground_truth():
        f = os.path.join(paths.RESULTS, E.ENGINE, E.tid(p) + '.json')
        if not os.path.exists(f): continue
        r = json.load(open(f))
        if 'error' in r or 'stem_rms' not in r: continue
        try:
            raw = tags.get_raw(p); cues = tags.parse_markers2(raw.get('Serato Markers2')); _, ba = tags.grid_beat_times(p, raw)
        except Exception: continue
        st = [c for c in cues if c['name'].strip().upper() == 'START']
        if not st: continue          # (an unvalidated 'START ?' is not a START: ignored)
        kS = round(ba(st[0]['ms'] / 1000) / 4)
        X, bars = features(r, ba)
        if not len(bars) or kS not in set(bars): continue      # START beyond MAX_BARS: counted apart
        Xs.append(X); ys.append(bars == kS); gs.append(np.full(len(bars), len(meta))); meta.append((p, kS))
        if len(meta) % 100 == 0: print(len(meta), flush=True)
    np.savez(dst, X=np.vstack(Xs), y=np.concatenate(ys), g=np.concatenate(gs),
             bars=np.concatenate([np.array(f[:, 0]) for f in Xs]), paths=np.array([m[0] for m in meta]))
    print('candidats', sum(len(x) for x in Xs), 'morceaux', len(meta))


def _cv_scores(X, y, g):
    from sklearn.model_selection import GroupKFold
    score = np.zeros(len(y))
    for tr, te in GroupKFold(5).split(X, y, g): score[te] = make_model().fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]
    return score


def evaluate(src=CACHE):
    global LAST
    d = np.load(src); y, g, bars = d['y'], d['g'], d['bars']; score = _cv_scores(d['X'], y, g)
    errs = []
    for t in np.unique(g):
        i = np.where(g == t)[0]
        errs.append(bars[i][np.argmax(score[i])] - bars[i][y[i]][0])
    a = np.abs(errs)
    LAST = f'START exact {np.mean(a == 0):.0%}, à 4 mes. {np.mean(a <= 4):.0%}'
    print(f'{len(a)} morceaux | START exact {np.sum(a == 0)} ({np.mean(a == 0):.0%}) | ≤4 mes. {np.mean(a <= 4):.0%} | ≤8 mes. {np.mean(a <= 8):.0%}')
    from collections import Counter
    print('erreurs', Counter(int(x) for x in errs).most_common(10))


def save_model(src=CACHE, dst=os.path.join(paths.MODELS, 'start_model.pkl')):
    """final detector on all tracks + confidence thresholds (from cross-validation): 'sure' = the most confident
    quarter of the tracks, conf_pct = thresholds of the top 25 / 50 / 75 %."""
    import pickle
    d = np.load(src); X, y, g = d['X'], d['y'], d['g']; score = _cv_scores(X, y, g)
    conf = [np.max(score[g == t]) / score[g == t].sum() for t in np.unique(g)]
    with open(dst, 'wb') as f:
        pickle.dump(dict(model=make_model().fit(X, y), version=VERSION, sure=float(np.percentile(conf, 75)),
                         max_bars=MAX_BARS, conf_pct={str(q): float(np.percentile(conf, 100 - q)) for q in (25, 50, 75)}), f)
    print(f'Détecteur entraîné sur {len(np.unique(g))} START validés · seuil « sûr » {np.percentile(conf, 75):.3f}' + (f' · {LAST}' if LAST else ''))


def predict(r, ba, model):
    """-> [(bar, prob)] best first (prob normalised over the track's candidates), sure flag."""
    X, bars = features(r, ba)
    if not len(bars): return [], False
    s = model['model'].predict_proba(X)[:, 1]; p = s / s.sum(); o = np.argsort(-p)
    return [(int(bars[i]), float(p[i])) for i in o[:3]], bool(p[o[0]] >= model['sure'])


if __name__ == '__main__':
    if '--rebuild' in sys.argv or not os.path.exists(CACHE): build()
    if '--save' in sys.argv:
        if '--report' in sys.argv: evaluate()
        save_model()
    else: evaluate()
