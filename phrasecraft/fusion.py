"""Fusion: allin1 section labels + phrase snapping on the Serato grid + Mixed In Key positions. READ-ONLY.

Does NOT use the user's START to build the result (only to score it).
Steps per track:
  1. Serato grid -> bar(t). allin1 START candidate = first section not intro/start/silence, snapped to nearest bar.
  2. Phrase snap: every allin1 boundary moved to the nearest 8-bar line from that origin if within SNAP8 bars,
     else nearest 4-bar line if within SNAP4, else nearest bar.
  3. MIK: if a MIK cue is within MIK_TOL bars of a boundary, take the MIK position (snapped to bar).
  4. Merge consecutive sections with the same label.
Usage: .venv/bin/python fusion.py test20/tracks.json [--detail]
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
SNAP8, SNAP4, MIK_TOL = 1.5, 1.0, 2.0
USE_MIK = os.environ.get('USE_MIK') == '1'  # MIK snapping made START worse on test20 (12/20 vs 15/20): off by default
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


def fuse(p, a, mik):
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
    mik_bars = [bar(c['t']) for c in (mik or {}).get('cues', [])]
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
        if USE_MIK and mik_bars and s is not body[0]:
            m = min(mik_bars, key=lambda x: abs(x - b))
            if abs(m - b) <= MIK_TOL:
                nb, src = round(m), 'mik'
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


def main(paths, detail):
    os.makedirs(os.path.join(RES, 'fusion'), exist_ok=True)
    rows = []
    for p in paths:
        a = load(ENGINE, p)
        if a is None:
            continue
        mik = load('mik', p)
        f = fuse(p, a, mik)
        raw = tags.get_raw(p)
        _, beat_at = tags.grid_beat_times(p, raw)
        cues = tags.parse_markers2(raw.get('Serato Markers2'))
        st = [c for c in cues if c['name'].strip().upper() == 'START']
        S = st[0]['ms'] / 1000 if st else None
        b0 = beat_at(S) if S is not None else None
        ubar = lambda t: (beat_at(t) - b0) / 4
        raw_body = [s for s in a['segments'] if s['label'] not in NON_BODY]
        err_raw = ubar(raw_body[0]['start']) if raw_body else None
        err_fus = ubar(f['start_t']) if f else None
        rows.append(dict(name=os.path.basename(p), err_raw=err_raw, err_fus=err_fus, mik=mik is not None))
        json.dump(dict(path=p, id=tid(p), engine=ENGINE, **(f or {})), open(os.path.join(RES, 'fusion', tid(p) + '.json'), 'w'), ensure_ascii=False)
        print(f"\n### {os.path.basename(p)[:70]}   (MIK {'oui' if mik else 'non'})")
        print(f"   START allin1 brut {err_raw:+.1f} mes. | fusion {err_fus:+.1f} mes.")
        if detail and f:
            print('   ' + '  '.join(f"{x['name']}@S{ubar(x['t']):+.0f}{'*' if x['src']=='mik' else ''}" for x in f['sections']))
            print('   tes cues: ' + ', '.join(f"{c['name'] or '-'}@S{ubar(c['ms']/1000):+.0f}" for c in cues))
    e_raw = [abs(r['err_raw']) for r in rows if r['err_raw'] is not None]
    e_fus = [abs(r['err_fus']) for r in rows if r['err_fus'] is not None]
    print(f"\n== {len(rows)} morceaux ==")
    for nm, e in (('allin1 brut', e_raw), ('fusion', e_fus)):
        print(f"{nm:<12} START exact {sum(x < .5 for x in e)}/{len(e)} | à 1 mes. {sum(x <= 1 for x in e)}/{len(e)}"
              f" | à 8 mes. {sum(x <= 8.5 for x in e)}/{len(e)}")


if __name__ == '__main__':
    L = json.load(open(sys.argv[1]))
    main([x['path'] if isinstance(x, dict) else x for x in L], '--detail' in sys.argv)
