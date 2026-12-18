"""Continuous learning of the START detector (PhraseCraft learns the user's own choices).

Examples
  - user  : every analysed track of the user's library whose cues hold a validated 'START' (chosen, placed, moved
            or validated in PhraseCraft, or set in Serato). An unvalidated 'START ?' never counts.
  - base  : examples shipped with the app (models/start_base.npz: features + anonymous track ids, no names) so a
            new user starts from a good detector; base rows of tracks the user also has are skipped.
Training  user rows weigh more when the user has few examples (w = max(1, 0.5 * n_base / n_user)).
Guard     the new detector is adopted only if its cross-validated accuracy on the user's tracks is at least the
          current detector's accuracy on the user's NEW examples (unseen by it), minus 3 points of noise.
          The previous detector is kept (revert). History in Modèles/historique.json.
Usage     .venv/bin/python learn.py [--force]      prints one summary line (read by the app)
          .venv/bin/python learn.py --revert | --counts | --make-base
"""
import glob, hashlib, json, os, pickle, re, sys, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), 'base')]
import paths, tags
import start_eval as SE

BASE = os.path.join(HERE, 'models', 'start_base.npz')
CACHE = os.path.join(paths.MODELS, 'start_cache.pkl')
HIST = os.path.join(paths.MODELS, 'historique.json')
MODEL = os.path.join(paths.MODELS, 'start_model.pkl')
PREV = os.path.join(paths.MODELS, 'start_model.precedent.pkl')
EVERY = 25                      # automatic retraining after this many new validated STARTs
ENGINE = os.environ.get('ALLIN1_MODEL', 'harmonix-fold0')


def tid(p): return hashlib.md5(p.encode('utf8')).hexdigest()[:16]


def history():
    try: return json.load(open(HIST))
    except (OSError, ValueError): return []


def _analysed():
    """(path, result file) of every analysed track (path read from the head of the result json)."""
    for f in glob.glob(os.path.join(paths.RESULTS, ENGINE, '*.json')):
        with open(f, 'rb') as fh: head = fh.read(600).decode('utf8', 'ignore')
        m = re.search(r'"path": "((?:[^"\\]|\\.)*)"', head)
        if m and '"error"' not in head: yield json.loads('"' + m.group(1) + '"'), f


def scan(build=True):
    """-> ({tid: (X, y, bars)}, pending 'START ?' count). Features cached per track (result + START position)."""
    try: cache = pickle.load(open(CACHE, 'rb'))
    except (OSError, ValueError, EOFError): cache = {}
    ex, pending, dirty = {}, 0, False
    scan.validated = 0
    for p, f in _analysed():
        if not os.path.exists(p): continue
        try:
            raw = tags.get_raw(p); cues = tags.parse_markers2(raw.get('Serato Markers2'))
        except Exception: continue
        names = [c['name'].strip().upper() for c in cues]
        if 'START ?' in names: pending += 1
        st = [c for c in cues if c['name'].strip().upper() == 'START']
        if not st: continue
        scan.validated += 1
        t = tid(p); key = (os.path.getmtime(f), st[0]['ms'], SE.VERSION)     # features of another version: redone
        if t in cache and cache[t][0] == key: X, bars, kS = cache[t][1:]
        elif build:
            try:
                _, ba = tags.grid_beat_times(p, raw); r = json.load(open(f))
                kS = round(ba(st[0]['ms'] / 1000) / 4); X, bars = SE.features(r, ba)
            except Exception: continue
            cache[t] = (key, X, bars, kS); dirty = True
        else: continue
        if len(bars) and kS in set(bars.tolist()): ex[t] = (X, bars == kS, bars)
    if dirty:
        with open(CACHE + '.part', 'wb') as fh: pickle.dump(cache, fh)
        os.replace(CACHE + '.part', CACHE)
    return ex, pending


def counts():
    """cheap: validated STARTs now vs at the last training, pending 'START ?' (no feature extraction)."""
    n, pending = 0, 0
    for p, f in _analysed():
        try: names = [c['name'].strip().upper() for c in tags.parse_markers2(tags.get_raw(p).get('Serato Markers2'))]
        except Exception: continue
        n += 'START' in names; pending += 'START ?' in names
    h = [x for x in history() if 'n_user' in x]
    last = (h[-1].get('validated', h[-1]['n_user'])) if h else 0       # same measure as n: tracks with a 'START'
    return dict(validated=n, since_last=max(0, n - last), every=EVERY, pending=pending)


def _acc(score, g, y, bars):
    """per-track exact / within-4-bars accuracy, and accuracy of the most confident quarter."""
    ex = w4 = 0; conf = []
    for t in np.unique(g):
        i = np.where(g == t)[0]; s = score[i]; k = np.argmax(s)
        e = abs(int(bars[i][k]) - int(bars[i][y[i]][0])); ex += e == 0; w4 += e <= 4
        conf.append((s[k] / s.sum(), e == 0))
    n = len(np.unique(g)); conf.sort(reverse=True, key=lambda c: c[0]); q = conf[:max(1, n // 4)]; q2 = conf[:max(1, n // 2)]
    cs = [c for c, _ in conf]
    return dict(exact=ex / n, within4=w4 / n, sure=sum(c for _, c in q) / len(q), half=sum(c for _, c in q2) / len(q2), n=n,
                sure_thr=float(np.percentile(cs, 75)) if cs else 0.27,
                conf_pct={str(k): float(np.percentile(cs, 100 - k)) for k in (25, 50, 75)} if cs else None)


def _model():
    return SE.make_model()


def train(force=False):
    from sklearn.model_selection import GroupKFold
    ex, pending = scan()
    tids = sorted(ex); n_user = len(tids)
    Xu = np.vstack([ex[t][0] for t in tids]) if tids else np.zeros((0, SE.N_FEATURES))
    yu = np.concatenate([ex[t][1] for t in tids]) if tids else np.zeros(0, bool)
    bu = np.concatenate([ex[t][2] for t in tids]) if tids else np.zeros(0)
    gu = np.concatenate([np.full(len(ex[t][2]), i) for i, t in enumerate(tids)]) if tids else np.zeros(0, int)
    try:
        b = np.load(BASE); keep = ~np.isin(b['tids'][b['g']], tids)          # skip base tracks the user has too
        if b['X'].shape[1] != SE.N_FEATURES: raise KeyError('base d’une autre version')
        Xb, yb, gb, bb = b['X'][keep].astype(float), b['y'][keep], b['g'][keep] + 10 ** 6, b['bars'][keep]
    except (OSError, KeyError):
        Xb, yb, gb, bb = np.zeros((0, Xu.shape[1])), np.zeros(0, bool), np.zeros(0, int), np.zeros(0)
    n_base = len(np.unique(gb))
    if n_user < 10 and not n_base: return 'Pas encore assez de START validés pour apprendre (10 minimum).'
    wu = max(1.0, 0.5 * n_base / max(n_user, 1))
    X, y, g = np.vstack([Xu, Xb]), np.concatenate([yu, yb]), np.concatenate([gu, gb])
    w = np.concatenate([np.full(len(yu), wu), np.ones(len(yb))])
    # cross-validation on the user's tracks (base always in training)
    cv = None
    if n_user >= 10:
        score = np.zeros(len(yu))
        for tr, te in GroupKFold(min(5, n_user)).split(Xu, yu, gu):
            m = _model().fit(np.vstack([Xu[tr], Xb]), np.concatenate([yu[tr], yb]),
                             sample_weight=np.concatenate([np.full(len(tr), wu), np.ones(len(yb))]))
            score[te] = m.predict_proba(Xu[te])[:, 1]
        cv = _acc(score, gu, yu, bu)
    # current detector on the user's NEW examples (never seen by it)
    cur = None
    try:
        old = pickle.load(open(MODEL, 'rb'))
        if not SE.usable(old): raise ValueError('détecteur d’une version précédente : remplacé sans comparaison')
        seen = set(old.get('tids', []))
        if not seen:                      # detectors made before learn.py: they learnt on the evaluation cache's tracks
            src = os.path.join(paths.MODELS, 'start_features.npz')
            seen = {tid(str(p)) for p in np.load(src)['paths']} if os.path.exists(src) else set(tids)
        new = [i for i, t in enumerate(tids) if t not in seen]
        if len(new) >= 5:
            sel = np.isin(gu, new); cur = _acc(old['model'].predict_proba(Xu[sel])[:, 1], gu[sel], yu[sel], bu[sel])
    except (OSError, ValueError, EOFError):
        old = None
    adopt = force or old is None or cv is None or cur is None or cv['exact'] >= cur['exact'] - 0.03
    entry = dict(date=time.strftime('%Y-%m-%d %H:%M'), n_user=n_user, validated=scan.validated, n_base=n_base, pending=pending,
                 exact=cv and round(cv['exact'], 3), within4=cv and round(cv['within4'], 3), sure=cv and round(cv['sure'], 3),
                 half=cv and round(cv['half'], 3),
                 current_on_new=cur and round(cur['exact'], 3), adopted=bool(adopt))
    if adopt:
        m = _model().fit(X, y, sample_weight=w)
        if os.path.exists(MODEL): os.replace(MODEL, PREV)
        thr = cv['sure_thr'] if cv else 0.27
        pct = (cv or {}).get('conf_pct') or {'25': thr, '50': thr * 0.82, '75': thr * 0.68}
        with open(MODEL + '.part', 'wb') as fh:
            pickle.dump(dict(model=m, version=SE.VERSION, sure=thr, max_bars=SE.MAX_BARS, tids=tids, date=entry['date'],
                             conf_pct=pct), fh)
        os.replace(MODEL + '.part', MODEL)
    h = history(); h.append(entry); paths.save_json(HIST, h, indent=1)
    pct = lambda v: f'{v * 100:.0f} %' if v is not None else '—'
    if not adopt:
        return (f'Détecteur gardé : le nouveau ({pct(cv["exact"])}) ne fait pas mieux que l’actuel sur tes nouveaux '
                f'START ({pct(cur["exact"])}).')
    before = h[-2]['exact'] if len(h) > 1 and h[-2].get('exact') is not None else None
    return (f'Détecteur réentraîné sur {n_user} START à toi' + (f' (+ {n_base} de base)' if n_base else '') +
            (f' : {pct(before)} → {pct(cv["exact"])} de START justes' if before is not None and cv else
             f' : {pct(cv["exact"])} de START justes' if cv else '') + '.')


def has_prev():
    """a previous detector that this version can use (one made by an earlier version cannot)."""
    try:
        with open(PREV, 'rb') as fh: return SE.usable(pickle.load(fh))
    except (OSError, ValueError, EOFError, pickle.UnpicklingError, AttributeError, ImportError): return False


def revert():
    if not has_prev(): return 'Pas de détecteur précédent.'
    tmp = MODEL + '.tmp'; os.replace(MODEL, tmp); os.replace(PREV, MODEL); os.replace(tmp, PREV)
    h = history(); h.append(dict(date=time.strftime('%Y-%m-%d %H:%M'), revert=True)); paths.save_json(HIST, h, indent=1)
    return 'Détecteur précédent rétabli.'


def make_base(src=os.path.join(paths.MODELS, 'start_features.npz')):
    """ship the current examples as the base of new installs: features + anonymous ids, no file names."""
    d = np.load(src); ids = np.array([tid(str(p)) for p in d['paths']])
    np.savez_compressed(BASE, X=d['X'].astype(np.float32), y=d['y'], g=d['g'], bars=d['bars'].astype(np.int16), tids=ids)


def seed_cache(src=os.path.join(paths.MODELS, 'start_features.npz')):
    """first run: reuse the evaluation cache (1 206 tracks) so the first retraining is fast."""
    if os.path.exists(CACHE) or not os.path.exists(src): return
    d = np.load(src); cache = {}
    if d['X'].shape[1] != SE.N_FEATURES: return          # made by an older version: features are recomputed
    for i, p in enumerate(d['paths']):
        p = str(p); f = os.path.join(paths.RESULTS, ENGINE, tid(p) + '.json')
        if not os.path.exists(f): continue
        try: st = [c for c in tags.parse_markers2(tags.get_raw(p).get('Serato Markers2')) if c['name'].strip().upper() == 'START']
        except Exception: continue
        if not st: continue
        sel = d['g'] == i; bars = d['bars'][sel].astype(int); kS = int(bars[d['y'][sel]][0])
        cache[tid(p)] = ((os.path.getmtime(f), st[0]['ms'], SE.VERSION), d['X'][sel], bars, kS)
    pickle.dump(cache, open(CACHE, 'wb'))


if __name__ == '__main__':
    paths.ensure()
    if '--make-base' in sys.argv: make_base(); print('base écrite :', BASE)
    elif '--revert' in sys.argv: print(revert())
    elif '--counts' in sys.argv: print(json.dumps(counts()))
    else: seed_cache(); print(train(force='--force' in sys.argv))
