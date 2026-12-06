"""Write OUT1/OUT2/OUT3... cues on every likely exit point after START (user picks one live).

Rules (user, 2026-12-01):
  - exits only at the START of a CHORUS, a break-like part (INSTRU/BREAK/BRIDGE/SOLO) or the OUTRO, never a verse;
    a 'verse' with no beat or no vocals (stem energy) counts as a BREAK;
  - candidates from START+MIN_BARS to START+MAX_S seconds, in time order -> OUT1, OUT2, ...;
  - name "OUT<n> <SECTION>" (+ " 16" when a break-like part lasts >= 12 bars, i.e. next track's 16 BARS fits);
  - KEEP only the countdown ("n BARS") and START; every other cue on the pads after START (old OUT, MIK,
    lime section cues, unnamed/personal cues) may be replaced. Personal cues are listed in the dry run.
Source: results/<ALLIN1_MODEL>/<id>.json (allin1 + stem_rms), origin = the user's START cue on the Serato grid.
Dry run by default. --write applies (Serato must be closed) and saves a byte-exact backup (patches.json).
Usage: .venv/bin/python write_outs.py LIST.json [--write] [--backup DIR]
"""
import json, math, os, re, struct, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'base'))
import tags
import out_eval as E
from fusion import invert
from write_sections import split_entries, cname, cms, cue, make_patch, is_mik

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths
COLOR = 'cc00cc'            # palette v2: OUT* magenta
MIN_BARS, MAX_S = 16, 300   # S+8 often = the chorus right after START (0:15): wastes a pad; pads fill in time
# order so late exits (long house tracks: Spiller +100/+125) only appear when pads are left
BLK_DRUMS, BLK_BASS, BLK_BASS_ONLY = 6.0, 3.0, 12.0   # 4-bar block = break if beat+bass drop, or bass gone
NAMES = {'chorus': 'CHORUS', 'inst': 'INSTRU', 'break': 'BREAK', 'bridge': 'BRIDGE', 'solo': 'SOLO', 'outro': 'OUTRO'}


def keep(name):
    """Kept: countdown, START and named personal cues (user 2026-12-02). Replaced: old OUT, MIK, unnamed, sections, exits."""
    u = name.strip().upper()
    return u in ('START', 'START ?') or re.fullmatch(r'\d+ ?BARS?', u) is not None or kind(name) == 'PERSO'


def kind(name):
    u = name.strip().upper()
    if not u: return 'sans nom'
    if is_mik(u): return 'MIK'
    if u in {'VERSE', 'CHORUS', 'INSTRU', 'BREAK', 'BRIDGE', 'SOLO', 'OUTRO', 'INTRO'}: return 'section'
    import cuenames
    if cuenames.is_exit(u): return 'OUT'                      # our exits, in any language
    return 'PERSO'


FALLBACK_MIN_BARS = 4    # the fallback exit is never closer than this to the START


def candidates(r, ba, S):
    secs = E.sections(r, ba, S, relabel=True)
    b0 = ba(S); time_of = invert(ba, r['segments'][-1]['end'])   # phrases counted from the user's START (may sit off a bar line on purpose)
    out = []; prev = None
    for i, (b, lab, raw) in enumerate(secs):
        nxt = next((4 * round(x[0] / 4) for x in secs[i+1:] if x[1] != lab), None)
        b = 4 * round(b / 4)                # user's OUTs always sit on a 4-bar phrase from START
        if out and b == out[-1]['b']: prev = lab; continue
        if b >= MIN_BARS and lab in E.OUT_OK and lab != prev:
            t = time_of(b0 + 4 * b)
            if t - S <= MAX_S:
                ln = (nxt - b) if nxt is not None else None
                out.append(dict(b=b, label=lab, t=t, len=ln))
        prev = lab
    out += energy_breaks(r, time_of, b0, S)
    out.sort(key=lambda c: c['b'])
    # an allin1 break-like start within 4 bars of an audio break -> trust the audio position (DJ Island 36->40)
    res = []
    for c in out:
        if c.get('src') == 'audio':
            near = [x for x in res if abs(x['b'] - c['b']) <= 4 and x['label'] in E.BREAKLIKE | {'break'}]
            if near:
                near[0].update(b=c['b'], t=c['t'], len=c['len'], label='break'); continue
            if any(x['b'] == c['b'] for x in res): continue
        elif any(abs(x['b'] - c['b']) <= 4 and x.get('src') == 'audio' and c['label'] in E.BREAKLIKE for x in res):
            continue
        res.append(c)
    return res


def energy_breaks(r, time_of, b0, S):
    """Breaks heard in the stems (allin1 often misses them): 4-bar blocks from START where the beat and the bass
    drop, or the bass is gone (BigXthaPlug +24, Tropkillaz +24, Spiller +120)."""
    import numpy as np
    rms = r.get('stem_rms'); hop = r.get('stem_hop', 0.25)
    if not rms: return []
    dr, bs = np.array(rms['drums']), np.array(rms['bass'])
    dref, bref = np.percentile(dr, 75), np.percentile(bs, 75)
    end = r['segments'][-1]['end']; flags = []
    k = 0
    while True:
        t0, t1 = time_of(b0 + 4 * k * 4), time_of(b0 + 4 * (k + 1) * 4)
        if t1 >= end - 1 or t0 - S > MAX_S: break
        i0, i1 = int(t0 / hop), max(int(t1 / hop), int(t0 / hop) + 1)
        d, b = dref - np.median(dr[i0:i1]), bref - np.median(bs[i0:i1])
        flags.append((d >= BLK_DRUMS and b >= BLK_BASS) or b >= BLK_BASS_ONLY)
        k += 1
    out = []
    for k, f in enumerate(flags):
        if f and (k == 0 or not flags[k - 1]) and 4 * k >= MIN_BARS:
            n = 1
            while k + n < len(flags) and flags[k + n]: n += 1
            if n >= 2:      # >= 8 bars: 4-bar dips are fills/stops (Estelle), they would eat the pads
                out.append(dict(b=4 * k, label='break', t=time_of(b0 + 16 * k), len=4 * n, src='audio'))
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
    start = [e for e in cues.values() if cname(e[1]).strip().upper() in ('START', 'START ?')]   # 'START ?' = auto (app)
    if not start: raise ValueError('pas de START')
    start_pad = start[0][1][1]; S = cms(start[0][1]) / 1000
    # a magenta cue is always PhraseCraft's own (whatever its name: structure 'COUP16', 'BRK 29'...): replaceable.
    # Before the START, our old cues (structure written when the track had no START) are removed (recette 2026-12-06)
    from write_structure import ours
    stale = [i for i in range(0, start_pad) if i in cues and ours(cues[i][1])]
    free = [i for i in range(start_pad + 1, 8) if i not in cues or not keep(cname(cues[i][1])) or ours(cues[i][1])]
    kept_ms = [cms(e[1]) for i, e in cues.items() if i not in free]
    ch = []
    for i in free:
        if i in cues:
            n = cname(cues[i][1]); k = kind(n)
            pass
    chosen = []
    for c in candidates(r, ba, S):
        ms = int(round(c['t'] * 1000))
        if any(abs(ba(ms / 1000) - ba(x / 1000)) < 1.01 for x in kept_ms): continue
        chosen.append(c)
        if len(chosen) == len(free): break
    if not chosen and free:
        # FALLBACK (user 2026-12-06): nothing found (short edit, a cappella, only verses) -> one exit 8 bars before the
        # end, on a 4-bar phrase from START, so the track always has a way out ('FIN 8')
        end = r['segments'][-1]['end']; b0 = ba(S)
        nb = (ba(end) - b0) / 4
        b = 4 * math.floor((nb - 8) / 4)
        if b >= FALLBACK_MIN_BARS:
            t = invert(ba, end)(b0 + 4 * b)
            if not any(abs(ba(t) - ba(x / 1000)) < 1.01 for x in kept_ms):
                chosen = [dict(b=b, label='outro', t=t, len=8, src='secours')]
    newcues = {}
    for k, (pad, c) in enumerate(zip(free, chosen), 1):
        # short names (<= 7 chars, readable on pads; magenta color = exit): CHORUS, BREAK16, INST16...
        import cuenames
        long16 = c['label'] in E.BREAKLIKE and c['len'] and c['len'] >= 12
        name = cuenames.exit_name(c['label'], long16)            # in the language chosen by the user
        ms = int(round(c['t'] * 1000))
        newcues[pad] = cue(pad, ms, COLOR, name)
        m, s = divmod(c['t'] - S, 60)
        ch.append(f'pad{pad+1} {name:<16} S+{c["b"]:<3} ({int(m)}:{int(s):02d} après START, section {c["len"]} mes.)')
    if not chosen: raise ValueError('aucune sortie trouvée : morceau laissé intact')
    if stale: ch.append('retirés (ancienne structure avant le START) : ' + ', '.join(cname(cues[i][1]) for i in stale))
    return make_patch(fp, raw, m2, text, payload, head, ents, tail, stale + free, newcues, ch)


if __name__ == '__main__':
    L = json.load(open(sys.argv[1])); paths = [x['path'] if isinstance(x, dict) else x for x in L]
    WRITE = '--write' in sys.argv
    bk = sys.argv[sys.argv.index('--backup') + 1] if '--backup' in sys.argv else \
        os.path.join(paths.BACKUPS, 'sorties-' + time.strftime('%Y%m%d-%H%M'))
    plans = []; errors = []
    for fp in paths:
        try:
            pt, ch, expect = plan(fp); plans.append((fp, pt, expect))
            print(os.path.basename(fp)[:70]); [print('   ', c) for c in ch]
        except Exception as ex:
            errors.append((fp, str(ex))); print('ERREUR', os.path.basename(fp)[:60], '-', ex)
    print(f'\n{len(plans)} fichiers prêts, {len(errors)} erreurs')
    if WRITE:
        assert subprocess.run(['pgrep', '-x', 'Serato DJ Pro'], capture_output=True).returncode != 0, 'Serato ouvert : ferme-le'
        os.makedirs(bk, exist_ok=True); assert not os.path.exists(os.path.join(bk, 'patches.json'))
        json.dump([dict(path=fp, offset=k, orig_hex=o.hex(), new_hex=n.hex()) for fp, pt, _ in plans for k, o, n in pt],
                  open(os.path.join(bk, 'patches.json'), 'w'), ensure_ascii=False, indent=0)
        for fp, pt, expect in plans:
            size = os.path.getsize(fp)
            with open(fp, 'r+b') as f:
                for k, o, n in pt:
                    f.seek(k); assert f.read(len(o)) == o; f.seek(k); f.write(n)
            assert os.path.getsize(fp) == size
            after = tags.parse_markers2(tags.get_raw(fp)['Serato Markers2'])
            assert sorted(c['name'] for c in after) == expect, fp
        print('ÉCRIT et vérifié. Sauvegarde (restauration octet par octet) :', bk)
