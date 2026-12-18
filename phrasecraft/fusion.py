"""Fusion: allin1 section labels + phrase snapping on the Serato grid . READ-ONLY.

Does NOT use the user's START to build the result (only to score it).
Steps per track:
  1. Serato grid -> bar(t). allin1 START candidate = first section not intro/start/silence, snapped to nearest bar.
  2. Phrase snap: every allin1 boundary moved to the nearest 8-bar line from that origin if within SNAP8 bars,
     else nearest 4-bar line if within SNAP4, else nearest bar.
  3. Merge consecutive sections with the same label.
"""
import hashlib, json, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'base'))
import tags

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths
RES = paths.RESULTS
ENGINE = os.environ.get('ALLIN1_MODEL', 'harmonix-fold0')
SNAP8, SNAP4 = 1.5, 1.0
NON_BODY = {'start', 'intro', 'end', 'silence'}
NAMES = {'intro': 'Intro', 'verse': 'Verse', 'chorus': 'Chorus', 'bridge': 'Bridge', 'inst': 'Inst',
         'solo': 'Solo', 'break': 'Break', 'outro': 'Outro'}


def tid(p):
    return hashlib.md5(p.encode('utf8')).hexdigest()[:16]


def load(engine, p):
    from out_eval import result_path
    f = result_path(p, engine)
    if not os.path.exists(f):
        return None
    r = json.load(open(f))
    return None if 'error' in r else r


def invert(beat_at, dur):
    """bar-index (absolute, from file start) -> seconds, by interpolation of the grid."""
    # the grid is piecewise linear in time: sampled every 50 ms the interpolation is exact except inside the few
    # intervals holding a tempo change, where it is off by far less than a millisecond (10x faster than 5 ms)
    tt = np.arange(0, dur + 1, 0.05)
    bb = np.array([beat_at(t) for t in tt])
    return lambda beat: float(np.interp(beat, bb, tt))


def fuse(p, a):
    raw = tags.get_raw(p)
    _, beat_at = tags.grid_beat_times(p, raw)
    if beat_at is None: raise ValueError('pas de grille Serato : analyse le morceau dans Serato (grille) avant d’écrire')
    segs = [s for s in a['segments'] if s['label'] not in ('end', 'start', 'silence')]
    if segs:
        segs[0] = dict(segs[0], start=0.0)  # first real section starts the file
    dur = a['segments'][-1]['end']
    time_of = invert(beat_at, dur)
    body = [s for s in segs if s['label'] not in NON_BODY]
    if not body:
        return None
    # START snapped to a Serato bar line (user STARTs are always on grid bars); ±0.1 bar around half-bar -> later bar
    import math
    origin_beat = 4 * math.floor(beat_at(body[0]['start']) / 4 + 0.6)  # allin1 tends to start sections early (pickups)
    bar = lambda t: (beat_at(t) - origin_beat) / 4
    out = []
    for s in segs:
        b = bar(s['start'])
        if s['start'] < 0.5:
            # first section (start of the file): on the grid's first bar line at or after 0:00 (user 2026-12-06:
            # 'le tout premier doit être aligné sur la grille'), not on the nearest beat (e.g. beat -1)
            kb = 4 * math.ceil(beat_at(0.0) / 4 - 0.02)
            out.append(dict(label=s['label'], bar=(kb - origin_beat) / 4, src='debut')); continue
        n8, n4 = 8 * round(b / 8), 4 * round(b / 4)
        if abs(b - n8) <= SNAP8:
            nb, src = n8, 'snap8'
        elif abs(b - n4) <= SNAP4:
            nb, src = n4, 'snap4'
        else:
            nb, src = round(b), 'bar'
        out.append(dict(label=s['label'], bar=nb, src=src))
    # nothing before the first bar line of the file (a section snapped earlier would sit before 0:00)
    first = [x['bar'] for x in out if x['src'] == 'debut']
    if first:
        for x in out:
            if x['bar'] < first[0]: x['bar'] = first[0]
    # sort, dedupe same position, merge same consecutive labels
    out.sort(key=lambda x: (x['bar'], x['src'] != 'debut'))
    merged = []
    for x in out:
        if merged and (x['bar'] == merged[-1]['bar']):
            # a real section boundary wins over the 'start of file' one; a body section over intro/silence
            if merged[-1]['src'] == 'debut' or (merged[-1]['label'] in NON_BODY and x['label'] not in NON_BODY):
                merged[-1] = x
            continue
        if merged and x['label'] == merged[-1]['label']:
            continue
        merged.append(x)
    for x in merged:
        x['t'] = max(0.0, round(time_of(origin_beat + 4 * x['bar']), 3))
        x['name'] = NAMES.get(x['label'], x['label'].title())
    start = next(x for x in merged if x['label'] not in NON_BODY)
    return dict(sections=merged, start_t=start['t'], origin_beat=origin_beat)
