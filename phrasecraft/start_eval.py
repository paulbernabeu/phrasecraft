"""START detector (READ-ONLY): learn the user's START from allin1 sections + stem energy, measured against the
user's own START cues (~1200 tracks of the author's library), cross-validated by track (GroupKFold).

Candidates = every bar line of the Serato grid in the first MAX_BARS bars. Features per candidate: bar index and
phrase position (k mod 4/8/16 from bar 1 of the file), allin1 boundary / label change nearby, beat/bass/vocal/other
energy jump (next 4/8 bars vs previous 4/8), level vs track p75. Per track: argmax of the classifier score.
Usage: .venv/bin/python start_eval.py [--rebuild]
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
STEMS = ('drums', 'bass', 'vocals', 'other')
LAST = ''


def bar_times(ba, end):
    tt = np.arange(0, end + 0.01, 0.01)
    bb = np.array([ba(t) for t in tt])
    return lambda k: float(np.interp(4 * k, bb, tt))


def features(r, ba):
    """-> (X [n_cand, f], bars [n_cand])"""
    end = r['segments'][-1]['end']; tof = bar_times(ba, end)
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
    nf = len(X[0]); extra = []
    tot = sum(10 ** (A[s] / 10) for s in STEMS); totdb = 10 * np.log10(tot + 1e-10)
    onset_t = next((i * hop for i, v in enumerate(totdb) if v > np.percentile(totdb, 75) - 25), 0.0)
    k_on = ba(onset_t) / 4
    for si, s in enumerate(STEMS):
        lvl = X[:, 11 + 4 * si + 2]            # n4 - ref
        full = np.where(lvl > -3)[0]
        kf = bars[full[0]] if len(full) else 999
        extra.append(np.column_stack([bars - kf, bars == kf]))
    on = np.column_stack([bars - k_on, (bars - round(k_on)) % 8 == 0, (bars - round(k_on)) % 16 == 0])
    return np.column_stack([X] + extra + [on]), bars


def ground_truth():
    """every analysed track (results/<engine>/*.json): build() keeps those whose cues hold a validated 'START'
    (the user's own, or an app 'START ?' renamed START in Serato) -> the detector learns from the user's corrections."""
    out = []
    for f in glob.glob(os.path.join(paths.RESULTS, E.ENGINE, '*.json')):
        with open(f, 'rb') as fh: head = fh.read(600).decode('utf8', 'ignore')
        m = re.search(r'"path": "((?:[^"\\]|\\.)*)"', head)
        if m and '"error"' not in head: out.append(json.loads('"' + m.group(1) + '"'))
    return sorted(out)


def build():
    Xs, ys, gs, meta = [], [], [], []
    for gi, p in enumerate(ground_truth()):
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
    np.savez(CACHE, X=np.vstack(Xs), y=np.concatenate(ys), g=np.concatenate(gs),
             bars=np.concatenate([np.array(f[:, 0]) for f in Xs]), paths=np.array([m[0] for m in meta]))
    print('candidats', sum(len(x) for x in Xs), 'morceaux', len(meta))


def evaluate():
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.model_selection import GroupKFold
    d = np.load(CACHE); X, y, g, bars = d['X'], d['y'], d['g'], d['bars']
    score = np.zeros(len(y))
    for tr, te in GroupKFold(5).split(X, y, g):
        m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, class_weight='balanced', random_state=0)
        m.fit(X[tr], y[tr]); score[te] = m.predict_proba(X[te])[:, 1]
    errs = []
    for t in np.unique(g):
        i = np.where(g == t)[0]
        pred = bars[i][np.argmax(score[i])]; true = bars[i][y[i]][0]
        errs.append(pred - true)
    a = np.abs(errs); n = len(a)
    global LAST; LAST = f'START exact {np.mean(a == 0):.0%}, à 4 mes. {np.mean(a <= 4):.0%}'
    print(f'{n} morceaux | START exact {np.sum(a == 0)} ({np.mean(a == 0):.0%}) | ≤4 mes. {np.mean(a <= 4):.0%} | ≤8 mes. {np.mean(a <= 8):.0%}')
    from collections import Counter
    print('erreurs', Counter(int(x) for x in errs).most_common(10))




def save_model():
    """final model on all tracks + confidence threshold of the 'sure' quarter (from cross-validation)."""
    import pickle
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.model_selection import GroupKFold
    d = np.load(CACHE); X, y, g = d['X'], d['y'], d['g']
    mk = lambda: HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, class_weight='balanced', random_state=0)
    score = np.zeros(len(y))
    for tr, te in GroupKFold(5).split(X, y, g): score[te] = mk().fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]
    conf = [np.max(score[g == t]) / score[g == t].sum() for t in np.unique(g)]
    m = mk().fit(X, y)
    pickle.dump(dict(model=m, sure=float(np.percentile(conf, 75)), max_bars=MAX_BARS,
                     conf_pct={str(q): float(np.percentile(conf, 100 - q)) for q in (25, 50, 75)}),
                open(os.path.join(paths.MODELS, 'start_model.pkl'), 'wb'))
    d2 = np.load(CACHE); n = len(np.unique(d2['g']))
    print(f'Détecteur réentraîné sur {n} START validés · seuil « sûr » {np.percentile(conf, 75):.3f}' + (f' · {LAST}' if LAST else ''))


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
