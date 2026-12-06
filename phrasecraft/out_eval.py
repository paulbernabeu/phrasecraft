"""OUT placement from sections, evaluated on the user's verified OUTs (READ-ONLY).

User rule (2026-12-01): OUT sits on the START of a CHORUS (OUT 8), a break-like section = INST/BREAK/BRIDGE/SOLO
(OUT 8 or 16) or the OUTRO; never on a VERSE. Usually 2nd chorus, longer on electro, always < 3 min after START.
Break (user): texture change - no beat, or no vocals with a different beat -> stem energy can relabel a 'verse'.

Origin = the user's START (exists on every track). Set window = median bars START->OUT of the user's OTHER
verified OUTs in the same set (leave-one-out).
Usage: .venv/bin/python out_eval.py test20/out60.json [--detail]
"""
import glob, hashlib, json, os, re, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'base'))
import tags

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths
ENGINE = os.environ.get('ALLIN1_MODEL', 'harmonix-fold0')
OUT_OK = {'chorus', 'inst', 'break', 'bridge', 'solo', 'outro'}
BREAKLIKE = {'inst', 'break', 'bridge', 'solo'}
DRUMS_DROP, BASS_DROP, VOX_DROP = 6.0, 3.5, 15.0  # dB below track p75: beat+bass drop (stems leak, Blink +40 = -6.4/-4) or no vocals


def tid(p): return hashlib.md5(p.encode('utf8')).hexdigest()[:16]


def result_path(p, engine=None):
    """analysis file of a track; an accented name may come in either Unicode form (NFC / NFD), so the other form is
    tried when this one has none."""
    import unicodedata
    d = os.path.join(paths.RESULTS, engine or ENGINE)
    f = os.path.join(d, tid(p) + '.json')
    if os.path.exists(f): return f
    for form in ('NFC', 'NFD'):
        q = unicodedata.normalize(form, p)
        if q != p and os.path.exists(os.path.join(d, tid(q) + '.json')): return os.path.join(d, tid(q) + '.json')
    return f


def crate_paths(fn, root='/'):
    d = open(fn, 'rb').read(); r = []; i = 0
    while True:
        i = d.find(b'ptrk', i)
        if i < 0: break
        n = int.from_bytes(d[i+4:i+8], 'big'); r.append(root + d[i+8:i+8+n].decode('utf-16-be')); i += 8 + n
    return r


def user_cues(p):
    raw = tags.get_raw(p); cues = tags.parse_markers2(raw.get('Serato Markers2'))
    _, ba = tags.grid_beat_times(p, raw)
    st = [c for c in cues if c['name'].strip().upper() == 'START']
    out = [c for c in cues if c['name'].strip().upper().startswith('OUT')]
    return ba, (st[0]['ms'] / 1000 if st else None), out


def set_medians():
    """bars START->OUT of verified OUTs, per set -> {set: [(path, bars)]}; sets = sub-crates of $PHRASECRAFT_EVAL_ROOT
    (evaluation only: a parent crate whose sub-crates are DJ sets with hand-placed exits)"""
    res = {}; root = os.environ.get('PHRASECRAFT_EVAL_ROOT')
    if not root: return res
    for c in sorted(glob.glob(os.path.join(paths.serato_dir(), 'Subcrates', root + '%%*.crate'))):
        name = os.path.basename(c)[:-6].split('%%')[-1]
        for p in crate_paths(c):
            if not os.path.exists(p): continue
            try: ba, S, outs = user_cues(p)
            except Exception: continue
            o = [x for x in outs if '?' not in x['name']]
            if S is None or not o: continue
            res.setdefault(name, []).append((p, (ba(o[0]['ms'] / 1000) - ba(S)) / 4))
    return res


def sections(r, ba, S, relabel=True):
    """allin1 sections as (bar_from_START snapped, label, label_raw), with energy relabel of verses."""
    b0 = ba(S); bar = lambda t: (ba(t) - b0) / 4
    segs = [s for s in r['segments'] if s['label'] not in ('start', 'end', 'silence')]
    rms = r.get('stem_rms'); hop = r.get('stem_hop', 0.25)
    if rms:
        dr, vo, bs = np.array(rms['drums']), np.array(rms['vocals']), np.array(rms['bass'])
        dref, vref, bref = np.percentile(dr, 75), np.percentile(vo, 75), np.percentile(bs, 75)
    out = []
    for s in segs:
        b = bar(s['start']); n8, n4 = 8 * round(b / 8), 4 * round(b / 4)
        nb = n8 if abs(b - n8) <= 1.5 else n4 if abs(b - n4) <= 1.0 else round(b)
        lab = s['label']
        if relabel and rms and lab == 'verse':
            i0, i1 = int(s['start'] / hop), max(int(s['end'] / hop), int(s['start'] / hop) + 1)
            d, v, ba_ = np.median(dr[i0:i1]), np.median(vo[i0:i1]), np.median(bs[i0:i1])
            if (d < dref - DRUMS_DROP and ba_ < bref - BASS_DROP) or v < vref - VOX_DROP:
                lab = 'break'
        out.append((nb, lab, s['label']))
    return out


def predict(secs, target, lo=8, hi=None):
    """OUT = start of an OUT_OK section (label change) after START, closest to the set's usual length."""
    cand = []; prev = None
    for b, lab, _ in secs:
        if b >= lo and (hi is None or b <= hi) and lab in OUT_OK and lab != prev:
            cand.append((b, lab))
        prev = lab
    if not cand: return None
    return min(cand, key=lambda c: (abs(c[0] - target), -c[0]))


def main(paths, detail):
    meds = set_medians()
    where = {p: s for s, v in meds.items() for p, _ in v}
    rows = []
    for p in paths:
        f = os.path.join(paths.RESULTS, ENGINE, tid(p) + '.json')
        if not os.path.exists(f): continue
        r = json.load(open(f))
        if 'error' in r: continue
        ba, S, outs = user_cues(p)
        o = [x for x in outs if '?' not in x['name']]
        if S is None or not o: continue
        ob = round((ba(o[0]['ms'] / 1000) - ba(S)) / 4)
        others = [b for q, b in meds.get(where.get(p), []) if q != p]
        target = float(np.median(others)) if others else 40.0
        dur_bars = (ba(r['segments'][-1]['end']) - ba(S)) / 4
        old = S and 8 * int((dur_bars - 16) // 8)
        res = {}
        for rl in (False, True):
            secs = sections(r, ba, S, relabel=rl)
            at = [lab for b, lab, _ in secs if b == ob]
            res[rl] = dict(at=at[0] if at else None, pred=predict(secs, target, hi=None))
        rows.append(dict(name=os.path.basename(p), ob=ob, oname=o[0]['name'], target=target, old=old, res=res,
                         secs=sections(r, ba, S, True)))
        if detail:
            x = res[True]
            print(f"{os.path.basename(p)[:50]:<51} {o[0]['name']:<7}@{ob:<4} section: {str(res[False]['at']):<7}->{str(x['at']):<7}"
                  f" | règle {x['pred']} (cible {target:.0f}) | ancienne {old}")
            print('      ' + ' '.join(f"{lab[:5]}{'*' if lab != raw else ''}@{b}" for b, lab, raw in rows[-1]['secs']))
    n = len(rows)
    if not n: print('rien'); return
    for rl, nm in ((False, 'étiquettes allin1'), (True, 'allin1 + énergie')):
        on_ok = sum(r['res'][rl]['at'] in OUT_OK for r in rows)
        on_verse = sum(r['res'][rl]['at'] == 'verse' for r in rows)
        on_none = sum(r['res'][rl]['at'] is None for r in rows)
        hit = sum(r['res'][rl]['pred'] is not None and r['res'][rl]['pred'][0] == r['ob'] for r in rows)
        near = sum(r['res'][rl]['pred'] is not None and abs(r['res'][rl]['pred'][0] - r['ob']) <= 8 for r in rows)
        print(f"\n[{nm}] {n} OUT validés : sur début CHORUS/INSTRU/BREAK/OUTRO {on_ok} | sur VERSE {on_verse} | pas de frontière {on_none}")
        print(f"   règle sections : OUT exact {hit}/{n} ({hit/n:.0%}) | à 8 mes. près {near}/{n}")
    old = sum(r['old'] == r['ob'] for r in rows)
    print(f"   ancienne règle (depuis la fin) : OUT exact {old}/{n} ({old/n:.0%})")


if __name__ == '__main__':
    L = json.load(open(sys.argv[1]))
    main([x['path'] if isinstance(x, dict) else x for x in L], '--detail' in sys.argv)
