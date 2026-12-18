"""Full structure cues for tracks WITHOUT BARS/START (background music, blind tests…), rules of 2026-12-05.

  - pads 1..8 in time order, one cue per section change: INTRO, COUP n, REF n, PONT n, BRK n, INS n, SOLO n, FIN n
    (n = section length in bars; name <= 6 chars like the exits: REF 16, COUP16);
  - two modes (setting 'replace_cues', chosen when writing):
      keep (default): only PhraseCraft's own previous cues are replaced, every other cue (named or not, placed by
        the user or by another tool) is kept and only the free pads are used;
      replace: every cue is replaced, except START and the n BARS countdown (the anchor of the exits).
    A section within 1 beat of a kept cue is skipped;
  - > 8 sections: the first ones; color magenta cc00cc;
  - sections = allin1 (fusion.fuse: phrase snap 8/4 bars on the Serato grid) + verse->break relabel by stem energy.
Plans only: the app writes them (app/engine.py, backup + verification).
"""
import json, os, re, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'base'))
import tags
import out_eval as E
from fusion import fuse
from write_sections import split_entries, cname, cms, cue, make_patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
COLOR = 'cc00cc'
SHORT = {'intro': 'INTRO', 'verse': 'COUP', 'chorus': 'REF', 'bridge': 'PONT', 'break': 'BRK', 'inst': 'INS',
         'solo': 'SOLO', 'outro': 'FIN'}
REPLACE_ALL = False     # app setting 'replace_cues': every cue but START / countdown is replaceable
MIN_LEN = 4   # bars: shorter sections are absorbed by the previous one


def ours(e):
    """our own magenta structure/exit cue (the user's 'intro'/'INTRO' cues have another color: kept)"""
    u = cname(e).strip().upper()
    import cuenames
    return e[7:10].hex() == COLOR and cuenames.is_ours_name(u)          # our names in any language


def anchor(e):
    """START and the n BARS countdown: never replaced by a write (the exits are computed from them)."""
    u = cname(e).strip().upper()
    return u in ('START', 'START ?') or re.fullmatch(r'\d+ ?BARS?', u) is not None


def replaceable(e):
    """keep mode: only our own cues (magenta + our names, or an exit name of ours in any colour);
    replace mode: every cue but the anchors."""
    if anchor(e): return False
    import cuenames
    return REPLACE_ALL or ours(e) or cuenames.is_exit(cname(e))


def label_name(lab, n):
    import cuenames
    return cuenames.struct_name(lab, n)                           # in the language chosen by the user


def structure(fp, r):
    f = fuse(fp, r)
    if not f: return []
    secs = [dict(x) for x in f['sections'] if x['label'] in SHORT]
    end = r['segments'][-1]['end']
    raw = tags.get_raw(fp); _, ba = tags.grid_beat_times(fp, raw)
    rms = r.get('stem_rms'); hop = r.get('stem_hop', 0.25)
    if rms:
        dr, vo, bs = (np.array(rms[k]) for k in ('drums', 'vocals', 'bass'))
        dref, vref, bref = (np.percentile(a, 75) for a in (dr, vo, bs))
    for i, s in enumerate(secs):
        if i and s['label'] == 'intro': s['label'] = 'inst'     # allin1 'intro' mid-song (Journey) = instrumental
        t1 = secs[i + 1]['t'] if i + 1 < len(secs) else end
        if rms and s['label'] == 'verse':
            i0, i1 = int(s['t'] / hop), max(int(t1 / hop), int(s['t'] / hop) + 1)
            d, v, b = np.median(dr[i0:i1]), np.median(vo[i0:i1]), np.median(bs[i0:i1])
            if (d < dref - E.DRUMS_DROP and b < bref - E.BASS_DROP) or v < vref - E.VOX_DROP:
                s['label'] = 'break'
    endbar = (ba(end) - f['origin_beat']) / 4
    out = []
    for i, s in enumerate(secs):
        nb = secs[i + 1]['bar'] if i + 1 < len(secs) else endbar
        s['len'] = nb - s['bar']    # 'debut' section: bar is the real (unsnapped) position of 0 s
        if out and (s['len'] < MIN_LEN or s['label'] == out[-1]['label']):
            out[-1]['len'] += s['len']; continue
        out.append(s)
    return out


def plan(fp):
    f = E.result_path(fp)
    if not os.path.exists(f): raise ValueError('pas analysé')
    r = json.load(open(f))
    if 'error' in r: raise ValueError('analyse en erreur')
    raw = tags.get_raw(fp); m2 = raw.get('Serato Markers2')
    if not m2: raise ValueError('pas de Markers2')
    _, ba = tags.grid_beat_times(fp, raw)
    text = m2[2:].split(b'\0')[0].decode('latin1')
    payload = tags._b64(text); head = payload[:2]
    ents, tail = split_entries(payload)
    cues = {e[1][1]: e for e in ents if e[0] == b'CUE'}
    names = [cname(e[1]).strip().upper() for e in cues.values()]
    if 'START' in names or any(re.fullmatch(r'\d+ ?BARS?', n) for n in names):
        raise ValueError('a BARS/START : utiliser write_outs.py')
    free = [i for i in range(8) if i not in cues or replaceable(cues[i][1])]
    if not free: raise ValueError('pads pleins : les 8 pads sont pris par des cues gardés')
    kept_ms = [cms(e[1]) for i, e in cues.items() if i not in free]
    chosen = []
    user_intro = any(cname(e[1]).strip().upper() == 'INTRO' for i, e in cues.items() if i not in free)
    for s in structure(fp, r):
        if s['label'] == 'intro' and user_intro: continue
        ms = int(round(s['t'] * 1000))
        if any(abs(ba(ms / 1000) - ba(x / 1000)) < 1.01 for x in kept_ms): continue
        chosen.append(s)
        if len(chosen) == len([i for i in free if i < 8]): break
    if not chosen: raise ValueError('aucune section : morceau laissé intact')
    while True:     # tag full (many short names replaced by longer ones): drop the last sections
        try: return build(fp, raw, m2, text, payload, head, ents, tail, free, cues, chosen)
        except ValueError as ex:
            if 'pas assez de place' not in str(ex) or len(chosen) <= 1: raise
            chosen = chosen[:-1]


def build(fp, raw, m2, text, payload, head, ents, tail, free, cues, chosen):
    newcues, ch = {}, []
    for pad, s in zip([i for i in free if i < 8], chosen):
        name = label_name(s['label'], int(round(s['len'])))
        ms = int(round(s['t'] * 1000)); newcues[pad] = cue(pad, ms, COLOR, name)
        m, sec = divmod(s['t'], 60)
        ch.append(f'pad{pad+1} {name:<7} {int(m)}:{sec:04.1f}')
    keptn = [cname(e[1]) for i, e in sorted(cues.items()) if i not in free]
    if keptn: ch.append('gardés: ' + ', '.join(keptn))
    return make_patch(fp, raw, m2, text, payload, head, ents, tail, free, newcues, ch)
