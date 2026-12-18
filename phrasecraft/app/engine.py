"""App engine: crates, track status, cue preview, write to Serato, undo. Reuses the validated scripts
(write_outs.plan for tracks with START, write_structure.plan for tracks without BARS/START)."""
import glob, hashlib, json, os, re, subprocess, sys, threading, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # phrasecraft/
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'base'))
os.environ.setdefault('ALLIN1_MODEL', 'harmonix-fold0')
import numpy as np
import tags
import paths
import out_eval as E
import cuenames as CN
import write_outs as WO
import write_structure as WS

paths.ensure()                                    # first: an earlier data folder is moved here
FIRST_RUN = not os.path.exists(paths.SETTINGS)
SERATO = paths.serato_dir()                       # Serato library (auto-detected or chosen in settings)
SUB = os.path.join(SERATO, 'Subcrates')
ROOT = paths.track_root(SERATO)                   # crate paths are relative to this (system drive or volume)
RES = paths.engine_results(E.ENGINE)
AUDIO = ('.mp3', '.flac', '.wav', '.aiff', '.aif', '.m4a', '.mp4', '.ogg')
WRITABLE = ('.mp3', '.flac', '.wav', '.aiff', '.aif')      # analysed + written; the others are listed as not supported
EXIT_COL = 'cc00cc'
NEW_ROOTS = ()      # "Non analysés" = tracks of these crates never analysed; none chosen = every crate


def tid(p): return hashlib.md5(p.encode('utf8')).hexdigest()[:16]
def result_file(p): return E.result_path(p)          # NFC / NFD tolerant


def serato_open():
    return subprocess.run(['pgrep', '-x', 'Serato DJ Pro'], capture_output=True).returncode == 0


# ---------------- crates ----------------
def crates():
    """crates AND smart crates in Serato's own sidebar order (neworder.pref, UTF-16BE '[crate]name' lines, smart
    crates listed there too with '≫≫'); unknown ones at the end."""
    import unicodedata
    nf = lambda x: unicodedata.normalize('NFC', x)
    files = {nf(os.path.basename(f)[:-6]): (os.path.basename(f)[:-6], False) for f in glob.glob(os.path.join(SUB, '*.crate'))}
    files.update({nf(os.path.basename(f)[:-7]): (os.path.basename(f)[:-7], True) for f in glob.glob(os.path.join(SMART, '*.scrate'))})
    try:
        txt = open(os.path.join(os.path.dirname(SUB), 'neworder.pref'), 'rb').read().decode('utf-16-be', 'replace')
        order = [nf(l[7:].strip()) for l in txt.splitlines() if l.startswith('[crate]')]
    except OSError:
        order = []
    keys = [o for o in dict.fromkeys(order) if o in files] + sorted(k for k in files if k not in set(order))
    out, sets = [], {}
    own = {f'{CRATE_ROOT}%%{v}': k for k, v in CHECKS.items()}; st = _crate_state()
    for k in keys:
        name, smart = files[k]
        if smart: continue
        if name in own: sets[name] = set(st[own[name]])             # live content, not Serato's stale copy
        elif name == CRATE_ROOT: sets[name] = set()
        else:
            try: sets[name] = set(E.crate_paths(os.path.join(SUB, name + '.crate'), ROOT))
            except Exception: sets[name] = set()
    for k in keys:
        name, smart = files[k]
        if smart:
            try: n = len(E.crate_paths(os.path.join(SMART, name + '.scrate'), ROOT))
            except Exception: n = 0
        else:       # a parent counts the tracks of its subcrates too (each track once)
            n = len(set().union(*[v for c, v in sets.items() if c == name or c.startswith(name + '%%')]))
        parts = [x.replace('␛␛2f', '/') for x in re.split('%%|≫≫', name)]
        out.append(dict(id=('smart:' if smart else '') + name, parts=parts, n=n, smart=smart))
    return out


SMART = os.path.join(SERATO, 'SmartCrates')


def use_serato(d):
    global SERATO, SUB, SMART, ROOT
    SERATO = d; SUB = os.path.join(d, 'Subcrates'); SMART = os.path.join(d, 'SmartCrates'); ROOT = paths.track_root(d)


def smart_crates():
    """Serato smart crates (.scrate): Serato caches the matching tracks in the file (otrk/ptrk, like a crate)."""
    out = []
    for f in sorted(glob.glob(os.path.join(SMART, '*.scrate'))):
        name = os.path.basename(f)[:-7]
        parts = [x.replace('␛␛2f', '/') for x in name.split('≫≫')]
        try: n = len(E.crate_paths(f))
        except Exception: n = 0
        out.append(dict(id='smart:' + name, parts=parts, n=n, smart=True))
    return out


def crate_file(i):
    if i.startswith('smart:'):
        f = os.path.join(SMART, i[6:] + '.scrate'); base = SMART
    else:
        f = os.path.join(SUB, i + '.crate'); base = SUB
    return f if os.path.isfile(f) and os.path.dirname(os.path.abspath(f)) == base else None


def crate_tracks(ids):
    """tracks of these crates; PhraseCraft's own crates come from its record (never a stale copy Serato wrote back)."""
    seen = {}
    own = {f'{CRATE_ROOT}%%{v}': k for k, v in CHECKS.items()}
    st = _crate_state() if any(i in own for i in ids) else None
    if any(i == CRATE_ROOT or i in own for i in ids): st = _crate_state()
    for i in ids:
        if i == CRATE_ROOT:                                   # root: every PhraseCraft check
            for k, v in CHECKS.items():
                for p in st[k]: seen.setdefault(p, v)
            continue
        if i in own:
            for p in st[own[i]]: seen.setdefault(p, CHECKS[own[i]])
            continue
        f = crate_file(i)
        if f:
            for p in E.crate_paths(f, ROOT): seen.setdefault(p, i.split('%%')[-1].split('≫≫')[-1])
        if not i.startswith('smart:'):                        # a parent crate brings its subcrates' tracks too
            for g in glob.glob(os.path.join(SUB, glob.escape(i) + '%%*.crate')):
                c = os.path.basename(g)[:-6]
                for p in E.crate_paths(g, ROOT): seen.setdefault(p, c.split('%%')[-1])
    return seen


SETTINGS_F = paths.SETTINGS
DEFAULTS = dict(new_roots=list(NEW_ROOTS), serato_dir='',
                exit_min_bars=16,      # first exit at least N bars after START
                exit_max_min=5.0,      # last exit at most N minutes after START
                start_auto='prudent',  # automatic 'START ?' when writing: prudent = top 25 % (~84 % exact), normal = top 50 % (~73 %), off
                complete_countdown=False,   # tracks with a START: add the usual 16/8/4 BARS missing that fit
                replace_cues=False,    # True: a write replaces every cue (START + countdown kept); False: only free pads + our own cues
                serato_crates=True,    # keep the 'PhraseCraft' crates (what to check in Serato) up to date
                lang='fr',             # language of the app: fr | en | es
                cue_lang='fr',         # language of the cue names written (presets in cuenames.py)
                cue_names={},          # the user's own names, {label: base}, over the preset
                cue_names_seen=[],     # names used before a change: cues written with them stay recognised
                guide_pending=False)   # start guide begun but not finished (language chosen, app quit): shown again


def settings():
    try: return {**DEFAULTS, **json.load(open(SETTINGS_F))}
    except (OSError, ValueError): return dict(DEFAULTS)


def save_settings(d):
    cur = settings()
    if 'cue_lang' in d or 'cue_names' in d:            # new cue names: the old ones stay recognised as ours
        old = CN.names(cur)
        if 'cue_names' in d: d = dict(d, cue_names={k: CN.clean(v) for k, v in (d['cue_names'] or {}).items() if k in CN.LABELS and CN.clean(v)})
        if CN.names({**cur, **d}) != old: d = dict(d, cue_names_seen=CN.remember(old))
    cur.update({k: v for k, v in d.items() if k in DEFAULTS})
    if 'lang' in d and d['lang'] not in CHECK_NAMES: cur['lang'] = 'fr'
    json.dump(cur, open(SETTINGS_F, 'w'), ensure_ascii=False, indent=1)
    use_serato(paths.serato_dir()); _cache.clear()
    if 'lang' in d:                                      # the PhraseCraft crates take the new language's names
        _apply_lang(); _st = _crate_state(); _st['pending'] = True; json.dump(_st, open(CRATES_F, 'w'), ensure_ascii=False, indent=0)
        _safe_sync()
    return dict(cur, serato_found=SERATO, serato_candidates=paths.serato_candidates(), cue_presets=CN.PRESETS, cue_current=CN.names(cur))


def new_tracks():
    roots = tuple(settings()['new_roots'])
    cs = [c for c in crates() if not c.get('smart') and c['parts'][0] != CRATE_ROOT]
    ids = [c['id'] for c in cs if roots and c['parts'][0].startswith(roots)]
    if not ids: ids = [c['id'] for c in cs]      # chosen crates absent (other library, none ticked): all the crates
    return {p: s for p, s in crate_tracks(ids).items() if p.lower().endswith(WRITABLE) and os.path.exists(p) and analysis_state(p) != 'ok'}


# ---------------- status ----------------
def analysis_state(p):
    f = result_file(p)
    if not os.path.exists(f): return 'todo'
    with open(f, 'rb') as fh: head = fh.read(800)
    return 'error' if b'"error"' in head else 'ok'


_cache = {}
def status(p, where=''):
    """one row of the track list (cached on file mtime + result mtime)."""
    try: m = (os.path.getmtime(p), os.path.getmtime(result_file(p)) if os.path.exists(result_file(p)) else 0)
    except OSError: return dict(path=p, title=os.path.basename(p), where=where, missing=True)
    if p in _cache and _cache[p][0] == m: return dict(_cache[p][1], where=where)
    row = dict(path=p, title=os.path.splitext(os.path.basename(p))[0], where=where, analysis=analysis_state(p),
               writable=p.lower().endswith(WRITABLE))
    try: raw = tags.get_raw(p) if row['writable'] else {}
    except Exception: raw = {}
    try: cues = tags.parse_markers2(raw.get('Serato Markers2'))
    except Exception: cues = []
    # never analysed in Serato (no grid): PhraseCraft needs Serato's grid to place the cues; the list says so
    row['nogrid'] = row['writable'] and 'Serato BeatGrid' not in raw and 'Serato Tempo Map' not in raw
    names = [c['name'].strip().upper() for c in cues]
    row['start'] = 'START' in names or 'START ?' in names
    row['auto_start'] = 'START ?' in names
    # the user's own named cues; ours (magenta + our names: 'COUP16', 'BRK 29'...) are not 'personal'
    row['perso'] = sum(WO.kind(c['name']) == 'PERSO' and not _is_ours(c) for c in cues)
    row['refused'] = len(refused(p))
    row['bars'] = any(re.fullmatch(r'\d+ ?BARS?', n) for n in names)
    row['mode'] = 'sorties' if row['start'] else ('structure' if not row['bars'] else 'BARS sans START')
    row['written'] = sum(c['color'] == EXIT_COL for c in cues)
    row['ncues'] = len(cues)
    _cache[p] = (m, row)
    return row


def rows(mapping):
    return [status(p, w) for p, w in mapping.items()]


# ---------------- preview / write ----------------
def _apply_settings():
    st = settings()
    WO.MIN_BARS = int(st['exit_min_bars']); WO.MAX_S = float(st['exit_max_min']) * 60
    WS.REPLACE_ALL = bool(st.get('replace_cues'))


# cues the user switched off in the preview: dropped right before the patch is built (all planners go through here)
import struct as _struct, write_sections as _WSEC
_EXCL = {'ms': None}
_make_patch_orig = _WSEC.make_patch


def beat_time(ba, beat, lo=-60.0, hi=7200.0):
    """exact inverse of the grid (beat index -> seconds) by bisection; ba is increasing."""
    for _ in range(60):
        mid = (lo + hi) / 2
        if ba(mid) < beat: lo = mid
        else: hi = mid
    return (lo + hi) / 2


def quantize_ms(ms, ba):
    """like Serato's quantize: the time of the nearest beat of the file's own grid."""
    return int(round(beat_time(ba, round(ba(ms / 1000))) * 1000))


def _make_patch(fp, raw, m2, text, payload, head, ents, tail, free, newcues, ch):
    ex = list(_EXCL['ms'] or []); rf = [] if _EXCL.get('show_refused') else refused(fp)
    if ex or rf:    # switched off for this write (ex: exact) / refused for good (rf: our exits only, within a beat)
        try: _, bx = tags.grid_beat_times(fp, raw)
        except Exception: bx = None
        def off(c):
            ms = _struct.unpack('>i', c[2:6])[0]
            if any(abs(ms - int(x)) <= 5 for x in ex): return True
            if c[7:10].hex() != EXIT_COL: return False          # never the START / countdown
            return any((abs(bx(ms / 1000) - bx(int(x) / 1000)) < 1.0) if bx else abs(ms - int(x)) <= 300 for x in rf)
        newcues = {pad: c for pad, c in newcues.items() if not off(c)}
    # QUANTIZE: every cue written by PhraseCraft sits exactly on a beat of the Serato grid (user's cues never moved)
    try:
        _, ba = tags.grid_beat_times(fp, raw)
        q = {}
        for pad, c in newcues.items():
            ms = _struct.unpack('>i', c[2:6])[0]; nm = max(0, quantize_ms(ms, ba))
            q[pad] = c[:2] + _struct.pack('>i', nm) + c[6:]
        newcues = q
    except Exception:
        pass                         # no grid: positions kept as computed
    return _make_patch_orig(fp, raw, m2, text, payload, head, ents, tail, free, newcues, ch)


WO.make_patch = WS.make_patch = _make_patch


def _plan(p, start=None, exclude=None, show_refused=False):
    """-> (patches, log lines, expected names, mode). start={'k': bar index, 'auto': bool} = START chosen in the app;
    exclude = positions (ms) of proposed cues switched off in the preview; the user's lasting refusals (×) are always
    left out, except for the preview (show_refused) which shows them struck through, with + to put them back."""
    _EXCL['ms'] = exclude or None; _EXCL['show_refused'] = show_refused
    try:
        if not m2_missing(p): return _plan_inner(p, start)
        # no cue zone yet (Serato 5 makes none for a FLAC that never had a cue, even once loaded): planned on a copy in
        # memory holding an empty zone like Serato's; one patch then writes the zone and the cues together
        data = open(p, 'rb').read(); v = with_empty_m2(p, data)
        tags.VIRTUAL[p] = v
        try: pt, ch, expect, mode = _plan_inner(p, start)
        finally: tags.VIRTUAL.pop(p, None)
        return _merged(data, v, pt), ['zone des cues créée'] + ch, expect, mode
    finally: _EXCL['ms'] = None; _EXCL['show_refused'] = False


# ---------------- cues refused by the user (× in the preview): never written again at that place ----------------
REFUS_F = os.path.join(paths.DATA, 'cues-refuses.json')       # {path: [ms, ...]}


def _refus():
    try: return json.load(open(REFUS_F))
    except (OSError, ValueError): return {}


def refused(p):
    return _refus().get(p, [])


def refuse(p, ms, on=True):
    """× (on) / + (off) on a proposed cue: lasting, for every later write of this track."""
    d = _refus(); cur = [x for x in d.get(p, []) if abs(x - int(ms)) > 5]
    if on: cur.append(int(ms))
    if cur: d[p] = sorted(cur)
    else: d.pop(p, None)
    json.dump(d, open(REFUS_F, 'w'), ensure_ascii=False, indent=0)
    return dict(path=p, refused=d.get(p, []))


def _plan_inner(p, start=None):
    _apply_settings()
    try: g = grid_check(p)                     # never place cues on a grid whose beats do not fall on the music
    except Exception: g = None
    if g and g['state'] == 'none': raise ValueError('pas de grille Serato')
    if g and g['state'] in ('redo', 'flex') and not accepted(p, 'grid'):
        raise ValueError('la grille Serato ne colle pas à la musique : refais-la (Lucid) avant d’écrire les cues, '
                         'ou indique « La grille est bonne pour moi »')
    if not p.lower().endswith(WRITABLE): raise ValueError('format non géré pour les cues (mp3/flac/wav/aiff)')
    if analysis_state(p) != 'ok': raise ValueError('pas analysé')
    st = status(p)
    if start and not st['start']: return plan_start(p, int(start['k']), bool(start.get('auto')))
    if start and st['start'] and start.get('move'): return plan_move_start(p, int(start['k']))   # user moved their START
    if st['start'] and settings().get('complete_countdown'):
        kS, miss = missing_countdown(p)
        if miss: return plan_move_start(p, kS)          # same START, countdown completed (16/8/4 that fit)
    if st['start']: return WO.plan(p) + ('sorties',)
    return WS.plan(p) + ('structure',)


def _is_ours(c):
    """a parsed cue written by PhraseCraft (magenta + one of our names, in any language)."""
    return c.get('color') == EXIT_COL and CN.is_ours_name(c['name'])


def _cues_from_patch(p, pt):
    new = getattr(pt, 'm2', None) or pt[0][2]
    if p.lower().endswith('.flac'):
        outer = tags._b64(new.decode('latin1'))
        k = outer.index(b'Serato Markers2\0') + len(b'Serato Markers2\0')
        new = outer[k:]
    return tags.parse_markers2(new)


# ---------------- cue zone (Serato Markers2) created when Serato never made one ----------------
# Serato's own empty zone (COLOR + BPMLOCK, 470 bytes) and its empty legacy Markers_ (MP3 / WAV / AIFF), byte for byte.
M2_EMPTY = (b'\x01\x01AQFDT0xPUgAAAAAEAP///0JQTUxPQ0sAAAAAAQA=').ljust(470, b'\0')
MK_EMPTY = bytes.fromhex('02050000000e' + ('7f7f7f7f7f7f7f7f7f7f007f7f7f7f7f000000000000' * 5)
                         + ('7f7f7f7f7f7f7f7f7f7f007f7f7f7f7f000000000300' * 9) + '077f7f7f')
GEOB_HEAD = b'\x00application/octet-stream\x00\x00'          # latin1, mime, empty file name
NO_ROOM = 'pas de place dans le fichier pour la zone des cues'


class _Created(list):
    """patches of a track whose cue zone is created: m2 = the new zone, as _cues_from_patch reads it."""
    m2 = None


def m2_missing(p):
    return p.lower().endswith(WRITABLE) and os.path.exists(p) and 'Serato Markers2' not in tags.get_raw(p)


def with_empty_m2(p, data):
    """the file's bytes with an empty Serato cue zone added in the room Serato keeps in its tags (FLAC padding block,
    ID3 padding): same size, audio and every other tag untouched."""
    ext = os.path.splitext(p)[1].lower()
    if ext == '.flac': return _flac_add_m2(data)
    if ext == '.mp3':
        if data[:3] != b'ID3': raise ValueError(NO_ROOM + ' (pas de tag ID3)')
        return _id3_add_m2(data, 0)
    import struct
    big = ext != '.wav'; pos = 12; chunks = {}
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]; cs = struct.unpack('>I' if big else '<I', data[pos + 4:pos + 8])[0]
        if cid in (b'id3 ', b'ID3 '): chunks.setdefault(cid, pos + 8)
        pos += 8 + cs + (cs & 1)
    order = (b'id3 ', b'ID3 ') if ext == '.wav' else (b'ID3 ', b'id3 ')      # the chunk tags.get_raw reads
    o = next((chunks[c] for c in order if c in chunks), None)
    if o is None: raise ValueError(NO_ROOM + ' (pas de tag ID3)')
    return _id3_add_m2(data, o)


def _flac_add_m2(data):
    import struct
    from write_sections import encode
    blocks, end = _flac_meta(data)
    vi = [i for i, b in enumerate(blocks) if b[0] == 4]; pi = [i for i, b in enumerate(blocks) if b[0] == 1]
    if len(vi) != 1 or not pi: raise ValueError(NO_ROOM + ' (FLAC sans réserve)')
    val = encode(b'application/octet-stream\0\0Serato Markers2\0' + M2_EMPTY, (False, 72, True))   # Serato 5 style
    blk = blocks[vi[0]][1]
    vl = struct.unpack('<I', blk[:4])[0]; n = struct.unpack('<I', blk[4 + vl:8 + vl])[0]
    item = b'SERATO_MARKERS_V2=' + val.encode()
    q = 8 + vl
    for _ in range(n): q += 4 + struct.unpack('<I', blk[q:q + 4])[0]
    blocks[vi[0]][1] = blk[:4 + vl] + struct.pack('<I', n + 1) + blk[8 + vl:q] + struct.pack('<I', len(item)) + item + blk[q:]
    grow = 4 + len(item); pad = blocks[pi[-1]]
    if len(pad[1]) < grow: raise ValueError(NO_ROOM + f' (réserve FLAC {len(pad[1])} o)')
    pad[1] = b'\0' * (len(pad[1]) - grow)
    meta = b''.join(bytes([(t & 0x7f) | (0x80 if i == len(blocks) - 1 else 0)]) + len(b).to_bytes(3, 'big') + b
                    for i, (t, b) in enumerate(blocks))
    assert len(meta) == end - 4
    return data[:4] + meta + data[end:]


def _id3_add_m2(data, o):
    """add GEOB 'Serato Markers2' (and an empty 'Serato Markers_' if missing) into the padding of the ID3 tag at o."""
    v, flags = data[o + 3], data[o + 5]
    if data[o:o + 3] != b'ID3' or v not in (3, 4) or flags & 0xc0: raise ValueError(NO_ROOM + ' (tag ID3 non géré)')
    size = tags._syncsafe(data[o + 6:o + 10]); body = data[o + 10:o + 10 + size]
    enc = (lambda n: n.to_bytes(4, 'big')) if v == 3 else (lambda n: bytes([(n >> 21) & 0x7f, (n >> 14) & 0x7f, (n >> 7) & 0x7f, n & 0x7f]))
    dec = (lambda b: int.from_bytes(b, 'big')) if v == 3 else tags._syncsafe
    i, descs = 0, set()
    while i + 10 <= len(body) and body[i] != 0:
        fs = dec(body[i + 4:i + 8])
        if body[i:i + 4] == b'GEOB': descs.add(body[i + 10:i + 10 + fs].split(b'\0')[3])
        i += 10 + fs
    add = b''
    for desc, payload in ((b'Serato Markers_', MK_EMPTY), (b'Serato Markers2', M2_EMPTY)):
        if desc in descs: continue
        fr = GEOB_HEAD + desc + b'\0' + payload
        add += b'GEOB' + enc(len(fr)) + b'\0\0' + fr
    if any(body[i:]) or len(body) - i < len(add): raise ValueError(NO_ROOM + f' (réserve ID3 {len(body) - i} o)')
    nbody = body[:i] + add + body[i + len(add):]
    return data[:o + 10] + nbody + data[o + 10 + size:]


def _merged(data, v, pt):
    """the plan made on v (= data + empty zone) as patches of the file as it is now: one block, same size."""
    out = bytearray(v)
    for k, o, n in pt:
        assert out[k:k + len(o)] == o and len(o) == len(n); out[k:k + len(n)] = n
    a = next(i for i in range(len(data)) if data[i] != out[i])
    b = len(data) - next(i for i in range(len(data)) if data[-1 - i] != out[-1 - i])
    res = _Created([(a, data[a:b], bytes(out[a:b]))])
    res.m2 = pt[0][2] if pt else None
    return res


PEAK_HOP = 0.02    # s


def peaks(p):
    """detailed waveform (peak per 20 ms, 0..1), decoded once with afconvert at 4 kHz mono, cached."""
    import soundfile as sf, tempfile
    d = paths.PEAKS; os.makedirs(d, exist_ok=True)
    f = os.path.join(d, tid(p) + '.npy')
    if not os.path.exists(f) or os.path.getmtime(f) < os.path.getmtime(p):
        with tempfile.TemporaryDirectory() as td:
            w = os.path.join(td, 'a.wav')
            subprocess.run(['afconvert', '-f', 'WAVE', '-d', 'LEI16@4000', '-c', '1', p, w], check=True, capture_output=True)
            y, sr = sf.read(w)
        h = int(sr * PEAK_HOP); n = len(y) // h
        pk = np.abs(y[:n * h]).reshape(n, h).max(1)
        pk = np.clip(pk / (np.percentile(pk, 99.5) + 1e-9), 0, 1)
        np.save(f, pk.astype(np.float16))
    pk = np.load(f).astype(float)
    return [round(float(x), 3) for x in pk], PEAK_HOP


def display_sections(r):
    """allin1 sections for display, with the same energy rule as the cues: verse without beat+bass / vocals = break."""
    segs = [dict(s) for s in r['segments'] if s['label'] not in ('start', 'end', 'silence')]
    rms = r.get('stem_rms'); hop = r.get('stem_hop', 0.25)
    if rms:
        dr, vo, bs = (np.array(rms[k]) for k in ('drums', 'vocals', 'bass'))
        dref, vref, bref = (np.percentile(a, 75) for a in (dr, vo, bs))
        for s in segs:
            if s['label'] != 'verse': continue
            i0, i1 = int(s['start'] / hop), max(int(s['end'] / hop), int(s['start'] / hop) + 1)
            d, v, b = np.median(dr[i0:i1]), np.median(vo[i0:i1]), np.median(bs[i0:i1])
            if (d < dref - E.DRUMS_DROP and b < bref - E.BASS_DROP) or v < vref - E.VOX_DROP: s['label'] = 'break'
    out = []
    for s in segs:      # merge consecutive identical labels (one block per part)
        if out and out[-1]['label'] == s['label'] and abs(out[-1]['end'] - s['start']) < 0.5: out[-1]['end'] = s['end']
        else: out.append(s)
    return out


_wav_lock = threading.Lock()
def preview_wav(p):
    """the track decoded exactly like for the analysis (afconvert, 44.1 kHz 16-bit) -> sample-accurate preview playback.
    Small cache of the last 6 tracks in ~/Music/PhraseCraft/.temp/ecoute."""
    d = os.path.join(paths.TMP, 'ecoute'); os.makedirs(d, exist_ok=True)
    f = os.path.join(d, tid(p) + '.wav')
    if not os.path.exists(f) or os.path.getmtime(f) < os.path.getmtime(p):
        tmp = f + f'.{threading.get_ident()}.part.wav'
        subprocess.run(['afconvert', '-f', 'WAVE', '-d', 'LEI16@44100', '-c', '2', p, tmp], check=True, capture_output=True)
        os.replace(tmp, f)
        with _wav_lock:      # keep the last ones (more than the tracks checked at once, so none is removed in use)
            old = [o for o in sorted(glob.glob(os.path.join(d, '*.wav')), key=os.path.getmtime)[:-(CHECK_WORKERS + 6)]
                   if '.part.' not in o]
            for o in old:
                try: os.remove(o)
                except OSError: pass
    return f




def align_sections(secs, ba, dur, cues=()):
    """display sections on the Serato grid, coherent with the cues: each boundary on a bar line (4-bar phrase from
    the START when within 1 bar of one), then onto a START/exit cue within 2 bars; merges what collapses."""
    if not secs or not ba: return secs
    st = [c for c in cues if c['name'].strip().upper() in ('START', 'START ?')]
    kS = round(ba(st[0]['ms'] / 1000) / 4) if st else None
    marks = [round(ba(c['ms'] / 1000) / 4) for c in cues if c['name'].strip().upper() in ('START', 'START ?')
             or c['color'] == EXIT_COL]
    out = []
    for i, s in enumerate(secs):
        if i == 0: out.append(dict(s, start=0.0)); continue
        b = ba(s['start']) / 4; k = round(b)
        if kS is not None:
            r4 = kS + 4 * round((b - kS) / 4)
            if abs(b - r4) <= 1.0: k = r4
        near = [(abs(m - k), m) for m in marks if abs(m - k) <= 2]
        if near: k = min(near)[1]
        t = max(0.0, beat_time(ba, 4 * k))
        if out and t <= out[-1]['start'] + 0.05: out[-1]['label'] = s['label']; continue   # collapsed onto previous
        out.append(dict(s, start=round(t, 3)))
    # every exit cue starts a section of its own kind (BRK -> break...), inserted if allin1 had no boundary there
    for c in cues:
        if c['color'] != EXIT_COL: continue
        kind = CN.label_of(c['name'])                    # 'REF 8' / 'CHOR 8' / 'CORO 8' -> chorus
        if not kind: continue
        t = beat_time(ba, 4 * round(ba(c['ms'] / 1000) / 4))
        hit = [x for x in out if abs(x['start'] - t) < 0.05]
        if hit: hit[0]['label'] = kind
        else: out.append(dict(label=kind, start=round(t, 3))); out.sort(key=lambda x: x['start'])
    merged = []
    for s in out:
        if merged and merged[-1]['label'] == s['label']: continue
        merged.append(s)
    for i, s in enumerate(merged): s['end'] = merged[i + 1]['start'] if i + 1 < len(merged) else dur
    return merged


def preview(p, start=None):
    raw = tags.get_raw(p)
    cur = tags.parse_markers2(raw.get('Serato Markers2')) if p.lower().endswith(WRITABLE) else []
    try: _, ba = tags.grid_beat_times(p, raw)
    except Exception: ba = None
    bar = (lambda ms: max(1, int(np.floor(ba(ms / 1000) / 4 + 0.05)) + 1)) if ba else (lambda ms: None)   # cue within 1/20 bar of a line = that bar
    out = dict(path=p, title=os.path.basename(p), current=[dict(c, bar=bar(c['ms'])) for c in cur])
    if analysis_state(p) == 'ok':
        try: out['grid'] = grid_check(p)
        except Exception as ex: out['grid'] = dict(state='error', why=str(ex))
        r = json.load(open(result_file(p)))
        out['duration'] = r['segments'][-1]['end']; out['bpm'] = r.get('bpm')
        if ba:      # bar lines of the Serato grid: k = bar index (0 = first bar), t = seconds -> START by click, zoom grid
            from fusion import invert
            tof = invert(ba, out['duration'])
            k0, k1 = int(np.ceil(ba(0) / 4)), int(np.floor(ba(out['duration']) / 4))
            out['bars'] = [[k, round(tof(4 * k), 3)] for k in range(k0, k1 + 1)]
            mid = ba(out['duration'] / 2)               # tempo of the Serato grid (what Serato shows), not allin1's
            out['bpm_grid'] = round(60.0 / (beat_time(ba, mid + 1) - beat_time(ba, mid)), 1)
        out['sections'] = display_sections(r)
        try: out['peaks'], out['peak_hop'] = peaks(p)
        except Exception: pass
        rms = r.get('stem_rms')
        if rms:     # energy curve: sum of the 4 stems, 1 point per 0.5 s, 0..1
            hop = r.get('stem_hop', 0.25); k = max(1, int(0.5 / hop))
            e = sum(10 ** (np.array(rms[s]) / 10) for s in ('drums', 'bass', 'vocals', 'other'))
            e = e[:len(e) // k * k].reshape(-1, k).mean(1); db = 10 * np.log10(e + 1e-10)
            lo, hi = np.percentile(db, 5), db.max()
            out['energy'] = [round(float(x), 3) for x in np.clip((db - lo) / (hi - lo + 1e-9), 0, 1)]
            out['energy_hop'] = k * hop
        try: out['checks'] = sorted(track_checks(p))          # why it is in a PhraseCraft crate (guidance in the UI)
        except Exception: out['checks'] = []
        own = [c for c in cur if c['name'].strip().upper() in ('START', 'START ?')]
        if own:
            out['own_start'] = dict(name=own[0]['name'], ms=own[0]['ms'], bar=bar(own[0]['ms']),
                                    k_near=int(round(ba(own[0]['ms'] / 1000) / 4)) if ba else None)
            try: out['start_off_beat'] = start_off_beat(p, cur)
            except Exception: pass
        try:
            if not status(p)['start'] and not status(p)['bars']:
                out['start_proposal'] = start_proposal(p)
            pt, ch, expect, mode = _plan(p, start, show_refused=True)
            out['mode'] = mode
            out['refused'] = refused(p)
            out['proposed'] = [dict(c, bar=bar(c['ms'])) for c in _cues_from_patch(p, pt)]
            out['log'] = [c for c in ch if 'Markers_' not in c]
        except Exception as ex:
            out['plan_error'] = human_error(ex); out['pads_full'] = 'pads pleins' in str(ex)
        out['replace_cues'] = bool(settings().get('replace_cues'))
        if ba and out.get('sections'):     # sections aligned on the grid and on the cues shown (proposed, else current)
            out['sections'] = align_sections(out['sections'], ba, out['duration'], out.get('proposed') or cur)
    if 'checks' not in out:                 # not analysed / analysis failed: still say why it is in a PhraseCraft crate
        try: out['checks'] = sorted(track_checks(p))
        except Exception: out['checks'] = []
    return out


# technical message (engine) -> what the user reads: short, says what to do. First match wins.
_PLAIN = [
    (r'grille Serato ne colle pas', 'La grille Serato ne suit pas la musique. Corrige-la dans Serato, ou indique que la grille te convient.'),
    (r'pas de grille Serato', 'Pas de grille Serato. Analyse le morceau dans Serato, puis recommence.'),
    (r'grille Lucid', 'Grille Lucid : relance Lucid dans Serato.'),
    (r'tempo non régulier', 'Le tempo varie : fais une grille Lucid dans Serato.'),
    (r'grille non recalable|plusieurs marqueurs|plusieurs segments|grille flexible', 'Cette grille ne peut pas être recalée automatiquement. Corrige-la dans Serato.'),
    (r'réserve|padding', 'Pas assez de place dans le fichier pour la nouvelle grille.'),
    (r'place dans le tag', 'Plus de place pour de nouveaux cues dans ce fichier. Retire un ou deux cues dans Serato.'),
    (r'pas de place dans le fichier pour la zone des cues', 'Pas de place dans ce fichier pour ajouter des cues. Dans Serato, pose un cue sur le morceau, ferme Serato, puis recommence.'),
    (r'pas de Markers2', 'Serato n’a pas encore préparé ce morceau. Charge-le une fois dans Serato, puis recommence.'),
    (r'base64|longueur FLAC|trouvé \d+ fois|introuvable|Markers_|ID3 non géré', 'Format de tag inattendu : PhraseCraft préfère ne pas modifier ce fichier.'),
    (r'modifié entre-temps', 'Le fichier a changé pendant l’écriture. Relance l’écriture.'),
    (r'vérification après écriture', 'Les cues relus après l’écriture ne sont pas ceux attendus. Relance l’écriture.'),
    (r'analyse en erreur', 'L’analyse de ce morceau a échoué. Relance l’analyse.'),
    (r'pas analysé', 'Pas encore analysé.'),
    (r'pads pleins', 'Tous les pads sont pris par tes cues. En mode « Garder mes cues », il n’y a rien à écrire.'),
    (r'aucune sortie', 'Aucune sortie trouvée après le START.'),
    (r'aucune section', 'Aucune section trouvée.'),
    (r'format non géré', 'Format non pris en charge. PhraseCraft lit et écrit les MP3, FLAC, WAV et AIFF.'),
    (r'pas de START \? à valider', 'Ce morceau n’a pas de START à valider.'),
    (r'pas de START', 'Ce morceau n’a pas de START.'),
    (r'dossier de sauvegarde invalide', 'Cette sauvegarde est introuvable.'),
]


_TR = {}


def tr(fr, **v):
    """a French message in the app's language (same files as the interface: ui/i18n/<lang>.json, keyed by the
    French text; {name} placeholders). Untranslated: French."""
    lang = settings().get('lang') or 'fr'
    if lang != 'fr':
        f = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ui', 'i18n', lang + '.json')
        try:
            mt = os.path.getmtime(f)
            if _TR.get(lang, (None,))[0] != mt: _TR[lang] = (mt, json.load(open(f)))
            fr = _TR[lang][1].get(fr) or fr
        except (OSError, ValueError): pass
    return fr.format(**v) if v else fr


_LEARN = [      # learn.py's one-line results -> translatable templates
    (r'Pas encore assez de START validés pour apprendre \(10 minimum\)\.', 'Pas encore assez de START validés pour apprendre (10 minimum).'),
    (r'Pas de détecteur précédent\.', 'Pas de détecteur précédent.'),
    (r'Détecteur précédent rétabli\.', 'Détecteur précédent rétabli.'),
    (r'Détecteur gardé : le nouveau \((?P<a>[^)]*)\) ne fait pas mieux que l’actuel sur tes nouveaux START \((?P<b>[^)]*)\)\.',
     'Détecteur gardé : le nouveau ({a}) ne fait pas mieux que l’actuel sur tes nouveaux START ({b}).'),
    (r'Détecteur réentraîné sur (?P<n>\d+) START à toi(?: \(\+ (?P<m>\d+) de base\))? : (?P<a>[^→]*) → (?P<b>.*) de START justes\.',
     'Détecteur réentraîné sur {n} de tes START : {a} → {b} de START justes.'),
    (r'Détecteur réentraîné sur (?P<n>\d+) START à toi.*?(?: : (?P<b>.*) de START justes)?\.',
     'Détecteur réentraîné sur {n} de tes START.'),
]


def tr_learn(msg):
    """learn.py's result line in the app's language."""
    for pat, fr in _LEARN:
        m = re.fullmatch(pat, (msg or '').strip())
        if m: return tr(fr, **{k: v or '' for k, v in m.groupdict().items()})
    return msg


def human_error(ex):
    """errors in plain words, in the app's language (the raw message stays in the logs and in 'raw')."""
    return tr(_human_fr(ex))


def _human_fr(ex):
    import errno
    if isinstance(ex, OSError):
        if ex.errno == errno.ENOSPC: return 'Disque plein. Libère de la place, puis recommence.'
        if ex.errno in (errno.EACCES, errno.EPERM, errno.EROFS): return 'Fichier protégé en écriture.'
        if ex.errno == errno.ENOENT: return 'Fichier introuvable. Il a peut-être été déplacé, ou le disque est débranché.'
    m = str(ex)
    for pat, txt in _PLAIN:
        if re.search(pat, m): return txt
    return m[:1].upper() + m[1:]


def free_gb(path=None):
    import shutil
    return shutil.disk_usage(path or paths.DATA).free / 1e9


def write(files, progress=None, starts=None, auto_sure=False, exclude=None):
    """starts: {path: {'k', 'auto'}} chosen in the preview; auto_sure: 'START ?' on tracks without START/BARS/personal
    cues where the detector is sure (top quarter, ~84 % exact)."""
    if serato_open(): raise RuntimeError('Serato est ouvert : ferme-le avant d’écrire')
    plans, errors = [], []; starts = dict(starts or {})
    for i, p in enumerate(files):
        if progress and i % 20 == 0: progress(i, len(files), 'préparation')
        try:
            if p not in starts and auto_sure and settings().get('start_auto') != 'off':
                st = status(p)
                if not st['start'] and not st['bars'] and not st['perso'] and st['analysis'] == 'ok':
                    sp = start_proposal(p)
                    if sp and sp['sure']: starts[p] = dict(k=sp['cands'][0]['k'], auto=True)
            pt, ch, expect, mode = _plan(p, starts.get(p), (exclude or {}).get(p)); plans.append((p, pt, expect, mode))
        except Exception as ex:
            errors.append(dict(path=p, error=human_error(ex), raw=str(ex)))
    _awaiting_note(errors, [p for p, *_ in plans])
    same = [p for p, pt, _, _ in plans if all(o == n for _, o, n in pt)]      # nothing would change: no write
    plans = [x for x in plans if x[0] not in same]
    if not plans:
        _awaiting_note(errors, files)
        _crates_after(files, errors, progress); return dict(written=0, unchanged=len(same), errors=errors, backup=None)
    bk = paths.new_backup('cues')
    json.dump([dict(path=p, offset=k, orig_hex=o.hex(), new_hex=n.hex(), mode=mode,
                    **(dict(created=True, m2_hex=pt.m2.hex()) if getattr(pt, 'm2', None) else {}))
               for p, pt, _, mode in plans for k, o, n in pt],
              open(os.path.join(bk, 'patches.json'), 'w'), ensure_ascii=False, indent=0)
    done = 0
    for p, pt, expect, mode in plans:
        try:
            size = os.path.getsize(p)
            with open(p, 'r+b') as f:
                for k, o, n in pt:
                    f.seek(k)
                    if f.read(len(o)) != o: raise ValueError('fichier modifié entre-temps')
                for k, o, n in pt:
                    f.seek(k); f.write(n)
            assert os.path.getsize(p) == size
            after = tags.parse_markers2(tags.get_raw(p)['Serato Markers2'])
            if sorted(c['name'] for c in after) != expect: raise ValueError('vérification après écriture : cues différents')
            done += 1
        except Exception as ex:
            errors.append(dict(path=p, error=human_error(ex), raw=str(ex)))
        if progress: progress(done, len(plans), 'écriture')
    _crates_after(files, errors, progress)
    return dict(written=done, unchanged=len(same), errors=errors, backup=bk)


GRID_REFUSED = 'la grille Serato ne colle pas'


def _awaiting_note(errors, planned):
    """tracks whose cues were refused because of their grid wait for them ('awaiting'); planned ones no longer do."""
    try:
        d = _crate_state(); aw = set(d.get('awaiting', []))
        aw |= {e['path'] for e in errors if GRID_REFUSED in e.get('raw', e.get('error', ''))}
        aw -= set(planned)
        d['awaiting'] = sorted(aw); json.dump(d, open(CRATES_F, 'w'), ensure_ascii=False, indent=0)
    except Exception: pass


def ready_to_write(files):
    """of these tracks, those PhraseCraft can write now and that would really change (cues still to write)."""
    out = []
    for p in files:
        try:
            if not os.path.exists(p): continue
            pt = _plan(p)[0]
            if not all(o == n for _, o, n in pt): out.append(p)
        except Exception: pass
    return out


def awaiting_ready():
    """tracks refused earlier for their grid (or in 'Grille à vérifier') whose grid is now fine: ready for their cues."""
    d = _crate_state(); grid = set(d['grid'])
    return ready_to_write([p for p in d.get('awaiting', []) if p not in grid])


def _crates_after(files, errors, progress=None):
    try:
        noexit = {p: False for p in files}
        for e in errors:
            if 'aucune sortie' in e.get('raw', e.get('error', '')): noexit[e['path']] = True
        crates_update(files, noexit, progress=(lambda k, n: progress(k, n, 'caisses')) if progress else None)
    except Exception: pass


def _restored(d):
    """files of a backup already put back (partial undos)."""
    try: return set(json.load(open(os.path.join(d, 'annules.json'))))
    except (OSError, ValueError): return set()


def backups():
    out = []
    for d in paths.backup_dirs():
        f = os.path.join(d, 'patches.json')
        if os.path.exists(f) and not os.path.exists(os.path.join(d, 'ANNULE')):
            try: n = len({x['path'] for x in json.load(open(f))} - _restored(d))
            except Exception: continue
            if n: out.append(dict(dir=d, name=os.path.basename(d), files=n))
    return out


def _backup_dir(d):
    d = os.path.abspath(os.path.expanduser(d))
    if not (os.path.dirname(d) == os.path.abspath(paths.BACKUPS) or os.path.basename(d).startswith('_Serato_Backup_')):
        raise ValueError('dossier de sauvegarde invalide')
    return d


def _applicable(x):
    """the file still holds what this write put there (not changed since in Serato or by a later write)."""
    n = bytes.fromhex(x['new_hex'])
    try:
        with open(x['path'], 'rb') as f: f.seek(x['offset']); return f.read(len(n)) == n
    except OSError: return False


def backup_files(d):
    """tracks of a backup, to pick some: [{path, title, restorable}] (restorable = can still be put back)."""
    d = _backup_dir(d); P = json.load(open(os.path.join(d, 'patches.json'))); done = _restored(d)
    by = {}
    for x in P: by.setdefault(x['path'], []).append(x)
    return [dict(path=p, title=os.path.splitext(os.path.basename(p))[0],
                 restorable=p not in done and os.path.exists(p) and all(_applicable(x) for x in xs))
            for p, xs in sorted(by.items(), key=lambda kv: os.path.basename(kv[0]).lower())]


def undo(d, only=None):
    """restore a backup (or only the files in `only`): write orig bytes back where the file still holds what we
    wrote; a file changed since (Serato, later write) is left as it is."""
    if serato_open(): raise RuntimeError('Serato est ouvert : ferme-le avant d’annuler')
    d = _backup_dir(d)
    P = json.load(open(os.path.join(d, 'patches.json')))
    done = _restored(d)
    if only is not None:
        only = set(only); P = [x for x in P if x['path'] in only]
    P = [x for x in P if x['path'] not in done]
    ok, skipped, back = 0, [], set()
    by = {}
    for x in P: by.setdefault(x['path'], []).append(x)
    for p, xs in by.items():
        if not all(_applicable(x) for x in xs): skipped.append(p); continue     # all blocks of a file, or none
        with open(p, 'r+b') as f:
            for x in reversed(xs):
                f.seek(x['offset']); f.write(bytes.fromhex(x['orig_hex'])); ok += 1
        back.add(p)
    allp = {x['path'] for x in json.load(open(os.path.join(d, 'patches.json')))}
    done |= back
    if done >= allp: open(os.path.join(d, 'ANNULE'), 'w').write(time.strftime('%Y-%m-%d %H:%M:%S'))
    else: json.dump(sorted(done), open(os.path.join(d, 'annules.json'), 'w'), ensure_ascii=False, indent=0)
    try: crates_update(sorted(p for p in back if os.path.exists(p)))     # undo changes what's to check
    except Exception: pass
    _cache.clear()
    return dict(restored=ok, files=len(back), skipped=sorted(set(skipped)))


def _m2_cues(p, raw_block):
    """cues of a saved Serato Markers2 block (FLAC: base64 comment; MP3/WAV: raw tag body)."""
    return _cues_from_patch(p, [(0, b'', raw_block)])


def track_history(p):
    """the writes that changed this track, newest first, each with what it changed:
    [{dir, name, when, kind, restorable, changes: ['pad 5 : CUE → REF 8', ...]}]."""
    out = []
    for d in paths.backup_dirs():                      # newest first
        f = os.path.join(d, 'patches.json')
        if not os.path.exists(f) or os.path.exists(os.path.join(d, 'ANNULE')) or p in _restored(d): continue
        try: xs = [x for x in json.load(open(f)) if x['path'] == p]
        except Exception: continue
        if not xs: continue
        name = os.path.basename(d); kind = name.split('-')[0]
        m = re.search(r'(\d{8})-(\d{4})', name)
        when = f'{m.group(1)[6:8]}/{m.group(1)[4:6]} {m.group(2)[:2]}:{m.group(2)[2:]}' if m else name
        changes = []
        if (xs[0].get('mode') or '').startswith('grille') or kind == 'grille':
            changes = [xs[0].get('mode') or 'grille recalée']
        else:
            try:
                created = xs[0].get('created')          # cue zone made by this write: no cue before
                before = {} if created else {c['pad']: c for c in _m2_cues(p, bytes.fromhex(xs[0]['orig_hex']))}
                after = {c['pad']: c for c in _m2_cues(p, bytes.fromhex(xs[0]['m2_hex' if created else 'new_hex']))}
                for k in sorted(set(before) | set(after)):
                    a, b = before.get(k), after.get(k)
                    na = (a.get('name') or tr('sans nom')) if a else None; nb = (b.get('name') or tr('sans nom')) if b else None
                    if a and b and na == nb and a.get('ms') == b.get('ms') and a.get('color') == b.get('color'): continue
                    changes.append(tr('pad {k} : {a} → {b}', k=k, a=na or tr('vide'), b=nb or tr('vide')))
            except Exception:
                changes = [tr('cues modifiés')]
        out.append(dict(dir=d, name=name, when=when, kind=kind, restorable=all(_applicable(x) for x in xs),
                        identical=not changes, changes=changes or [tr('réécrit à l’identique')]))
    return out


# ---------------- START proposal (tracks without START/BARS) ----------------
COL = {16: 'cccc00', 12: 'cc8800', 8: '00cc00', 4: '0088cc', 2: '00cccc', 1: '00cccc'}   # user's countdown palette
START_COL = AUTO_COL = 'cc0000'      # 'START ?' (to check) has the official START colour; the '?' marks it
_model = {}


def start_model():
    if 'm' not in _model:
        import pickle
        f = paths.start_model_path()
        _model['m'] = pickle.load(open(f, 'rb')) if os.path.exists(f) else None
    return _model['m']


def countdown(k):
    """bars of countdown before START at bar index k (user habit: 16/8/4 that fit, else 2 or 1)."""
    c = [n for n in (16, 8, 4) if n <= k]
    return c or ([2] if k >= 2 else [1] if k >= 1 else [])


def start_proposal(p):
    import start_eval as SE
    m = start_model()
    if not m or analysis_state(p) != 'ok': return None
    r = json.load(open(result_file(p))); raw = tags.get_raw(p); _, ba = tags.grid_beat_times(p, raw)
    if ba is None: return None                       # no Serato grid: no bar to propose
    cands, sure = SE.predict(r, ba, m)
    lvl = settings()['start_auto']
    if lvl == 'normal' and 'conf_pct' in m: sure = bool(cands and cands[0][1] >= m['conf_pct']['50'])
    from fusion import invert
    tof = invert(ba, r['segments'][-1]['end'])
    return dict(sure=sure, cands=[dict(k=k, bar=k + 1, prob=round(pr, 3), ms=int(round(tof(4 * k) * 1000)),
                                       countdown=countdown(k)) for k, pr in cands])


def plan_start(p, k, auto=False):
    """countdown + START at bar index k + exits after it (same rules as write_outs), on the free pads in time order."""
    from fusion import invert
    from write_sections import split_entries, cname, cms, cue
    r = json.load(open(result_file(p)))
    raw = tags.get_raw(p); m2 = raw.get('Serato Markers2')
    if not m2: raise ValueError('pas de Markers2')
    _, ba = tags.grid_beat_times(p, raw)
    text = m2[2:].split(b'\0')[0].decode('latin1'); payload = tags._b64(text); head = payload[:2]
    ents, tail = split_entries(payload)
    cues = {e[1][1]: e for e in ents if e[0] == b'CUE'}
    free = [i for i in range(8) if i not in cues or WS.replaceable(cues[i][1])
            or cname(cues[i][1]).strip().upper() in ('START', 'START ?')]
    kept_ms = [cms(e[1]) for i, e in cues.items() if i not in free]
    tof = invert(ba, r['segments'][-1]['end'])
    S = tof(4 * k)
    new = [(tof(4 * (k - n)), f'{n} BAR' if n == 1 else f'{n} BARS', COL[n]) for n in countdown(k)]
    new = [x for x in new if x[0] >= 0] + [(S, 'START ?' if auto else 'START', AUTO_COL if auto else START_COL)]
    for c in WO.candidates(r, ba, S):
        if any(abs(ba(c['t']) - ba(x / 1000)) < 1.01 for x in kept_ms): continue
        long16 = c['label'] in E.BREAKLIKE and c['len'] and c['len'] >= 12
        new.append((c['t'], CN.exit_name(c['label'], long16), WO.COLOR))
    pads = free[:len(new)]
    if len(new) > len(free): new = new[:len(free)]
    newcues = {pad: cue(pad, int(round(t * 1000)), col, name) for pad, (t, name, col) in zip(pads, new)}
    ch = [f'pad{pad+1} {name}' for pad, (t, name, col) in zip(pads, new)]
    return _make_patch(p, raw, m2, text, payload, head, ents, tail, free, newcues, ch) + ('start',)


# ---------------- beat grid check / bar-phase fix ----------------
def grid_check(p):
    """allin1 downbeats vs Serato grid. state: ok | shift (the '1' is n beats off, beats aligned, allin1 sure)
    | check (2-beat disagreement: allin1's weak spot, user decides) | redo (beats themselves off: regrid in Serato)."""
    if analysis_state(p) != 'ok': return None
    r = json.load(open(result_file(p)))
    raw = tags.get_raw(p)
    try: _, ba = tags.grid_beat_times(p, raw)
    except Exception: ba = None
    if ba is None: return dict(state='none', why='pas de grille Serato')     # never analysed in Serato
    b = np.array([ba(t) for t in r.get('downbeats', [])])
    if len(b) < 8: return None
    from collections import Counter
    ph, n = Counter(int(np.round(x)) % 4 for x in b).most_common(1)[0]
    cons = n / len(b)
    fr = b - np.round(b); med = float(np.median(fr)); spread = float(np.median(np.abs(fr - med)))
    nbg = len(tags.parse_beatgrid(raw.get('Serato BeatGrid')) or [0])
    ntm = len((tags.parse_tempo_map(raw.get('Serato Tempo Map')) or {'segs': [0]})['segs'])
    out = dict(phase=ph, consistency=round(cons, 3), beat_offset=round(med, 3), spread=round(spread, 3),
               tempomap='Serato Tempo Map' in raw, flex=nbg > 1 or ntm > 1)
    fit = tempo_fit(r)
    out.update(bpm_fit=round(fit['bpm'], 3) if fit else None)
    if spread <= 0.08 and cons < 0.85:     # beats on the grid; allin1 just unsure where the '1' is (its weak spot)
        out['state'] = 'ok' if ph == 0 else 'check'
    elif spread > 0.08:                    # beats drift against the grid: wrong BPM (fixable if tempo is steady) or live tempo
        out['state'] = 'retempo' if fit and fit['steady'] and len(tags.parse_tempo_map(raw.get('Serato Tempo Map')) or {'segs': [0]}['segs']) <= 1 \
            and len(tags.parse_beatgrid(raw.get('Serato BeatGrid')) or [0]) <= 1 else 'redo'
    elif ph == 0 and abs(med) <= 0.06: out['state'] = 'ok'
    elif ph == 2: out['state'] = 'check'
    else: out['state'] = 'shift' if cons >= (0.95 if ph == 0 else 0.97) else 'check'   # moving the '1': stricter
    out['shift'] = round((ph if ph <= 2 else ph - 4) + med, 3)     # beats to move the grid (phase + constant offset)
    if out['state'] in ('redo', 'retempo', 'check'):     # second opinion from the audio itself (tempo-octave proof)
        fit = grid_fit_audio(p, ba, r)
        out['audio_fit'] = fit and round(fit, 2)
        if fit is not None and fit >= 0.75:             # grid beats hit the attacks nearly as well as allin1's: fine
            out['state'] = 'ok'; out['why'] = 'grille juste (tempo différent d’allin1 : demi / double tempo…)'
    if out['flex'] and out['state'] in ('retempo', 'redo'):   # Lucid flexible grid: shift as a block is fine, never re-tempo
        out['state'] = 'flex'
    return out


_fit_cache = {}
_FIT_F = os.path.join(paths.DATA, 'grilles-audio.json')   # kept on disk: decoding every track is the slow part
def _fit_load():
    if not _fit_cache:
        try: _fit_cache.update(json.load(open(_FIT_F)))
        except (OSError, ValueError): pass
        _fit_cache.setdefault('_', 1)
    return _fit_cache
_fit_lock = threading.Lock()
def _fit_save():
    with _fit_lock:          # several tracks are checked at once
        try:
            tmp = _FIT_F + '.part'; json.dump(dict(_fit_cache), open(tmp, 'w')); os.replace(tmp, _FIT_F)
        except OSError: pass
def grid_fit_audio(p, ba, r):
    """how well the grid's beats hit the audio attacks, relative to allin1's beats (1.0 = as well as allin1).
    Independent of tempo octave (a half-time grid is fine). Cached on disk, keyed on the file, its size and its grid."""
    raw = tags.get_raw(p)
    import hashlib     # audio unchanged by tag writes: key = file + size + grid bytes
    key = f"{p}|{os.path.getsize(p)}|" + hashlib.md5((raw.get('Serato BeatGrid') or b'') + b'|' + (raw.get('Serato Tempo Map') or b'')).hexdigest()
    c = _fit_load()
    if key in c: return c[key]
    try:
        import soundfile as sf
        y, sr = sf.read(preview_wav(p)); hop = 441
        m = np.abs(y).max(1); n = len(m) // hop
        e = np.log(np.sqrt((m[:n * hop].reshape(n, hop) ** 2).mean(1)) + 1e-4)
        env = np.maximum(0, np.diff(e, prepend=e[0])); env /= env.std() + 1e-9; fps = sr / hop; dur = len(y) / sr
        def score(times):
            idx = (np.asarray(times) * fps).astype(int); idx = idx[(idx > 2) & (idx < len(env) - 3)]
            return float(np.mean([env[i - 2:i + 3].max() for i in idx])) if len(idx) else 0.0
        grid = [beat_time(ba, k) for k in range(int(np.ceil(ba(1))), int(ba(dur - 1)))]
        a1 = score(r['beats']); fit = score(grid) / a1 if a1 > 0 else None
    except Exception:
        fit = None
    c[key] = fit; _fit_save()
    return fit


def tempo_fit(r):
    """constant-tempo fit of allin1 beats: bpm, first downbeat time >= 0, steady = residuals small."""
    bt = np.array(r.get('beats', [])); pos = np.array(r.get('beat_positions', []))
    if len(bt) < 32 or len(pos) != len(bt): return None
    i = np.arange(len(bt)); a, b0 = np.polyfit(i, bt, 1); res = np.abs(bt - (a * i + b0))
    from collections import Counter
    m = Counter(int(k) % 4 for k, ps in zip(i, pos) if ps == 1).most_common(1)[0][0]   # beat index class of downbeats
    j = m + 4 * int(np.ceil((-b0 / a - m) / 4)); t1 = b0 + a * j
    return dict(bpm=60.0 / a, first=float(t1), steady=bool(np.median(res) < 0.010 and np.percentile(res, 95) < 0.030))


def plan_regrid(p):
    """steady tempo but wrong BPM: rewrite the single-marker grid with allin1's BPM and first downbeat."""
    import struct
    r = json.load(open(result_file(p))); fit = tempo_fit(r)
    if not fit or not fit['steady']: raise ValueError('tempo non régulier : grille dynamique à faire dans Serato')
    raw = tags.get_raw(p); bg = raw.get('Serato BeatGrid'); tm = raw.get('Serato Tempo Map')
    data = open(p, 'rb').read(); pt = []
    if bg:
        if len(tags.parse_beatgrid(bg)) != 1: raise ValueError('grille à plusieurs marqueurs')
        new = bytearray(bg); new[6:10] = struct.pack('>f', fit['first']); new[10:14] = struct.pack('>f', fit['bpm'])
        pt.append(_tag_patch(p, data, 'Serato BeatGrid', 'SERATO_BEATGRID', bg, bytes(new)))
    if tm:
        if len(tags.parse_tempo_map(tm)['segs']) != 1: raise ValueError('Tempo Map à plusieurs segments')
        new = bytearray(tm); new[4:12] = struct.pack('>d', fit['first']); new[24:32] = struct.pack('>d', fit['bpm'])
        pt.append(_tag_patch(p, data, 'Serato Tempo Map', 'SERATO_TEMPO_MAP', tm, bytes(new)))
    return pt, round(fit['bpm'], 3)


def _tag_patch(p, data, desc, vkey, old, new):
    """same-length in-place patch of one Serato GEOB / FLAC vorbis tag."""
    from write_sections import find_style, encode, locate, chunk_pref
    ext = os.path.splitext(p)[1].lower()
    if ext == '.flac':
        vc = tags._flac_vorbis(p)[vkey]
        outer = tags._b64(vc); hdr = outer[:len(outer) - len(old)]
        assert hdr + old == outer
        st = find_style(outer, vc.strip())
        if st is None:
            st = next((st for st, v in __import__('write_sections').enc_variants(outer)
                       if len(v) == len(vc.strip()) and v[:-1] == vc.strip()[:-1]), None)
        if st is None: raise ValueError('style base64 FLAC inconnu')
        nv = encode(hdr + new, st)
        if len(nv) != len(vc.strip()): raise ValueError('longueur FLAC différente')
        k = locate(data, (vkey + '=').encode() + vc.encode()) + len(vkey) + 1
        return (k, vc.encode(), nv.encode() + vc.encode()[len(vc.strip()):])
    wavpref = chunk_pref(ext, data)
    k = locate(data, desc.encode() + b'\0' + old, prefer=wavpref) + len(desc) + 1
    return (k, old, new)


def plan_grid(p, beats):
    """move the whole grid by `beats` beats (BeatGrid markers + Tempo Map anchor), tempo untouched."""
    import struct
    raw = tags.get_raw(p); bg = raw.get('Serato BeatGrid'); tm = raw.get('Serato Tempo Map')
    if not bg and not tm: raise ValueError('pas de grille Serato')
    if tm:
        t = tags.parse_tempo_map(tm); bpm0 = t['segs'][0][1]
    else:
        marks = tags.parse_beatgrid(bg)
        bpm0 = marks[-1][2] if len(marks) == 1 else 60 * marks[0][1] / (marks[1][0] - marks[0][0])
    dt = beats * 60.0 / bpm0
    data = open(p, 'rb').read(); pt = []
    if bg:
        marks = tags.parse_beatgrid(bg)
        if marks[0][0] + dt < 0: dt += 4 * 60.0 / bpm0     # stay >= 0 s (one bar later = same phase)
    if tm and tags.parse_tempo_map(tm)['anchor'] + dt < 0: dt += 4 * 60.0 / bpm0
    if bg:
        new = bytearray(bg)
        for i in range(len(marks)):
            o = 6 + 8 * i
            new[o:o + 4] = struct.pack('>f', struct.unpack('>f', bg[o:o + 4])[0] + dt)
        pt.append(_tag_patch(p, data, 'Serato BeatGrid', 'SERATO_BEATGRID', bg, bytes(new)))
    if tm:
        new = bytearray(tm); new[4:12] = struct.pack('>d', struct.unpack('>d', tm[4:12])[0] + dt)
        pt.append(_tag_patch(p, data, 'Serato Tempo Map', 'SERATO_TEMPO_MAP', tm, bytes(new)))
    for k, o, n in pt: assert len(o) == len(n) and data[k:k + len(o)] == o
    return pt, round(dt, 4)


def write_grid(files, progress=None, crates=True):
    """recale the '1' of the grid on the tracks whose check says 'shift' (or forced beats {path: n}).
    progress(k, n, 'grilles'); crates=False when the caller updates the PhraseCraft crates itself afterwards."""
    if serato_open(): raise RuntimeError('Serato est ouvert : ferme-le avant d’écrire')
    plans, errors = [], []
    for i, p in enumerate(files):
        if progress and i % 10 == 0: progress(i, len(files), 'grilles')
        try:
            g = grid_check(p)
            if not g or g['state'] not in ('shift', 'retempo'): raise ValueError('grille non recalable automatiquement')
            if g['state'] == 'shift': pt, dt = plan_grid(p, g['shift']); plans.append((p, pt, g['shift']))
            else: pt, bpm = plan_regrid(p); plans.append((p, pt, 0.0))
        except Exception as ex:
            errors.append(dict(path=p, error=str(ex)))
    if not plans: return dict(written=0, errors=errors, backup=None)
    bk = paths.new_backup('grille')
    json.dump([dict(path=p, offset=k, orig_hex=o.hex(), new_hex=n.hex(), mode=f'grille {s:+.2f} temps')
               for p, pt, s in plans for k, o, n in pt], open(os.path.join(bk, 'patches.json'), 'w'), indent=0)
    done = 0
    for p, pt, s in plans:
        size = os.path.getsize(p)
        with open(p, 'r+b') as f:
            for k, o, n in pt:
                f.seek(k); assert f.read(len(o)) == o; f.seek(k); f.write(n)
        assert os.path.getsize(p) == size
        g = grid_check(p)
        if g['phase'] != 0 or abs(g['beat_offset']) > 0.06:
            errors.append(dict(path=p, error=f'vérification : phase {g["phase"]}, écart {g["beat_offset"]} après recalage'))
        else: done += 1
    _cache.clear()
    if crates:
        try: crates_update(files)
        except Exception: pass
    return dict(written=done, errors=errors, backup=bk)


# ---------------- automatic flexible grid (EXPERIMENTAL, not wired in the UI: the user runs Serato Lucid instead) ---
def flex_markers(r, max_err=0.015):
    """allin1 downbeats -> BeatGrid markers [(pos, beats)] + terminal bpm; consecutive bars merged while a straight
    tempo line keeps every beat within max_err s (few markers when the tempo is steady)."""
    bt = np.array(r['beats']); pos = np.array(r['beat_positions'])
    db = [i for i in range(len(bt)) if pos[i] == 1]
    if len(db) < 4: raise ValueError('pas assez de temps forts')
    marks, i0 = [], db[0]
    k = 1
    while k < len(db):
        j = k
        while j + 1 < len(db):           # try to extend the segment [i0, db[j+1]]
            i1 = db[j + 1]; seg = bt[i0:i1 + 1]; n = i1 - i0
            lin = bt[i0] + (bt[i1] - bt[i0]) * np.arange(n + 1) / n
            if np.max(np.abs(seg - lin)) > max_err: break
            j += 1
        i1 = db[j]; marks.append((float(bt[i0]), int(i1 - i0))); i0 = i1; k = j + 1
    last_bpm = 60.0 / float(np.median(np.diff(bt[i0:])) if len(bt) - i0 > 2 else np.median(np.diff(bt)))
    return marks, float(bt[i0]), last_bpm


def beatgrid_bytes(old, marks, last_pos, last_bpm):
    import struct
    n_old = struct.unpack('>I', old[2:6])[0]; tail = old[6 + 8 * n_old:]
    b = old[:2] + struct.pack('>I', len(marks) + 1)
    for p, n in marks: b += struct.pack('>fI', p, n)
    return b + struct.pack('>ff', last_pos, last_bpm) + tail


def _flac_meta(data):
    blocks, p, last = [], 4, False
    while not last:
        h = data[p]; last = bool(h & 0x80); t = h & 0x7f; ln = int.from_bytes(data[p + 1:p + 4], 'big')
        blocks.append([t, bytes(data[p + 4:p + 4 + ln])]); p += 4 + ln
    return blocks, p


def _flac_set_comment(block, key, value):
    import struct
    vl = struct.unpack('<I', block[:4])[0]; out = block[:4 + vl]; p = 4 + vl
    n = struct.unpack('<I', block[p:p + 4])[0]; p += 4; items = []
    for _ in range(n):
        l = struct.unpack('<I', block[p:p + 4])[0]; items.append(block[p + 4:p + 4 + l]); p += 4 + l
    k = [i for i, it in enumerate(items) if it.split(b'=', 1)[0].upper() == key.encode()]
    if len(k) != 1: raise ValueError(f'{key} trouvé {len(k)} fois')
    items[k[0]] = key.encode() + b'=' + value.encode()
    return out + struct.pack('<I', len(items)) + b''.join(struct.pack('<I', len(it)) + it for it in items) + block[p:]


def plan_flexgrid(p):
    """write a flexible BeatGrid from allin1 beats, using the tag padding only (audio untouched, same file size)."""
    import struct
    from write_sections import find_style, encode
    raw = tags.get_raw(p); bg = raw.get('Serato BeatGrid')
    if 'Serato Tempo Map' in raw: raise ValueError('grille Lucid : relance Lucid dans Serato')
    if not bg: raise ValueError('pas de grille Serato')
    r = json.load(open(result_file(p)))
    marks, lp, lb = flex_markers(r)
    new = beatgrid_bytes(bg, marks, lp, lb)
    data = open(p, 'rb').read(); ext = os.path.splitext(p)[1].lower()
    if ext == '.flac':
        blocks, end = _flac_meta(data)
        vi = [i for i, b in enumerate(blocks) if b[0] == 4]; pi = [i for i, b in enumerate(blocks) if b[0] == 1]
        if len(vi) != 1 or not pi: raise ValueError('FLAC sans bloc de réserve (padding)')
        vc = tags._flac_vorbis(p)['SERATO_BEATGRID']
        outer = tags._b64(vc); hdr = outer[:len(outer) - len(bg)]; assert hdr + bg == outer
        st = find_style(outer, vc.strip())
        if st is None: raise ValueError('style base64 FLAC inconnu')
        nv = encode(hdr + new, st) + vc[len(vc.strip()):]
        blocks[vi[0]][1] = _flac_set_comment(blocks[vi[0]][1], 'SERATO_BEATGRID', nv)
        grow = sum(len(b[1]) for b in blocks) - (end - 4 - 4 * len(blocks))
        pad = blocks[pi[-1]]
        if len(pad[1]) - grow < 64: raise ValueError('pas assez de réserve dans le FLAC')
        pad[1] = b'\0' * (len(pad[1]) - grow)
        meta = b''.join(bytes([(t & 0x7f) | (0x80 if i == len(blocks) - 1 else 0)]) + len(b).to_bytes(3, 'big') + b
                        for i, (t, b) in enumerate(blocks))
        assert len(meta) == end - 4
        pt = [(4, data[4:end], meta)]
    elif ext == '.mp3':
        if data[:3] != b'ID3' or data[3] not in (3, 4): raise ValueError('tag ID3 non géré')
        v = data[3]; size = sum((data[6 + i] & 0x7f) << (7 * (3 - i)) for i in range(4)); body = data[10:10 + size]
        enc = (lambda n: n.to_bytes(4, 'big')) if v == 3 else (lambda n: bytes([(n >> 21) & 0x7f, (n >> 14) & 0x7f, (n >> 7) & 0x7f, n & 0x7f]))
        dec = (lambda b: int.from_bytes(b, 'big')) if v == 3 else (lambda b: sum((b[k] & 0x7f) << (7 * (3 - k)) for k in range(4)))
        frames, i = [], 0
        while i + 10 <= len(body) and body[i:i + 4] != b'\0\0\0\0':
            fs = dec(body[i + 4:i + 8]); frames.append(body[i:i + 10 + fs]); i += 10 + fs
        pad = len(body) - i
        k = [j for j, fr in enumerate(frames) if fr[:4] == b'GEOB' and b'Serato BeatGrid\0' in fr[10:80]]
        if len(k) != 1: raise ValueError('GEOB BeatGrid introuvable')
        fr = frames[k[0]]; cut = fr.index(b'Serato BeatGrid\0') + len(b'Serato BeatGrid\0')
        assert fr[cut:] == bg
        nfr = fr[:4] + enc(len(fr) - 10 + len(new) - len(bg)) + fr[8:cut] + new
        grow = len(nfr) - len(fr)
        if pad - grow < 16: raise ValueError(f'pas assez de réserve dans le MP3 ({pad} o)')
        frames[k[0]] = nfr
        nbody = b''.join(frames); nbody += b'\0' * (size - len(nbody))
        pt = [(10, body, nbody)]
    else:
        raise ValueError('grille flexible : FLAC et MP3 seulement')
    for k_, o, n in pt: assert len(o) == len(n) and data[k_:k_ + len(o)] == o
    return pt, len(marks) + 1


# ---------------- corrections made by the user in Serato (learning data) ----------------
def corrections():
    """exits written by the app/scripts (last backup per file) vs the cues now in the file."""
    written = {}
    for d in reversed(paths.backup_dirs()):             # oldest first: the last write of a file wins
        if os.path.exists(os.path.join(d, 'ANNULE')) or 'grille' in os.path.basename(d): continue
        try:
            for x in json.load(open(os.path.join(d, 'patches.json'))): written.setdefault(x['path'], []).append(x)
        except (OSError, ValueError): continue
    kept = gone = added = 0; tracks = []
    for p, xs in written.items():
        if not os.path.exists(p): continue
        w = None
        for x in xs:
            n = bytes.fromhex(x.get('m2_hex') or x['new_hex'])
            try:
                if p.lower().endswith('.flac'):
                    o = tags._b64(n.decode('latin1')); m2 = o[o.index(b'Serato Markers2\0') + 16:]
                elif n[:2] == b'\x01\x01': m2 = n
                else: continue
                w = tags.parse_markers2(m2)
            except Exception: continue
        if w is None: continue
        W = {(c['name'], c['ms']) for c in w if c['color'] == EXIT_COL}
        try: cur = tags.parse_markers2(tags.get_raw(p).get('Serato Markers2'))
        except Exception: continue
        C = {(c['name'], c['ms']) for c in cur if c['color'] == EXIT_COL}
        g, a = W - C, C - W
        kept += len(W & C); gone += len(g); added += len(a)
        if g or a: tracks.append(dict(title=os.path.basename(p), removed=sorted(n for n, _ in g), added=sorted(n for n, _ in a)))
    return dict(files=len(written), kept=kept, removed=gone, added=added, tracks=tracks[:50], n_tracks=len(tracks))


# ---------------- move an existing START (explicit user action) / validate an automatic 'START ?' ----------------
def plan_move_start(p, k):
    """the track's own START moved to bar index k (on the grid only): countdown = the usual 16/8/4 that fit before
    the new START + the user's other counts (12, 2...) that still fit; exits recomputed. Personal cues untouched."""
    from fusion import invert
    from write_sections import split_entries, cname, cms, cue
    r = json.load(open(result_file(p)))
    raw = tags.get_raw(p); m2 = raw.get('Serato Markers2')
    _, ba = tags.grid_beat_times(p, raw)
    text = m2[2:].split(b'\0')[0].decode('latin1'); payload = tags._b64(text); head = payload[:2]
    ents, tail = split_entries(payload)
    cues = {e[1][1]: e for e in ents if e[0] == b'CUE'}
    up = lambda e: cname(e[1]).strip().upper()
    st = [e for e in cues.values() if up(e) in ('START', 'START ?')]
    if not st: raise ValueError('pas de START à déplacer')
    st = st[0]; st_name, st_col = cname(st[1]), st[1][7:10].hex()
    counts = {}
    for e in cues.values():
        m = re.fullmatch(r'(\d+) ?BARS?', up(e))
        if m: counts[int(m.group(1))] = e[1][7:10].hex()
    free = [i for i in range(8) if i not in cues or WS.replaceable(cues[i][1]) or up(cues[i]) in ('START', 'START ?')
            or re.fullmatch(r'\d+ ?BARS?', up(cues[i]))]
    kept_ms = [cms(e[1]) for i, e in cues.items() if i not in free]
    tof = invert(ba, r['segments'][-1]['end']); S = tof(4 * k)
    ns = sorted(set(countdown(k)) | {n for n in counts if n <= k}, reverse=True)   # usual 16/8/4 that fit + user's extra ones
    new = [(tof(4 * (k - n)), f'{n} BAR' if n == 1 else f'{n} BARS', counts.get(n, COL.get(n, '00cccc'))) for n in ns]
    new = [x for x in new if x[0] >= 0] + [(S, st_name, st_col)]
    for c in WO.candidates(r, ba, S):
        if any(abs(ba(c['t']) - ba(x / 1000)) < 1.01 for x in kept_ms): continue
        long16 = c['label'] in E.BREAKLIKE and c['len'] and c['len'] >= 12
        new.append((c['t'], CN.exit_name(c['label'], long16), WO.COLOR))
    new = new[:len(free)]
    newcues = {pad: cue(pad, int(round(t * 1000)), col, name) for pad, (t, name, col) in zip(free, new)}
    ch = [f'pad{pad+1} {name}' for pad, (t, name, col) in zip(free, new)]
    return _make_patch(p, raw, m2, text, payload, head, ents, tail, free, newcues, ch) + ('move',)


def missing_countdown(p):
    """-> (START bar index, usual counts 16/8/4 that fit before it but are missing)."""
    raw = tags.get_raw(p); cs = tags.parse_markers2(raw.get('Serato Markers2')); _, ba = tags.grid_beat_times(p, raw)
    st = [c for c in cs if c['name'].strip().upper() in ('START', 'START ?')]
    if not st: return None, []
    k = round(ba(st[0]['ms'] / 1000) / 4)
    have = {int(m.group(1)) for c in cs for m in [re.fullmatch(r'(\d+) ?BARS?', c['name'].strip().upper())] if m}
    return k, [n for n in (16, 8, 4) if n <= k and n not in have]


def plan_validate(p, recolor=True):
    """'START ?' -> 'START', same position, official START colour (already the case for new ones)."""
    from write_sections import split_entries, cname, cms, cue
    raw = tags.get_raw(p); m2 = raw.get('Serato Markers2')
    text = m2[2:].split(b'\0')[0].decode('latin1'); payload = tags._b64(text); head = payload[:2]
    ents, tail = split_entries(payload)
    st = [e for e in ents if e[0] == b'CUE' and cname(e[1]).strip().upper() == 'START ?']
    if not st: raise ValueError('pas de START ? à valider')
    e = st[0][1]; pad = e[1]
    col = START_COL if recolor else e[7:10].hex()
    return _make_patch_orig(p, raw, m2, text, payload, head, ents, tail, [pad], {pad: cue(pad, cms(e), col, 'START')},
                            [f'pad{pad+1} START ? -> START']) + ('valide',)


def _apply_plans(plans, kind):
    """write already-built plans with backup + verification (same safety as write())."""
    if serato_open(): raise RuntimeError('Serato est ouvert : ferme-le avant d’écrire')
    if not plans: return dict(written=0, errors=[], backup=None)
    bk = paths.new_backup(kind)
    json.dump([dict(path=p, offset=k, orig_hex=o.hex(), new_hex=n.hex(), mode=mode,
                    **(dict(created=True, m2_hex=pt.m2.hex()) if getattr(pt, 'm2', None) else {}))
               for p, pt, _, mode in plans for k, o, n in pt], open(os.path.join(bk, 'patches.json'), 'w'), indent=0)
    done, errors = 0, []
    for p, pt, expect, mode in plans:
        try:
            size = os.path.getsize(p)
            with open(p, 'r+b') as f:
                for k, o, n in pt:
                    f.seek(k)
                    if f.read(len(o)) != o: raise ValueError('fichier modifié entre-temps')
                for k, o, n in pt: f.seek(k); f.write(n)
            assert os.path.getsize(p) == size
            if sorted(c['name'] for c in tags.parse_markers2(tags.get_raw(p)['Serato Markers2'])) != expect:
                raise ValueError('vérification après écriture : cues différents')
            done += 1
        except Exception as ex:
            errors.append(dict(path=p, error=human_error(ex), raw=str(ex)))
    _cache.clear()
    return dict(written=done, errors=errors, backup=bk)


def validate_starts(files, recolor=True):
    plans, errors = [], []
    for p in files:
        try: pt, ch, expect, mode = plan_validate(p, recolor); plans.append((p, pt, expect, mode))
        except Exception as ex: errors.append(dict(path=p, error=human_error(ex), raw=str(ex)))
    r = _apply_plans(plans, 'valider-start'); r['errors'] = errors + r['errors']
    try: crates_update(files)
    except Exception: pass
    return r


def plan_wipe(p):
    """remove EVERY hot cue of the track (to start again from scratch); grid untouched."""
    from write_sections import split_entries
    raw = tags.get_raw(p); m2 = raw.get('Serato Markers2')
    if not m2: raise ValueError('pas de Markers2')
    text = m2[2:].split(b'\0')[0].decode('latin1'); payload = tags._b64(text); head = payload[:2]
    ents, tail = split_entries(payload)
    pads = sorted({e[1][1] for e in ents if e[0] == b'CUE'})
    return _make_patch_orig(p, raw, m2, text, payload, head, ents, tail, pads, {}, ['tous les cues effacés']) + ('effacer',)


def wipe_cues(files):
    plans, errors = [], []
    for p in files:
        try: pt, ch, expect, mode = plan_wipe(p); plans.append((p, pt, expect, mode))
        except Exception as ex: errors.append(dict(path=p, error=human_error(ex), raw=str(ex)))
    r = _apply_plans(plans, 'effacer-cues'); r['errors'] = errors + r['errors']
    try: crates_update(files)
    except Exception: pass
    return r


# ---------------- Serato crates kept by PhraseCraft: what to check in Serato, emptied as it gets done ----------------
CRATE_ROOT = 'PhraseCraft'
# names of the PhraseCraft crates in Serato, in the app's language (no '?' : Serato escapes it)
CHECK_NAMES = {
    'fr': {'start': 'START auto à vérifier', 'grid': 'Grille à vérifier', 'offgrid': 'Cues à recaler',
           'startoff': 'START hors temps', 'noexit': 'Sans sortie trouvée', 'error': 'Analyse en échec'},
    'en': {'start': 'Auto START to check', 'grid': 'Grid to check', 'offgrid': 'Cues to realign',
           'startoff': 'START off the beat', 'noexit': 'No exit found', 'error': 'Analysis failed'},
    'es': {'start': 'START automático por revisar', 'grid': 'Beatgrid por revisar', 'offgrid': 'Cues por recolocar',
           'startoff': 'START fuera de tiempo', 'noexit': 'Sin salida', 'error': 'Análisis fallido'},
}
CHECKS = dict(CHECK_NAMES['fr'])          # updated in place by _apply_lang (same keys, same order)


def _apply_lang():
    CHECKS.update(CHECK_NAMES.get(settings().get('lang'), CHECK_NAMES['fr']))


_apply_lang()
CRATES_F = os.path.join(paths.DATA, 'caisses.json')     # {check: [paths]} + 'pending' (to write once Serato is closed)


def _crate_state():
    try: d = json.load(open(CRATES_F))
    except (OSError, ValueError): d = {}
    for k in CHECKS: d.setdefault(k, [])
    d.setdefault('pending', True); return d


def _signature(p, check):
    """what the user accepted, so the agreement survives Serato re-saving the file for other reasons (play count,
    overview...): the grid itself for 'grid', the START position for 'startoff', the cues for the others."""
    import hashlib
    raw = tags.get_raw(p)
    if check == 'grid':
        return hashlib.sha1((raw.get('Serato BeatGrid') or b'') + (raw.get('Serato Tempo Map') or b'')).hexdigest()
    cues = tags.parse_markers2(raw.get('Serato Markers2'))
    if check in ('startoff', 'noexit'):      # 'no exit is fine' holds as long as the START stays (own cues may be added)
        return str([c['ms'] for c in cues if c['name'].strip().upper() in ('START', 'START ?')])
    return hashlib.sha1(json.dumps(sorted((c['name'], c['ms']) for c in cues)).encode()).hexdigest()


def accepted(p, check):
    """the user said 'fine for me' for this check, and what was accepted has not changed since."""
    a = _crate_state().get('accepted', {}).get(check, {})
    try: return p in a and a[p] == _signature(p, check)
    except Exception: return False


def accept(p, check):
    d = _crate_state(); d.setdefault('accepted', {}).setdefault(check, {})[p] = _signature(p, check)
    json.dump(d, open(CRATES_F, 'w'), ensure_ascii=False, indent=0)
    return crates_update([p])


def check_track(p):
    """-> set of checks this track needs (computed from its cues, analysis and grid), minus what the user accepted."""
    return {c for c in _check_track(p) if not accepted(p, c)}


def track_checks(p):
    """the PhraseCraft crates this track is in, as the preview explains them: the checks read from the file, plus
    'no exit found' which comes from the last write (kept in the crate state), unless approved."""
    out = check_track(p)
    if p in _crate_state()['noexit'] and not accepted(p, 'noexit'): out.add('noexit')
    return out


def _check_track(p):
    out = set(); st = analysis_state(p)
    if st == 'error': return {'error'}
    try:
        cs = tags.parse_markers2(tags.get_raw(p).get('Serato Markers2')) if p.lower().endswith(WRITABLE) else []
    except Exception: cs = []
    if any(c['name'].strip().upper() == 'START ?' for c in cs): out.add('start')
    if st == 'ok':
        try:
            g = grid_check(p)
            if g and g['state'] in ('redo', 'flex') and not accepted(p, 'grid'): out.add('grid')   # beats off: only that
            else:
                if start_off_beat(p, cs): out.add('startoff')           # user's START between two beats (grid redone)
                elif off_grid_cues(p, cs): out.add('offgrid')           # grid changed since our cues were written
        except Exception: pass
    return out


def start_off_beat(p, cues=None):
    """the user's START no longer on a beat of the current grid (typically after redoing the grid with Lucid)."""
    raw = tags.get_raw(p); cues = cues if cues is not None else tags.parse_markers2(raw.get('Serato Markers2'))
    st = [c for c in cues if c['name'].strip().upper() in ('START', 'START ?')]
    if not st: return False
    _, ba = tags.grid_beat_times(p, raw); b = ba(st[0]['ms'] / 1000)
    return abs(b - round(b)) > 0.15


def off_grid_cues(p, cues=None):
    """PhraseCraft's own cues (magenta) no longer in phrase with the CURRENT grid: whole bars from the START when the
    track has one (the user's START may sit off a bar line on purpose), else on bar lines. A cue at the very start
    of the track (0:00, where the grid's first bar line falls a hair before the file starts) is never 'off'. Since
    2026-12-06 the first section is written on the grid's first bar line: an older first cue on a mere beat (e.g.
    beat -1) is 'off' again, so that rewriting puts it on the bar."""
    raw = tags.get_raw(p); cues = cues if cues is not None else tags.parse_markers2(raw.get('Serato Markers2'))
    _, ba = tags.grid_beat_times(p, raw)
    st = [c for c in cues if c['name'].strip().upper() in ('START', 'START ?')]
    ref = ba(st[0]['ms'] / 1000) if st else 0.0
    def off(c):
        beat = ba(c['ms'] / 1000); b = (beat - ref) / 4
        return abs(b - round(b)) > 0.06 or abs(beat - round(beat)) > 0.15      # out of phrase, or off a beat
    b0 = ba(0.0) - ref; bar_at_zero = abs(b0 / 4 - round(b0 / 4)) < 0.03     # the grid has a bar line at 0:00
    # a cue at the very start is fine only if a bar line falls there (else it belongs on the first bar line)
    return [c for c in cues if c['color'] == EXIT_COL and not (c['ms'] <= 50 and bar_at_zero) and off(c)]


CHECK_WORKERS = 4      # tracks checked at once (audio decoding of doubtful grids is the slow part)


def _check_all(files, progress=None):
    """check_track of every file, in parallel; progress(k, n) as they finish."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    out, n = {}, len(files)
    if progress: progress(0, n)
    with ThreadPoolExecutor(CHECK_WORKERS) as ex:
        futs = {ex.submit(check_track, p): p for p in files}
        for k, f in enumerate(as_completed(futs), 1):
            try: out[futs[f]] = f.result()
            except Exception: out[futs[f]] = set()
            if progress and (k % 5 == 0 or k == n): progress(k, n)
    return out


def crates_update(files, noexit=None, progress=None):
    """recompute the checks of these tracks; noexit = {path: True/False} from a write. Writes now if Serato is closed."""
    needs = _check_all(list(dict.fromkeys(files)), progress)
    d = _crate_state(); changed = False
    for p in files:
        need = set(needs.get(p, set()))
        # 'no exit found' comes from a write (not from the file): kept until a write finds one, or the user approves
        if noexit is not None and p in noexit:
            if noexit[p]: need.add('noexit')
        elif p in d['noexit']: need.add('noexit')
        if 'noexit' in need and accepted(p, 'noexit'): need.discard('noexit')
        for k in CHECKS:
            has = p in d[k]
            if k in need and not has: d[k].append(p); changed = True
            if k not in need and has: d[k].remove(p); changed = True
    if changed: d['pending'] = True
    json.dump(d, open(CRATES_F, 'w'), ensure_ascii=False, indent=0)
    return crates_sync()


def _crate_bytes(tracks):
    import struct
    src = [f for f in glob.glob(os.path.join(SUB, '*.crate')) if b'otrk' in open(f, 'rb').read()]
    if src:
        raw = open(src[0], 'rb').read(); head = raw[:raw.index(b'otrk')]
    else:                                                     # minimal header if the user has no crate yet
        v = '1.0/Serato ScratchLive Crate'.encode('utf-16-be'); head = b'vrsn' + struct.pack('>I', len(v)) + v
    body = b''
    for p in tracks:
        rel = p[len(ROOT):] if p.startswith(ROOT) else p.lstrip('/')
        s = rel.encode('utf-16-be'); pt = b'ptrk' + struct.pack('>I', len(s)) + s
        body += b'otrk' + struct.pack('>I', len(pt)) + pt
    return head + body


def _safe_sync():
    try: crates_sync()
    except Exception: pass


def crates_sync(force=False):
    """write PhraseCraft's own crates (root + one per check) and list them in Serato's order file. Serato closed only."""
    d = _crate_state()
    if not settings().get('serato_crates', True): return dict(written=False, pending=False, off=True, counts={k: len(d[k]) for k in CHECKS})
    # no early return on 'pending': Serato keeps crates in memory and REWRITES them when it quits, which can put back
    # an old content -> the files are compared with what they must contain every time, and restored if needed
    if serato_open(): return dict(written=False, pending=True, counts={k: len(d[k]) for k in CHECKS})
    names = [CRATE_ROOT] + [f'{CRATE_ROOT}%%{v}' for v in CHECKS.values()]
    for f in glob.glob(os.path.join(SUB, f'{CRATE_ROOT}%%*.crate')):   # earlier version or other language: removed
        if os.path.basename(f)[:-len('.crate')] not in names: os.remove(f)
    order0 = os.path.join(SERATO, 'neworder.pref')
    if os.path.exists(order0):
        t0 = open(order0, 'rb').read().decode('utf-16-be')
        t1 = '\n'.join(l for l in t0.split('\n') if not (l.startswith(f'[crate]{CRATE_ROOT}%%') and l[len('[crate]'):] not in names))
        if t1 != t0: open(order0, 'wb').write(t1.encode('utf-16-be'))
    content = {}
    for k, v in CHECKS.items(): content[f'{CRATE_ROOT}%%{v}'] = [p for p in d[k] if os.path.exists(p)]
    content[names[0]] = list(dict.fromkeys(p for v in content.values() for p in v))   # root: all, each once
    wrote = False
    for name, tracks in content.items():
        f = os.path.join(SUB, name + '.crate')
        want = [p for p in tracks]
        try: have = E.crate_paths(f, ROOT) if os.path.exists(f) else None
        except Exception: have = None
        if have != want:                                  # missing, or overwritten by Serato on quit
            tmp = f + '.tmp'; open(tmp, 'wb').write(_crate_bytes(want)); os.replace(tmp, f); wrote = True
    order = os.path.join(SERATO, 'neworder.pref')    # PhraseCraft's block of lines, in order, at the TOP of Serato's list
    if os.path.exists(order):
        txt = open(order, 'rb').read().decode('utf-16-be'); lines = txt.split('\n')
        block = [f'[crate]{n}' for n in names]
        others = [l for l in lines if not (l == f'[crate]{CRATE_ROOT}' or l.startswith(f'[crate]{CRATE_ROOT}%%'))]
        new = (others[:1] + block + others[1:]) if others and others[0] == '[begin record]' else block + others
        if new != lines:
            bk = os.path.join(paths.BACKUPS, 'ordre-caisses-avant-phrasecraft.pref')
            if not os.path.exists(bk): open(bk, 'wb').write(open(order, 'rb').read())
            open(order, 'wb').write('\n'.join(new).encode('utf-16-be'))
    d['pending'] = False; json.dump(d, open(CRATES_F, 'w'), ensure_ascii=False, indent=0)
    return dict(written=True, restored=wrote, pending=False, counts={k: len(d[k]) for k in CHECKS})


CHECK_RULES = 4   # bump when a check's rule changes: every analysed track is checked again at start (once, with the
                  # progress bar). 2: cue before the grid's first beat ignored; 3: first section on the first bar line;
                  # 4: a first cue in the first 50 ms is 'off' too unless the grid has a bar line at 0:00


def rules_changed():
    return _crate_state().get('rules') != CHECK_RULES


def crates_changed():
    """tracks of the PhraseCraft crates whose file changed since last checked (Serato saved it: grid redone, cues
    moved), or all of them if the check rules changed. Instant (file dates only); the dates are recorded only once
    they are checked (crates_watch)."""
    d = _crate_state(); seen = d.get('mtimes', {}); out = []
    if d.get('rules') != CHECK_RULES:                  # rules changed: every analysed track (a new rule may add some)
        return sorted(set(_analysed_files()) | {q for k in CHECKS for q in d[k] if os.path.exists(q)})
    for p in sorted({q for k in CHECKS for q in d[k]}):
        try: m = os.path.getmtime(p)
        except OSError: continue
        if seen.get(p) != m: out.append(p)
    return out


def crates_watch(progress=None, changed=None):
    """changed tracks checked again (in parallel); -> dict(checked, fixed, still, counts) or None if nothing changed.
    fixed = left every PhraseCraft crate; still = remain in one."""
    changed = crates_changed() if changed is None else changed
    if not changed: return None
    _cache.clear()
    before = _crate_state(); was_grid = set(before['grid'])
    was_in = {q for k in CHECKS for q in before[k]}
    r = crates_update(changed, progress=progress) or {}
    d = _crate_state(); seen = d.setdefault('mtimes', {})
    grid_fixed = [p for p in changed if p in was_grid and p not in d['grid']]
    d['awaiting'] = sorted(set(d.get('awaiting', [])) | set(grid_fixed))
    for p in changed:
        try: seen[p] = os.path.getmtime(p)
        except OSError: pass
    d['rules'] = CHECK_RULES
    json.dump(d, open(CRATES_F, 'w'), ensure_ascii=False, indent=0)
    inside = {q for k in CHECKS for q in d[k]}
    fixed = sum(p in was_in and p not in inside for p in changed)        # left every PhraseCraft crate
    still = sum(p in was_in and p in inside for p in changed)
    new = {k: sum(p not in was_in and p in d[k] for p in changed) for k in CHECKS}   # newly to look at, per crate
    return dict(r, checked=len(changed), fixed=fixed, still=still, grid_fixed=len(grid_fixed),
                new={k: n for k, n in new.items() if n})


def _analysed_files():
    files = []
    for f in glob.glob(os.path.join(RES, '*.json')):
        with open(f, 'rb') as fh: head = fh.read(600).decode('utf8', 'ignore')
        m = re.search(r'"path": "((?:[^"\\]|\\.)*)"', head)
        if m: files.append(json.loads('"' + m.group(1) + '"'))
    return [p for p in files if os.path.exists(p)]


def crates_rebuild(progress=None):
    """full pass over every analysed track (first launch / on demand)."""
    return crates_update(_analysed_files(), progress=progress)
