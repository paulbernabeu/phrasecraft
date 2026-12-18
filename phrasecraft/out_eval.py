"""Shared reading helpers (READ-ONLY): where a track's analysis lives, the tracks of a Serato crate, and the sections
of a track counted in bars from its START, with the verse -> break relabel by stem energy.

User rule (2026-12-01): OUT sits on the START of a CHORUS (OUT 8), a break-like section = INST/BREAK/BRIDGE/SOLO
(OUT 8 or 16) or the OUTRO; never on a VERSE. Usually 2nd chorus, longer on electro, always < 3 min after START.
Break (user): texture change - no beat, or no vocals with a different beat -> stem energy can relabel a 'verse'.
"""
import hashlib, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'base'))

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
