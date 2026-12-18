"""PhraseCraft test suite — runs on COPIES of real library files in a temporary folder (the user's music, Serato library
and ~/Music/PhraseCraft data are never touched). Run before every release (build_app.sh does it).

Tests that need real Serato-tagged tracks read them from ~/Music/PhraseCraft/tests.json (or $PHRASECRAFT_TEST_SAMPLES):
    {"mp3": "/path/a.mp3", "wav": "/path/b.wav", "flac": "/path/c.flac", "nostart": "/path/d.flac"}
four tracks of your library already analysed by PhraseCraft, with Serato cues and grid ('nostart': one without START).
Without that file those tests are skipped; the others run anywhere.

    .venv/bin/python tests/test_phrasecraft.py            # all tests
    .venv/bin/python tests/test_phrasecraft.py grid undo  # tests whose name contains one of these words
    .venv/bin/python tests/test_phrasecraft.py rapide     # all but the real analysis (~1 min)
"""
import glob, hashlib, json, os, re, shutil, struct, sys, tempfile, time, traceback
import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # phrasecraft/
TMP = tempfile.mkdtemp(prefix='phrasecraft-tests-')
os.environ['PHRASECRAFT_DATA'] = os.path.join(TMP, 'data')                    # BEFORE importing the engine
sys.path[:0] = [HERE, os.path.join(HERE, 'app'), os.path.join(os.path.dirname(HERE), 'base')]
REAL_DATA = os.path.join(os.path.expanduser('~'), 'Music', 'PhraseCraft')     # where the real analyses are read from
import paths
# NEVER touch the user's real Serato library: every test (and every process they start) sees a small library made
# from scratch in the temporary folder (three crates, one nested, and Serato's order file)
REAL_SERATO = paths.serato_dir(); _REAL_SUB = os.path.join(REAL_SERATO, 'Subcrates')
_FAKE = os.path.join(TMP, '_Serato_'); os.makedirs(os.path.join(_FAKE, 'Subcrates'))
def _fake_crate(name, tracks):
    v = '1.0/Serato ScratchLive Crate'.encode('utf-16-be'); body = b''
    for t in tracks:
        x = t.encode('utf-16-be'); pt = b'ptrk' + struct.pack('>I', len(x)) + x; body += b'otrk' + struct.pack('>I', len(pt)) + pt
    open(os.path.join(_FAKE, 'Subcrates', name + '.crate'), 'wb').write(b'vrsn' + struct.pack('>I', len(v)) + v + body)
for _n in ('House', 'Wedding', 'Wedding%%Dinner'): _fake_crate(_n, [f'Users/test/Music/{_n}/track.mp3'])
open(os.path.join(_FAKE, 'neworder.pref'), 'wb').write('[begin record]\n[crate]House\n[crate]Wedding\n[crate]Wedding%%Dinner\n[end record]\n'.encode('utf-16-be'))
os.environ['PHRASECRAFT_SERATO'] = _FAKE


def _real_fingerprint():
    """what the tests could wrongly do to the REAL library (Serato itself rewrites its files when it runs, so not
    byte-compared): PhraseCraft crate names, PhraseCraft order lines, any test copy listed in a real crate."""
    if not os.path.isdir(_REAL_SUB): return 'pas de bibliothèque Serato sur ce Mac'
    import out_eval as _E
    names = sorted(x for x in os.listdir(_REAL_SUB) if x.startswith('PhraseCraft'))
    order = [l for l in open(os.path.join(REAL_SERATO, 'neworder.pref'), 'rb').read().decode('utf-16-be').split('\n')
             if l.startswith('[crate]PhraseCraft')]
    def tracks(f):                     # Serato (if open) may rewrite a crate between the listing and the read
        try: return _E.crate_paths(os.path.join(_REAL_SUB, f))
        except FileNotFoundError: return []
    leaks = [f for f in os.listdir(_REAL_SUB) if f.endswith('.crate') and any('phrasecraft-tests-' in p for p in tracks(f))]
    return json.dumps([names, order, leaks])


REAL_BEFORE = _real_fingerprint()
import tags, engine as EN
assert EN.SERATO == _FAKE, 'les tests doivent utiliser la copie de Serato'

SAMPLES_F = os.environ.get('PHRASECRAFT_TEST_SAMPLES') or os.path.join(REAL_DATA, 'tests.json')
try: SAMPLES = {k: v for k, v in json.load(open(SAMPLES_F)).items() if os.path.exists(v)}
except (OSError, ValueError): SAMPLES = {}


class Skip(Exception):
    """the test needs real Serato-tagged tracks (see SAMPLES_F) that this Mac does not have."""
EN.serato_open = lambda: False          # Serato state is simulated (tests may run while Serato is open)


def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def to_aiff(wav, dst):
    """AIFF made from the WAV sample (no analysed AIFF in the library): audio converted by afconvert, then the WAV's
    Serato ID3 chunk appended as an 'ID3 ' chunk (big-endian size), the way Serato stores its tags in AIFF."""
    import subprocess, struct
    subprocess.run(['afconvert', '-f', 'AIFF', '-d', 'BEI16', wav, dst], check=True)
    w = open(wav, 'rb').read(); pos = 12; id3 = None
    while pos + 8 <= len(w):
        cid, cs = w[pos:pos + 4], struct.unpack('<I', w[pos + 4:pos + 8])[0]
        if cid == b'id3 ': id3 = w[pos + 8:pos + 8 + cs]
        pos += 8 + cs + (cs & 1)
    a = open(dst, 'rb').read() + b'ID3 ' + struct.pack('>I', len(id3)) + id3 + b'\0' * (len(id3) & 1)
    open(dst, 'wb').write(a[:4] + struct.pack('>I', len(a) - 8) + a[8:])


def copy(kind):
    """copy a sample + its analysis (re-keyed on the copy's path) into the temp data folder -> path of the copy."""
    src = SAMPLES.get('wav' if kind == 'aiff' else kind)
    if not src: raise Skip(f'morceau de test « {kind} » absent ({SAMPLES_F})')
    if not os.path.exists(os.path.join(REAL_DATA, 'Analyses', EN.E.ENGINE, EN.tid(src) + '.json')):
        raise Skip(f'morceau de test « {kind} » pas encore analysé par PhraseCraft')
    d = os.path.join(TMP, 'music', kind); os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, os.path.basename(src))
    if kind == 'aiff': dst = dst[:-4] + '.aiff'; to_aiff(src, dst)
    else: shutil.copy2(src, dst)
    r = json.load(open(os.path.join(REAL_DATA, 'Analyses', EN.E.ENGINE, EN.tid(src) + '.json')))
    r['path'] = dst; json.dump(r, open(EN.result_file(dst), 'w'))
    EN._cache.clear()
    return dst


def stale(p):
    """make the copy differ from what PhraseCraft would write (one of its cues left out), so that the next write really
    changes the file (the samples come from the user's library, already written: a write there is 'already up to
    date'). Returns the file's sha before that change."""
    before = sha(p)
    pt = EN._plan(p)[0]
    ours = [c for c in EN._cues_from_patch(p, pt) if c['color'] == EN.EXIT_COL]
    r = EN.write([p], exclude={p: [ours[-1]['ms']]}); assert r['written'] == 1 or r['unchanged'] == 0, r
    return before


def changed_ranges(a, b):
    """byte ranges that differ between two equal-length files."""
    A, B = open(a, 'rb').read(), open(b, 'rb').read()
    assert len(A) == len(B), 'taille de fichier modifiée'
    out, i = [], 0
    while i < len(A):
        if A[i] != B[i]:
            j = i
            while j < len(A) and A[j] != B[j]: j += 1
            out.append((i, j)); i = j
        else: i += 1
    return out


def cues(p): return tags.parse_markers2(tags.get_raw(p).get('Serato Markers2'))


def put_cue(p, pad, ms, color, name):
    """a cue the user would have placed in Serato (pad, position, colour, name) -> written in the copy."""
    from write_sections import split_entries, cue
    raw = tags.get_raw(p); m2 = raw.get('Serato Markers2')
    text = m2[2:].split(b'\0')[0].decode('latin1'); payload = tags._b64(text); head = payload[:2]
    ents, tail = split_entries(payload)
    pt, ch, expect = EN._make_patch_orig(p, raw, m2, text, payload, head, ents, tail, [pad], {pad: cue(pad, ms, color, name)}, [])
    assert EN._apply_plans([(p, pt, expect, 'test')], 'test')['written'] == 1


# ------------------------------------------------------------------ tests
def test_preview_all_pads_taken_then_replace_mode():
    """all pads after START taken by the user's cues: keep mode says so (not 'no exit found'); the replace mode
    preview shows what would be written."""
    p = copy('flac')
    try:
        EN.save_settings(dict(replace_cues=False))
        start = next(c for c in cues(p) if c['name'] in ('START', 'START ?'))
        for pad in range(start['pad'], 8):                               # 0-based pad index after START
            put_cue(p, pad, start['ms'] + 1000 * (pad + 1), '0000cc', f'MY{pad}')
        EN._cache.clear(); v = EN.preview(p)
        assert v.get('pads_full') and not v.get('proposed') and 'pads' in v['plan_error'], v.get('plan_error')
        EN.save_settings(dict(replace_cues=True)); EN._cache.clear(); v = EN.preview(p)
        assert v['replace_cues'] and any(c['color'] == EN.EXIT_COL for c in v['proposed']), v.get('plan_error')
    finally:
        EN.save_settings(dict(replace_cues=False))


def test_cue_mode_keep_mine_or_replace_all():
    """keep (default): a cue placed by the user (unnamed, any name: other tools' cues too) is never touched and only
    the free pads are used; replace: every cue goes except START and the countdown."""
    p = copy('flac')
    try:
        EN.save_settings(dict(replace_cues=False)); EN.write([p])
        start = next(c for c in cues(p) if c['name'] in ('START', 'START ?'))
        mine = next(c for c in cues(p) if c['color'] == EN.EXIT_COL and c['pad'] > start['pad'])
        put_cue(p, mine['pad'] - 1, mine['ms'], '0000cc', '')            # the user's own unnamed cue on that pad
        if 8 not in [c['pad'] for c in cues(p)]: put_cue(p, 7, cues(p)[-1]['ms'] + 2000, '00cc00', 'E5')  # another tool's
        user = [(c['pad'], c['ms'], c['name']) for c in cues(p) if c['color'] in ('0000cc', '00cc00')]
        anchors = [(c['pad'], c['ms'], c['name']) for c in cues(p) if c['name'] == 'START' or 'BAR' in c['name']]
        EN.write([p])
        now = [(c['pad'], c['ms'], c['name']) for c in cues(p)]
        assert all(u in now for u in user), ('garder : cue perso perdu', user, now)
        EN.save_settings(dict(replace_cues=True)); EN._cache.clear()
        res = EN.write([p]); assert res['written'] == 1, res
        now = [(c['pad'], c['ms'], c['name']) for c in cues(p)]
        assert not any(c['color'] in ('0000cc', '00cc00') for c in cues(p)), ('remplacer : cue perso resté', now)
        assert all(a in now for a in anchors), ('START / décompte perdu', anchors, now)
        assert any(c['color'] == EN.EXIT_COL for c in cues(p)), 'aucune sortie écrite'
    finally:
        EN.save_settings(dict(replace_cues=False))


def test_paths_data_folder():
    paths.ensure()
    for d in (paths.RESULTS, paths.PEAKS, paths.MODELS, paths.BACKUPS, paths.LOGS):
        assert os.path.isdir(d) and d.startswith(TMP), d
    assert os.path.exists(os.path.join(paths.DATA, 'LISEZ-MOI.txt'))
    assert paths.track_root('/Volumes/Disque/_Serato_') == '/Volumes/Disque/'
    assert paths.track_root(os.path.expanduser('~/Music/_Serato_')) == '/'


def test_update_keeps_user_work():
    """installing a new version only replaces the app: a fresh engine process (= the new version) started on the data
    folder of the previous one finds the settings, cue names, analyses and backups, and does not show the start guide."""
    import subprocess
    p = copy('flac')
    EN.save_settings(dict(lang='en', cue_lang='en', cue_names={'chorus': 'HOOK'}, exit_min_bars=8))
    stale(p); res = EN.write([p]); assert res['written'] == 1, res
    try:
        out = subprocess.run([sys.executable, '-c', f"""
import sys, json; sys.path[:0] = {[HERE, os.path.join(HERE, 'app'), os.path.join(os.path.dirname(HERE), 'base')]!r}
import engine as EN
st = EN.settings()
print(json.dumps(dict(first=EN.FIRST_RUN, lang=st['lang'], hook=EN.CN.names()['chorus'], bars=st['exit_min_bars'],
                      state=EN.analysis_state({p!r}), backups=len(EN.paths.backup_dirs()))))"""],
            capture_output=True, text=True, env=dict(os.environ)).stdout.strip().split('\n')[-1]
        d = json.loads(out)
        assert d == dict(first=False, lang='en', hook='HOOK', bars=8, state='ok', backups=d['backups']) and d['backups'] >= 1, d
    finally:
        EN.save_settings(dict(lang='fr', cue_lang='fr', cue_names={}, exit_min_bars=16))


def test_write_exits_all_formats_then_undo():
    """exits on FLAC / MP3 / WAV / AIFF: only Serato tag bytes change, size kept, cues as planned, undo = original bytes."""
    EN.save_settings(dict(exit_min_bars=8))           # different window from what is in the files -> real change
    try:
        for kind in ('flac', 'mp3', 'wav', 'aiff'):
            p = copy(kind); stale(p); orig = os.path.join(os.path.dirname(p), 'orig-' + os.path.basename(p)); shutil.copy2(p, orig)
            before = [c['name'] for c in cues(p)]
            res = EN.write([p])
            assert res['written'] == 1 and not res['errors'], (kind, res)
            after = cues(p)
            assert os.path.getsize(p) == os.path.getsize(orig), kind
            kept = [n for n in before if n.strip().upper() == 'START' or n.strip().upper().endswith(('BARS', 'BAR'))]
            assert all(n in [c['name'] for c in after] for n in kept), (kind, 'START/décompte perdu')
            for a, b in changed_ranges(p, orig):                  # every changed byte is inside a Serato tag
                blk = open(orig, 'rb').read()[max(0, a - 4000):b]
                assert b'Serato' in blk or b'SERATO' in blk, (kind, 'octets hors tag modifiés', a, b)
            if kind in ('mp3', 'aiff'):                             # Markers_ (pads 1-5, read first by Serato) mirrored
                import markers_legacy as ML
                legacy = {i: ML.decode(e) for i, e in enumerate(ML.entries(tags.get_raw(p)['Serato Markers_'])) if i < 5}
                for c in after:
                    if c['pad'] <= 5:
                        assert legacy[c['pad'] - 1] and legacy[c['pad'] - 1]['ms'] == c['ms'], ('Markers_', c)
            u = EN.undo(res['backup'])
            assert u['restored'] >= 1 and not u['skipped'], (kind, u)
            assert sha(p) == sha(orig), (kind, 'annulation incomplète')
    finally:
        EN.save_settings(dict(exit_min_bars=16))


def drop_cue_zone(p):
    """the copy as a track Serato analysed but never gave a cue zone (Serato 5, FLAC with no cue yet): its Serato
    Markers2 (and Markers_ in ID3) removed, their bytes given back to the tag's padding (same file size)."""
    data = open(p, 'rb').read(); ext = os.path.splitext(p)[1].lower()
    if ext == '.flac':
        blocks, end = EN._flac_meta(data); vi = [i for i, b in enumerate(blocks) if b[0] == 4][0]
        blk = blocks[vi][1]; vl = struct.unpack('<I', blk[:4])[0]; n = struct.unpack('<I', blk[4 + vl:8 + vl])[0]
        q = 8 + vl; items = []
        for _ in range(n):
            l = struct.unpack('<I', blk[q:q + 4])[0]; items.append(blk[q + 4:q + 4 + l]); q += 4 + l
        keep = [it for it in items if it.split(b'=', 1)[0].upper() != b'SERATO_MARKERS_V2']
        nb = blk[:4 + vl] + struct.pack('<I', len(keep)) + b''.join(struct.pack('<I', len(it)) + it for it in keep) + blk[q:]
        freed = len(blk) - len(nb); blocks[vi][1] = nb
        pad = [b for b in blocks if b[0] == 1][-1]; pad[1] = b'\0' * (len(pad[1]) + freed)
        meta = b''.join(bytes([(t & 0x7f) | (0x80 if i == len(blocks) - 1 else 0)]) + len(b).to_bytes(3, 'big') + b
                        for i, (t, b) in enumerate(blocks))
        out = data[:4] + meta + data[end:]
    else:
        if ext == '.mp3': o = 0
        else:
            big = ext != '.wav'; pos = 12; ch = {}
            while pos + 8 <= len(data):
                cid = data[pos:pos + 4]; cs = struct.unpack('>I' if big else '<I', data[pos + 4:pos + 8])[0]
                if cid in (b'id3 ', b'ID3 '): ch.setdefault(cid, pos + 8)
                pos += 8 + cs + (cs & 1)
            o = ch.get(b'id3 ', ch.get(b'ID3 ')) if ext == '.wav' else ch.get(b'ID3 ', ch.get(b'id3 '))
        v = data[o + 3]; size = tags._syncsafe(data[o + 6:o + 10]); body = data[o + 10:o + 10 + size]
        dec = (lambda b: int.from_bytes(b, 'big')) if v == 3 else tags._syncsafe
        i, frames = 0, []
        while i + 10 <= len(body) and body[i] != 0:
            fs = dec(body[i + 4:i + 8]); frames.append(body[i:i + 10 + fs]); i += 10 + fs
        keep = [fr for fr in frames if not (fr[:4] == b'GEOB' and (b'Serato Markers2\0' in fr[:80] or b'Serato Markers_\0' in fr[:80]))]
        nb = b''.join(keep); nb += b'\0' * (size - len(nb))
        out = data[:o + 10] + nb + data[o + 10 + size:]
    assert len(out) == len(data)
    open(p, 'wb').write(out); EN._cache.clear()
    assert 'Serato Markers2' not in tags.get_raw(p) and EN.m2_missing(p)


def test_track_without_cue_zone_gets_proposals_start_and_undo():
    """a track Serato never gave a cue zone (new FLAC, no cue yet): the preview proposes cues as usual, a START chosen
    in the app is written with its countdown, the zone made is Serato's own, size and audio kept, undo puts it back."""
    for kind in ('flac', 'mp3', 'wav', 'aiff'):
        p = copy(kind); drop_cue_zone(p); bare = sha(p); size = os.path.getsize(p)
        pv = EN.preview(p)
        assert not pv.get('plan_error') and pv['proposed'], (kind, pv.get('plan_error'))
        assert pv.get('start_proposal') and pv['start_proposal']['cands'], (kind, 'pas de START proposé')
        assert sha(p) == bare and not tags.VIRTUAL, (kind, "l'aperçu a écrit")
        k = 8                                                   # START on bar 9: room for 8 / 4 BARS before
        res = EN.write([p], starts={p: dict(k=k)})
        assert res['written'] == 1 and not res['errors'], (kind, res)
        assert os.path.getsize(p) == size, kind
        names = [c['name'] for c in cues(p)]
        assert 'START' in names and any(n.endswith('BARS') for n in names), (kind, names)
        h = EN.track_history(p)
        assert h and any('→' in c for c in h[0]['changes']), (kind, h[:1])
        if kind != 'flac': assert 'Serato Markers_' in tags.get_raw(p), kind
        u = EN.undo(res['backup']); assert u['files'] == 1 and not u['skipped'], (kind, u)
        assert sha(p) == bare, (kind, 'annulation incomplète')


def test_track_never_analysed_in_serato_says_so():
    """no Serato grid at all (never analysed in Serato): the preview and the write say to analyse it in Serato (not
    'grid off', not a crash), no START proposed, nothing written, not put in the 'grid to check' crate."""
    p = copy('flac'); drop_cue_zone(p)
    d = open(p, 'rb').read().replace(b'SERATO_TEMPO_MAP=', b'XERATO_TEMPO_MAP=').replace(b'SERATO_BEATGRID=', b'XERATO_BEATGRID=')
    open(p, 'wb').write(d); EN._cache.clear(); before = sha(p)
    assert EN.status(p)['nogrid'] and not EN.status(copy('mp3'))['nogrid'], 'liste : non analysé dans Serato'
    msg = EN.human_error(ValueError('pas de grille Serato'))
    pv = EN.preview(p)
    assert pv['grid']['state'] == 'none' and pv.get('plan_error') == msg and not pv.get('start_proposal'), pv.get('plan_error')
    r = EN.write([p], starts={p: dict(k=8)})
    assert r['written'] == 0 and [e['error'] for e in r['errors']] == [msg], r
    assert sha(p) == before and 'grid' not in EN.track_checks(p)


def test_rewrite_is_idempotent():
    p = copy('flac'); stale(p)
    assert EN.write([p])['written'] == 1; first = sha(p)
    res = EN.write([p])                                   # same plan again: nothing to change, file untouched
    assert res['written'] == 0 and res['unchanged'] == 1 and sha(p) == first, 'réécrire change le fichier'


def test_structure_without_start():
    p = copy('nostart'); stale(p); orig = sha(p)
    before = cues(p)
    perso = [c['name'] for c in before if c['name'] and c['color'] != 'cc00cc']
    res = EN.write([p])
    assert res['written'] == 1, res
    after = cues(p)
    assert all(n in [c['name'] for c in after] for n in perso), 'cue perso perdu'
    assert any(c['color'] == 'cc00cc' for c in after), 'aucune structure écrite'
    EN.undo(res['backup']); assert sha(p) == orig


def test_chosen_start_countdown_on_bars():
    """START chosen in the app: countdown exactly 16/8/4 bars before, everything on bar lines."""
    p = copy('nostart')
    sp = EN.start_proposal(p); assert sp and sp['cands'], 'pas de START proposé'
    k = max(c['k'] for c in sp['cands'] if c['k'] >= 4)
    res = EN.write([p], starts={p: dict(k=k, auto=False)})
    assert res['written'] == 1, res
    _, ba = tags.grid_beat_times(p, tags.get_raw(p))
    cs = {c['name']: ba(c['ms'] / 1000) / 4 for c in cues(p)}
    assert abs(cs['START'] - k) < 0.01, cs
    for n in (16, 8, 4):
        if n <= k: assert abs(cs[f'{n} BARS'] - (k - n)) < 0.01, (n, cs)
    assert all(abs(b - round(b)) < 0.01 for name, b in cs.items() if name.endswith('BARS') or name == 'START')


def test_auto_start_only_when_sure():
    p = copy('nostart'); sp = EN.start_proposal(p)
    res = EN.write([p], auto_sure=True)
    names = [c['name'] for c in cues(p)]
    perso = EN.status(p)['perso']
    if sp['sure'] and not perso: assert 'START ?' in names, names
    else: assert 'START ?' not in names and 'START' not in names, (names, 'START ? posé alors que cues perso ou pas sûr')


def test_excluded_cue_not_written():
    """a proposed cue switched off in the preview is not written; the others are."""
    p = copy('flac'); v = EN.preview(p)
    mag = [c for c in v['proposed'] if c['color'] == 'cc00cc']; assert len(mag) >= 2, v['proposed']
    off = mag[0]; res = EN.write([p], exclude={p: [off['ms']]})
    assert res['written'] == 1, res
    after = cues(p)
    assert not any(c['name'] == off['name'] and abs(c['ms'] - off['ms']) <= 5 for c in after), 'cue désactivé écrit'
    assert any(c['name'] == mag[1]['name'] and abs(c['ms'] - mag[1]['ms']) <= 5 for c in after), 'autre cue perdu'


def test_manual_start_any_bar():
    """START put by hand on any bar (not one of the 3 candidates)."""
    p = copy('nostart'); v = EN.preview(p); bars = v['bars']
    cands = {c['k'] for c in v['start_proposal']['cands']}
    k = next(b[0] for b in bars if b[0] >= 6 and b[0] not in cands)
    res = EN.write([p], starts={p: dict(k=k, auto=False)}); assert res['written'] == 1, res
    _, ba = tags.grid_beat_times(p, tags.get_raw(p))
    st = [c for c in cues(p) if c['name'] == 'START'][0]
    assert abs(ba(st['ms'] / 1000) / 4 - k) < 0.01


def test_written_cues_quantized_on_grid():
    """every cue PhraseCraft writes sits on a beat of the Serato grid (±1 ms), exits and countdown on bar lines."""
    for kind, kw in (('flac', {}), ('mp3', {}), ('wav', {}), ('nostart', 'start')):
        p = copy(kind); before = {(c['name'], c['ms']) for c in cues(p)}
        if kw == 'start':
            k = EN.start_proposal(p)['cands'][0]['k']; EN.write([p], starts={p: dict(k=k, auto=False)})
        else: EN.write([p])
        _, ba = tags.grid_beat_times(p, tags.get_raw(p))
        new = [c for c in cues(p) if (c['name'], c['ms']) not in before or c['color'] == 'cc00cc']   # all ours
        assert new, kind
        for c in new:
            b = ba(c['ms'] / 1000)
            t_exact = EN.beat_time(ba, round(b))
            assert abs(c['ms'] / 1000 - t_exact) < 0.0011, (kind, c, 'hors grille')
            if c['color'] == 'cc00cc' or c['name'].endswith('BARS') or c['name'] == 'START':
                assert round(b) % 4 == 0, (kind, c, 'pas sur une ligne de mesure')


def test_move_existing_start_on_grid():
    """the user's START moved 4 bars later: same countdown counts, exactly n bars before, all on bar lines;
    START name/colour kept; personal cues kept; exits recomputed after the new START."""
    p = copy('flac'); before = cues(p)
    _, ba = tags.grid_beat_times(p, tags.get_raw(p))
    st0 = [c for c in before if c['name'].strip().upper() == 'START'][0]
    k0 = round(ba(st0['ms'] / 1000) / 4); k = k0 + 4
    counts = sorted(int(c['name'].split()[0]) for c in before if c['name'].upper().endswith(('BARS', 'BAR')))
    res = EN.write([p], starts={p: dict(k=k, move=True)}); assert res['written'] == 1, res
    after = cues(p); pos = {c['name']: ba(c['ms'] / 1000) / 4 for c in after}
    st = [c for c in after if c['name'] == st0['name']][0]
    assert abs(pos[st0['name']] - k) < 0.01 and st['color'] == st0['color'], (pos, st)
    for n in set(counts) | set(EN.countdown(k)):          # usual 16/8/4 that fit are always there after a move
        if n <= k: assert abs(pos[f'{n} BARS' if n > 1 else '1 BAR'] - (k - n)) < 0.01, (n, pos)
    assert all(ba(c['ms'] / 1000) / 4 > k for c in after if c['color'] == 'cc00cc'), 'sortie avant le START'
    EN.undo(res['backup'])


def test_move_start_adds_countdown_that_now_fits():
    """START moved later: a count that did not fit before (8 BARS with START at bar 5) appears (Gradur case)."""
    p = copy('nostart'); sp = EN.start_proposal(p)
    EN.write([p], starts={p: dict(k=4, auto=False)})                       # START at bar index 4 -> only 4 BARS
    names = [c['name'] for c in cues(p)]; assert '4 BARS' in names and '8 BARS' not in names, names
    EN.write([p], starts={p: dict(k=8, move=True)})                         # moved to bar index 8 -> 8 + 4 BARS
    _, ba = tags.grid_beat_times(p, tags.get_raw(p)); pos = {c['name']: ba(c['ms'] / 1000) / 4 for c in cues(p)}
    assert abs(pos['START'] - 8) < 0.01 and abs(pos['8 BARS']) < 0.01 and abs(pos['4 BARS'] - 4) < 0.01, pos


def test_complete_countdown_setting():
    """Gradur case: START at bar index 8 with only 4 BARS. Setting off -> nothing added; on -> 8 BARS proposed and
    written, START unchanged."""
    p = copy('nostart')
    v = EN.preview(p, dict(k=8, auto=False)); eight = [c['ms'] for c in v['proposed'] if c['name'] == '8 BARS']
    assert eight, v['proposed']
    EN.write([p], starts={p: dict(k=8, auto=False)}, exclude={p: eight})        # START + 4 BARS only
    k, miss = EN.missing_countdown(p); assert k == 8 and miss == [8], (k, miss)
    assert '8 BARS' not in [c['name'] for c in EN.preview(p)['proposed']], 'ajouté alors que le réglage est off'
    EN.save_settings(dict(complete_countdown=True))
    try:
        res = EN.write([p]); assert res['written'] == 1, res
    finally:
        EN.save_settings(dict(complete_countdown=False))
    _, ba = tags.grid_beat_times(p, tags.get_raw(p)); pos = {c['name']: ba(c['ms'] / 1000) / 4 for c in cues(p)}
    assert abs(pos['8 BARS'] - 0) < 0.01 and abs(pos['4 BARS'] - 4) < 0.01 and abs(pos['START'] - 8) < 0.01, pos


def test_validate_auto_start():
    """'START ?' is written in the official START colour; validating renames it to 'START' (same place, same colour)."""
    for recolor in (True,):
        p = copy('nostart'); k = EN.start_proposal(p)['cands'][0]['k']
        EN.write([p], starts={p: dict(k=k, auto=True)})
        q = [c for c in cues(p) if c['name'] == 'START ?'][0]
        res = EN.validate_starts([p], recolor=recolor); assert res['written'] == 1, res
        v = [c for c in cues(p) if c['name'] == 'START'][0]
        assert q['color'] == 'cc0000' and v['ms'] == q['ms'] and v['color'] == 'cc0000', (q, v)
        assert not any(c['name'] == 'START ?' for c in cues(p))


def test_wipe_cues_then_undo():
    for kind in ('flac', 'mp3', 'wav'):
        p = copy(kind); h = sha(p)
        res = EN.wipe_cues([p]); assert res['written'] == 1, res
        assert cues(p) == [], (kind, cues(p))
        EN.undo(res['backup']); assert sha(p) == h, kind


def test_learning_new_user_uses_base_then_revert():
    """new user (few STARTs of his own): training mixes the shipped base examples, writes a detector + history;
    revert restores the previous one; counts() sees the validated STARTs."""
    import learn, pickle
    for k in ('flac', 'mp3', 'wav'): copy(k)                       # 3 tracks with a validated START
    c = learn.counts(); assert c['validated'] >= 3, c
    msg = learn.train(); assert 'réentraîné' in msg, msg
    m = pickle.load(open(learn.MODEL, 'rb')); h = learn.history()
    assert h[-1]['adopted'] and h[-1]['n_base'] > 1000 and h[-1]['n_user'] >= 1, h[-1]
    first = os.path.getmtime(learn.MODEL)
    learn.train(force=True); assert os.path.exists(learn.PREV)
    assert 'rétabli' in learn.revert()
    assert pickle.load(open(learn.MODEL, 'rb'))['date'] == m['date']



def test_detector_from_an_older_version_is_replaced_not_used():
    """a user updating from 0.5.x: their own START detector (42 features) and feature cache are never fed the new
    features (crash) — the shipped detector proposes STARTs until a retraining on the user's STARTs replaces it;
    the old detector is not offered as 'previous'."""
    import learn, pickle
    from sklearn.ensemble import HistGradientBoostingClassifier
    for k in ('flac', 'mp3', 'wav'): copy(k)
    old = HistGradientBoostingClassifier(max_iter=5).fit(np.random.rand(40, 42), np.arange(40) % 2 == 0)
    for f in (learn.MODEL, learn.PREV): pickle.dump(dict(model=old, sure=0.3, max_bars=64), open(f, 'wb'))
    pickle.dump({'x': ((0, 0), np.zeros((3, 42)), np.arange(3), 1)}, open(learn.CACHE, 'wb'))
    EN._model.clear()
    try:
        assert EN.start_model_outdated() and EN.start_model()['version'] == __import__('start_eval').VERSION
        p = copy('nostart'); sp = EN.start_proposal(p); assert sp and sp['cands'], 'pas de START proposé'
        assert not learn.has_prev() and 'Pas de détecteur' in learn.revert()
        msg = learn.train(); assert 'réentraîné' in msg, msg
        m = pickle.load(open(learn.MODEL, 'rb'))
        assert m['version'] == __import__('start_eval').VERSION and m['model'].n_features_in_ == 61 and set(m['conf_pct']) == {'25', '50', '75'}
        EN._model.clear(); assert not EN.start_model_outdated() and EN.start_model()['tids'] == m['tids']
    finally:
        for f in (learn.MODEL, learn.PREV, learn.CACHE):
            if os.path.exists(f): os.unlink(f)
        EN._model.clear()

def test_phrasecraft_crates_fill_and_empty():
    """a 'START ?' puts the track in PhraseCraft%%START ? à vérifier; validating it empties the crate; crates and
    order entries are written in the (temporary) Serato library only, never in the real one."""
    real_before = sorted(os.listdir(_REAL_SUB))
    p = copy('nostart'); k = EN.start_proposal(p)['cands'][0]['k']
    EN.write([p], starts={p: dict(k=k, auto=True)})                 # writes START ? -> crate updated
    f = os.path.join(EN.SUB, 'PhraseCraft%%START auto à vérifier.crate')
    assert os.path.exists(f) and p in EN.E.crate_paths(f, EN.ROOT), 'morceau absent de la caisse'
    order = open(os.path.join(EN.SERATO, 'neworder.pref'), 'rb').read().decode('utf-16-be')
    assert '[crate]PhraseCraft%%START auto à vérifier' in order and '[crate]PhraseCraft\n' in order
    EN.validate_starts([p])
    assert p not in EN.E.crate_paths(f, EN.ROOT), 'caisse non vidée après validation'
    order = open(os.path.join(EN.SERATO, 'neworder.pref'), 'rb').read().decode('utf-16-be').split('\n')
    assert order[1] == '[crate]PhraseCraft', ('caisse PhraseCraft pas en tête', order[:3])
    EN.serato_open = lambda: True                                    # Serato open: kept pending, nothing written
    try:
        EN.write([p], starts={p: dict(k=k, auto=True, move=True)}) if False else None
        d = EN._crate_state(); d['pending'] = True; json.dump(d, open(EN.CRATES_F, 'w'))
        r = EN.crates_sync(); assert r['pending'] and not r['written'], r
    finally:
        EN.serato_open = lambda: False
    assert EN.crates_sync()['written']
    assert sorted(os.listdir(_REAL_SUB)) == real_before, 'vraies caisses Serato modifiées !'


def test_changed_in_serato_checked_with_progress():
    """a track of a PhraseCraft crate saved by Serato is found at once, checked again (in parallel, with progress),
    then not checked again until it changes."""
    p = copy('flac')
    d = EN._crate_state(); d['grid'] = sorted(set(d['grid']) | {p}); d.setdefault('mtimes', {})[p] = 0
    json.dump(d, open(EN.CRATES_F, 'w'))
    assert p in EN.crates_changed()
    seen = []
    r = EN.crates_watch(lambda k, n: seen.append((k, n)))
    assert r and r['checked'] >= 1 and r['fixed'] + r['still'] <= r['checked'], r
    assert seen and seen[-1][0] == seen[-1][1], seen                     # progress reaches the end
    assert p not in EN.crates_changed(), 'revérifié sans changement'
    os.utime(p, None); assert p in EN.crates_changed() or p not in {q for k in EN.CHECKS for q in EN._crate_state()[k]}


def test_rewrite_identical_touches_nothing_and_structure_start_not_off():
    """a track without START gets its structure; its first cue (start of the track, quantized onto the nearest beat,
    possibly before the grid's first beat) is never 'Cues à recaler'; rewriting it again changes nothing: no write,
    no backup, reported as already up to date."""
    p = copy('nostart'); stale(p)
    r1 = EN.write([p]); assert r1['written'] == 1, r1
    assert not EN.off_grid_cues(p), EN.off_grid_cues(p)
    before = open(p, 'rb').read()
    r2 = EN.write([p]); assert r2['written'] == 0 and r2['unchanged'] == 1 and r2['backup'] is None, r2
    assert open(p, 'rb').read() == before


def test_undo_one_track_of_a_write_and_history():
    """a write of two tracks: the history of one says what changed (pad: before -> after); putting back only that
    one restores its exact bytes, leaves the other written, and the backup still offers the other one."""
    a, b = copy('flac'), copy('mp3')
    stale(a); stale(b); sa, sb = sha(a), sha(b)
    r = EN.write([a, b]); assert r['written'] == 2, r
    wa, wb = sha(a), sha(b); assert wa != sa and wb != sb
    h = EN.track_history(a)
    assert h and h[0]['dir'] == r['backup'] and h[0]['restorable'], h[:1]
    assert any('→' in c for c in h[0]['changes']), h[0]['changes']
    u = EN.undo(r['backup'], [a]); assert u['files'] == 1 and not u['skipped'], u
    assert sha(a) == sa and sha(b) == wb, 'mauvais fichier restauré'
    fs = {f['path']: f for f in EN.backup_files(r['backup'])}
    assert fs[b]['restorable'] and not fs[a]['restorable']
    assert any(x['dir'] == r['backup'] and x['files'] == 1 for x in EN.backups())
    assert not [x for x in EN.track_history(a) if x['dir'] == r['backup']], 'déjà remis : ne doit plus être proposé'
    EN.undo(r['backup']); assert sha(b) == sb and not any(x['dir'] == r['backup'] for x in EN.backups())


def test_grid_refused_then_fixed_is_ready_to_write():
    """a track refused for its grid waits for its cues; once its grid is fine it is offered 'Écrire maintenant';
    once written it is no longer offered."""
    p = copy('flac'); stale(p)
    EN._awaiting_note([dict(path=p, error=EN.GRID_REFUSED + ' : refais-la')], [])
    assert p in EN._crate_state()['awaiting']
    assert p in EN.awaiting_ready(), 'grille bonne + cues à écrire : doit être proposé'
    EN.write([p])
    assert p not in EN._crate_state()['awaiting'] and p not in EN.awaiting_ready()


def test_structure_first_cue_on_first_bar_line():
    """without START, the first section (start of the file) is written on the grid's first bar line at/after 0:00
    (user 2026-12-06), whatever its label; no two cues at the same place."""
    p = copy('nostart'); stale(p); EN.write([p])
    raw = tags.get_raw(p); _, ba = tags.grid_beat_times(p, raw)
    ours = sorted((c for c in tags.parse_markers2(raw['Serato Markers2']) if c['color'] == EN.EXIT_COL), key=lambda c: c['ms'])
    b = ba(ours[0]['ms'] / 1000)
    assert abs(b / 4 - round(b / 4)) < 0.02 or ours[0]['ms'] <= 50, (ours[0], b)
    assert ba(max(0, ours[0]['ms'] - 1) / 1000) > ba(0) - 4, 'pas la première mesure'
    assert len({c['ms'] for c in ours}) == len(ours), 'deux cues au même endroit'


def test_no_exit_can_be_approved():
    """'Sans sortie trouvée' (from a write) leaves its crate when the user approves, and stays out after a rewrite
    that again finds no exit, as long as the START does not move."""
    p = copy('flac')
    EN.crates_update([p], {p: True}); assert p in EN._crate_state()['noexit']
    EN.accept(p, 'noexit'); assert p not in EN._crate_state()['noexit'], 'approbation ignorée'
    EN.crates_update([p], {p: True}); assert p not in EN._crate_state()['noexit'], 'revenu après réécriture'


def test_fallback_exit_when_nothing_found():
    """no exit candidate (short edit, only verses): one 'FIN 8' 8+ bars before the end, on a 4-bar phrase from START."""
    import write_outs as WO
    p = copy('flac'); keep = WO.candidates
    WO.candidates = lambda r, ba, S: []
    try: pt = EN._plan(p)[0]
    finally: WO.candidates = keep
    raw = tags.get_raw(p); _, ba = tags.grid_beat_times(p, raw)
    S = [c for c in tags.parse_markers2(raw['Serato Markers2']) if c['name'].strip().upper() in ('START', 'START ?')][0]['ms']
    ours = [c for c in EN._cues_from_patch(p, pt) if c['color'] == EN.EXIT_COL]
    assert [c['name'] for c in ours] == ['FIN 8'], ours
    r = json.load(open(EN.result_file(p))); end = r['segments'][-1]['end']
    bars = (ba(ours[0]['ms'] / 1000) - ba(S / 1000)) / 4
    assert abs(bars / 4 - round(bars / 4)) < 0.02 and bars >= 4, bars
    assert (ba(end) - ba(ours[0]['ms'] / 1000)) / 4 >= 8


def test_manual_start_on_structure_track_replaces_old_structure():
    """structure written (no START), then the user puts a START by hand in Serato: our old structure cues (magenta,
    names like 'COUP16') are not taken for personal cues; those before the START are removed."""
    from write_sections import split_entries, cue, make_patch
    from fusion import invert
    old = EN.settings().get('complete_countdown'); EN.save_settings(dict(complete_countdown=False))
    try:
        p = copy('nostart'); stale(p); EN.write([p])
        raw = tags.get_raw(p); m2 = raw['Serato Markers2']; _, ba = tags.grid_beat_times(p, raw)
        import write_outs as WO
        mine = [c for c in tags.parse_markers2(m2) if WO.kind(c['name']) == 'PERSO' and c['color'] != EN.EXIT_COL]
        assert EN.status(p)['perso'] == len(mine), ('nos cues de structure comptés comme perso', EN.status(p)['perso'], mine)
        text = m2[2:].split(b'\0')[0].decode('latin1'); payload = tags._b64(text)
        ents, tail = split_entries(payload)
        used = {e[1][1] for e in ents if e[0] == b'CUE'}; pad = max(used) + 1
        r = json.load(open(EN.result_file(p))); t = invert(ba, r['segments'][-1]['end'])(4 * 8)
        pt = make_patch(p, raw, m2, text, payload, payload[:2], ents, tail, [pad], {pad: cue(pad, int(t * 1000), 'cc0000', 'START')}, [])[0]
        with open(p, 'r+b') as f:
            for k, o, n in pt: f.seek(k); f.write(n)
        EN._cache.clear(); EN.write([p])
        cs = tags.parse_markers2(tags.get_raw(p)['Serato Markers2'])
        start = [c for c in cs if c['name'] == 'START'][0]
        before = [c['name'] for c in cs if c['pad'] < start['pad'] and c['color'] == EN.EXIT_COL]
        assert not before, ('ancienne structure restée avant le START', before)
        assert not [c for c in cs if re.match(r'(INTRO|COUP)', c['name'])], 'structure restée'
    finally:
        EN.save_settings(dict(complete_countdown=old))


def test_preview_explains_no_exit_until_approved():
    """'Sans sortie trouvée' comes from a write: the preview explains it too (guide), until the user approves it."""
    p = copy('flac')
    d = EN._crate_state(); d['noexit'] = sorted(set(d['noexit']) | {p})
    d.get('accepted', {}).get('noexit', {}).pop(p, None); json.dump(d, open(EN.CRATES_F, 'w'))      # fresh: not approved by an earlier test
    assert 'noexit' in EN.track_checks(p), EN.track_checks(p)
    assert 'noexit' in EN.preview(p)['checks']
    EN.accept(p, 'noexit'); assert 'noexit' not in EN.preview(p)['checks']


def test_missing_file_error_in_plain_french():
    try: EN.preview('/nulle/part/absent.flac'); raise AssertionError('pas d’erreur')
    except OSError as ex: assert 'introuvable' in EN.human_error(ex) and 'Errno' not in EN.human_error(ex)


def test_unanalysed_found_when_chosen_crates_absent():
    """'Non analysés' with crates chosen that this library does not have (or none ticked): all crates are searched."""
    p = copy('flac'); os.remove(EN.result_file(p))
    crate = os.path.join(EN.SUB, 'Autre caisse.crate'); open(crate, 'wb').write(EN._crate_bytes([p]))
    old = EN.settings()['new_roots']
    try:
        EN.save_settings(dict(new_roots=['Caisse qui n’existe pas'])); assert p in EN.new_tracks()
        EN.save_settings(dict(new_roots=[])); assert p in EN.new_tracks()
    finally:
        EN.save_settings(dict(new_roots=old)); os.remove(crate)


def test_failed_analysis_explained_in_preview():
    p = copy('flac'); json.dump(dict(path=p, error='illisible'), open(EN.result_file(p), 'w'))
    assert EN.analysis_state(p) == 'error' and 'error' in EN.preview(p)['checks']


def test_refused_cue_never_written_again_until_put_back():
    """× on a proposed exit is remembered: later writes leave it out (and say 'already up to date'), the preview
    still shows it (to put it back with +), the START / countdown are never refused; + writes it again."""
    p = copy('flac'); stale(p)
    try:
        EN.write([p])
        cs = tags.parse_markers2(tags.get_raw(p)['Serato Markers2'])
        ours = [c for c in cs if c['color'] == EN.EXIT_COL]; assert ours, cs
        x = ours[-1]; start = [c for c in cs if c['name'] == 'START'][0]
        EN.refuse(p, x['ms']); EN.refuse(p, start['ms'])
        r = EN.write([p]); assert r['written'] == 1, r
        cs2 = tags.parse_markers2(tags.get_raw(p)['Serato Markers2'])
        assert not [c for c in cs2 if abs(c['ms'] - x['ms']) < 50 and c['color'] == EN.EXIT_COL], 'cue refusé réécrit'
        assert [c for c in cs2 if c['name'] == 'START'], 'START retiré'
        assert EN.write([p])['unchanged'] == 1 and p not in EN.ready_to_write([p])
        v = EN.preview(p); assert any(abs(c['ms'] - x['ms']) < 50 for c in v['proposed']) and v['refused']
        EN.refuse(p, x['ms'], False); EN.refuse(p, start['ms'], False)
        assert EN.write([p])['written'] == 1
        assert [c for c in tags.parse_markers2(tags.get_raw(p)['Serato Markers2']) if abs(c['ms'] - x['ms']) < 50]
    finally:
        if os.path.exists(EN.REFUS_F): os.remove(EN.REFUS_F)


def test_cue_names_in_another_language_and_still_ours():
    """cue names in English: written as such; the French cues written before are still recognised as PhraseCraft's
    (replaced, never counted as personal cues); back to French: the English ones are recognised too."""
    import cuenames
    p = copy('flac'); stale(p); EN.write([p])
    fr = [c['name'] for c in cues(p) if c['color'] == EN.EXIT_COL]; assert fr
    try:
        EN.save_settings(dict(cue_lang='en'))
        assert EN.status(p)['perso'] == 0 or all(not EN._is_ours(c) for c in cues(p) if c['color'] != EN.EXIT_COL)
        assert EN.write([p])['written'] == 1
        en = [c['name'] for c in cues(p) if c['color'] == EN.EXIT_COL]
        assert en and not set(en) & set(fr) - {'SOLO 8', 'SOLO16', 'BRK 8', 'BRK 16'}, (fr, en)
        assert all(cuenames.is_ours_name(n) for n in en)
        EN.save_settings(dict(cue_lang='fr', cue_names={'chorus': 'Refrain!'}))
        assert cuenames.names()['chorus'] == 'REFRAI'
        EN.write([p]); back = [c['name'] for c in cues(p) if c['color'] == EN.EXIT_COL]
        assert all(cuenames.is_ours_name(n) for n in back) and not set(back) & set(en) - {'SOLO 8', 'SOLO16', 'BRK 8', 'BRK 16'}, back
        assert all(cuenames.is_ours_name(n) for n in en), 'anciens noms anglais plus reconnus'
    finally:
        EN.save_settings(dict(cue_lang='fr', cue_names={}))


def test_phrasecraft_crates_follow_the_app_language():
    """app in English: the PhraseCraft crates in Serato get English names, the French ones are removed (files and
    Serato's order list); back to French."""
    def have(): return sorted(os.path.basename(f)[:-6] for f in glob.glob(os.path.join(EN.SUB, 'PhraseCraft%%*.crate')))
    try:
        EN.save_settings(dict(lang='en')); EN.crates_sync()
        assert 'PhraseCraft%%Grid to check' in have() and 'PhraseCraft%%Grille à vérifier' not in have(), have()
        order = open(os.path.join(EN.SERATO, 'neworder.pref'), 'rb').read().decode('utf-16-be')
        assert 'Grid to check' in order and 'Grille à vérifier' not in order
    finally:
        EN.save_settings(dict(lang='fr')); EN.crates_sync()
    assert 'PhraseCraft%%Grille à vérifier' in have() and 'PhraseCraft%%Grid to check' not in have(), have()


def test_every_text_translated_en_es():
    """every text of the interface (L('…') in app.js) and every engine message (tr, plain errors, learning lines)
    has its English and Spanish version, with the same {placeholders}; the PhraseCraft crate names shown in the app
    are the ones written in Serato; an error comes out in the chosen language."""
    js = open(os.path.join(HERE, 'app', 'ui', 'app.js')).read()
    py = open(os.path.join(HERE, 'app', 'engine.py')).read() + open(os.path.join(HERE, 'app', 'server.py')).read()
    lit = r"'((?:[^'\\]|\\.)*)'"
    keys = set(re.findall(r"\bL\(" + lit, js)) | set(re.findall(r"\bL\([^()]*?[?:] \(?" + lit, js))
    keys |= set(re.findall(r"\btr\(" + lit, py)) | {fr for _, fr in EN._PLAIN} | {fr for _, fr in EN._LEARN}
    import inspect
    keys |= set(re.findall(r"return " + lit, inspect.getsource(EN._human_fr)))        # system errors (disk full…)
    keys.discard('French text')
    for lang in ('en', 'es'):
        d = json.load(open(os.path.join(HERE, 'app', 'ui', 'i18n', lang + '.json')))
        miss = sorted(k for k in keys if k not in d)
        assert not miss, f'{lang} : {len(miss)} textes sans traduction, ex. {miss[:40]}'
        bad = [k for k in d if set(re.findall(r'\{\w+\}', k)) != set(re.findall(r'\{\w+\}', d[k]))]
        assert not bad, f'{lang} : variables différentes dans {bad[:3]}'
        for k, name in EN.CHECK_NAMES['fr'].items():           # same crate names in the app and in Serato
            assert d[name] == EN.CHECK_NAMES[lang][k], (lang, name, d[name], EN.CHECK_NAMES[lang][k])
    try:
        EN.save_settings(dict(lang='en'))
        assert EN.human_error(Exception('format non géré')).startswith('Format not supported'), EN.human_error(Exception('format non géré'))
    finally:
        EN.save_settings(dict(lang='fr'))
    assert EN.human_error(Exception('format non géré')).startswith('Format non pris en charge')


def test_accented_name_either_unicode_form():
    """an analysis stored under the NFD form of an accented path is found from the NFC form (and back)."""
    import unicodedata
    p = copy('flac'); d = os.path.dirname(p)
    q = os.path.join(d, 'Gyne\u0301co test.flac'); shutil.copy2(p, q)          # NFD name
    r = json.load(open(EN.result_file(p))); r['path'] = q; json.dump(r, open(EN.result_file(q), 'w'))
    nfc = unicodedata.normalize('NFC', q); assert nfc != q
    assert EN.result_file(nfc) == EN.result_file(q) and EN.analysis_state(nfc) == 'ok'


def test_lucid_tempo_map_negative_ticks():
    """Lucid grid: the anchor is beat 0 even when segments start before it (Pixies case)."""
    import struct
    def seg(tick, bpm): return struct.pack('>qdd', tick, bpm, 0.25) + bytes.fromhex('010000000000000000')
    tm = bytes.fromhex('02000001') + struct.pack('>dI', 15.84, 3) + seg(-15360, 76.0) + seg(0, 80.0) + seg(3840, 100.0)
    _, ba = tags.grid_beat_times('x.flac', {'Serato Tempo Map': tm})
    assert abs(ba(15.84) - 0) < 1e-6, ba(15.84)                              # anchor = beat 0
    assert abs(EN.beat_time(ba, -16) - (15.84 - 16 * 60 / 76.0)) < 1e-4      # before: first tempo, backwards
    assert abs(EN.beat_time(ba, 4) - (15.84 + 4 * 60 / 80.0)) < 1e-4         # 0..4 at 80 BPM
    assert abs(EN.beat_time(ba, 8) - (15.84 + 4 * 60 / 80.0 + 4 * 60 / 100.0)) < 1e-4


def test_cues_off_grid_after_grid_change_and_bad_grid_blocks_writing():
    """user moves the grid in Serato after writing: our cues are detected off-grid ('Cues à recaler') and a new
    write puts them back on the bars; a grid that does not fit the music blocks writing."""
    p = copy('nostart'); EN.write([p])                              # structure cues, on the grid's bars
    assert not EN.off_grid_cues(p), EN.off_grid_cues(p)
    pt, dt = EN.plan_grid(p, 0.5)                                    # simulate: the grid moved by half a beat
    with open(p, 'r+b') as f:
        for k, o, n in pt: f.seek(k); f.write(n)
    EN._cache.clear()
    assert EN.off_grid_cues(p), 'cues décalés non détectés'
    assert 'offgrid' in EN.check_track(p)
    EN.write([p]); assert not EN.off_grid_cues(p), 'réécriture non recalée'
    real = EN.grid_check
    EN.grid_check = lambda q: dict(state='flex')
    try:
        try: EN._plan(p); raise AssertionError('écriture permise sur une grille qui ne colle pas')
        except ValueError as e: assert 'grille' in str(e)
    finally:
        EN.grid_check = real


def test_accept_grid_lets_track_leave_crate_and_allows_writing():
    """'la grille est bonne pour moi': out of 'Grille à vérifier', writing allowed; a later grid change re-checks."""
    p = copy('flac'); real = EN.grid_check
    EN.grid_check = lambda q: dict(state='flex', flex=True)
    try:
        assert 'grid' in EN.check_track(p)
        try: EN._plan(p); raise AssertionError('écriture permise')
        except ValueError: pass
        EN.accept(p, 'grid')
        assert 'grid' not in EN.check_track(p)
        EN._plan(p)                                                      # writing allowed now
        os.utime(p, (time.time() + 5, time.time() + 5))                  # Serato re-saves the file (play count...)
        assert 'grid' not in EN.check_track(p), 'accord perdu alors que la grille n’a pas changé'
        sig = EN._signature
        EN._signature = lambda q, c: 'grille-refaite'                    # grid really redone in Serato
        try: assert 'grid' in EN.check_track(p), 'pas revérifié après changement de grille'
        finally: EN._signature = sig
    finally:
        EN.grid_check = real


def test_file_changed_between_plan_and_write():
    """a file modified elsewhere (e.g. Serato saved cues) after planning must be left untouched."""
    p = copy('flac'); pt, ch, expect, mode = EN._plan(p)
    k, o, n = pt[0]
    with open(p, 'r+b') as f: f.seek(k); f.write(bytes([o[0] ^ 1]))  # simulate an outside change inside the tag
    snapshot = sha(p)
    real_plan = EN._plan
    EN._plan = lambda q, s=None: (pt, ch, expect, mode)                 # write with the stale plan
    try: res = EN.write([p])
    finally: EN._plan = real_plan
    assert res['written'] == 0 and res['errors'], res
    assert sha(p) == snapshot, 'fichier modifié malgré le changement extérieur'


def test_serato_open_blocks_writes():
    p = copy('flac'); h = sha(p)
    EN.serato_open = lambda: True
    try:
        for fn in (lambda: EN.write([p]), lambda: EN.write_grid([p]), lambda: EN.undo(paths.BACKUPS)):
            try: fn(); raise AssertionError('écriture autorisée avec Serato ouvert')
            except RuntimeError: pass
    finally:
        EN.serato_open = lambda: False
    assert sha(p) == h


def test_grid_shift_roundtrip():
    """grid moved +1 beat then -1 beat: same grid to the microsecond (float rounding), audio and cues untouched."""
    for kind in ('flac', 'mp3', 'wav'):
        p = copy(kind); orig = os.path.join(os.path.dirname(p), 'orig-' + os.path.basename(p)); shutil.copy2(p, orig)
        _, ba0 = tags.grid_beat_times(orig, tags.get_raw(orig)); c0 = cues(orig)
        pt, dt = EN.plan_grid(p, 1)
        with open(p, 'r+b') as f:
            for k, o, n in pt: f.seek(k); assert f.read(len(o)) == o; f.seek(k); f.write(n)
        _, ba1 = tags.grid_beat_times(p, tags.get_raw(p))
        assert abs((ba0(30.0) - ba1(30.0)) - 1) < 1e-4, (kind, 'décalage de +1 temps non appliqué')
        pt, dt = EN.plan_grid(p, -1)
        with open(p, 'r+b') as f:
            for k, o, n in pt: f.seek(k); assert f.read(len(o)) == o; f.seek(k); f.write(n)
        _, ba2 = tags.grid_beat_times(p, tags.get_raw(p))
        for t in (5.0, 60.0, 150.0): assert abs(ba0(t) - ba2(t)) * 60 / 120 < 1e-5, (kind, 'grille non restaurée', t)
        assert cues(p) == c0 and os.path.getsize(p) == os.path.getsize(orig), kind


def test_grid_check_states():
    for kind in ('flac', 'mp3', 'wav'):
        g = EN.grid_check(copy(kind))
        assert g and g['state'] in ('ok', 'shift', 'retempo', 'check', 'redo', 'flex'), (kind, g)


def test_preview_payload():
    p = copy('flac'); v = EN.preview(p)
    for k in ('current', 'sections', 'peaks', 'proposed', 'grid', 'duration'):
        assert k in v, k
    assert v['mode'] == 'sorties' and all('bar' in c for c in v['proposed'])


def test_queue_resume_file():
    import server
    q = server.Queue(); q.todo = ['/a.flac', '/b.flac']; q.save()
    assert json.load(open(paths.QUEUE)) == ['/a.flac', '/b.flac']
    q.todo = []; q.save(); assert not os.path.exists(paths.QUEUE)


def test_corrections_report():
    p = copy('flac'); res = EN.write([p])
    c = EN.corrections(); assert c['kept'] >= 1 and c['removed'] == 0, c


def test_crates_and_order():
    cr = EN.crates()
    assert cr and all('parts' in c and 'n' in c for c in cr)


def test_attention_matches_natten():
    try: import natten.functional as N
    except Exception: return                       # NATTEN not installed: nothing to compare with
    import torch, natten_torch as T
    torch.manual_seed(0)
    q, k, v = (torch.randn(1, 2, 50, 8) for _ in range(3)); rpb = torch.randn(2, 9)
    a = N.na1d_qk(q, k, kernel_size=5, dilation=3, rpb=rpb)
    assert (a - T.na1d_qk(q, k, 5, 3, rpb)).abs().max() < 1e-4
    q, k, v = (torch.randn(1, 2, 5, 40, 8) for _ in range(3)); rpb = torch.randn(2, 9, 9)
    a = N.na2d_qk(q, k, kernel_size=5, dilation=1, rpb=rpb)
    assert (a - T.na2d_qk(q, k, 5, 1, rpb)).abs().max() < 1e-4


def test_every_route_called_by_the_ui_exists():
    """each '/api/...' the interface calls is answered by the server (a route lost in a refactor = 'introuvable')."""
    ui = open(os.path.join(HERE, 'app', 'ui', 'app.js')).read()
    srv = open(os.path.join(HERE, 'app', 'server.py')).read()
    called = set(re.findall(r"['`\"](/api/[a-z_]+)", ui))
    served = set(re.findall(r"u\.path == '(/api/[a-z_]+)'", srv))
    assert called and not called - served, sorted(called - served)


def test_server_api():
    """the local server answers every read endpoint (separate port, temporary data)."""
    import subprocess, urllib.request, urllib.parse
    port = '8799'
    srv = subprocess.Popen([sys.executable, os.path.join(HERE, 'app', 'server.py'), port], cwd=HERE,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ))
    try:
        get = lambda u: json.loads(urllib.request.urlopen(f'http://127.0.0.1:{port}{u}', timeout=20).read())
        for _ in range(50):
            try: get('/api/progress'); break
            except Exception: time.sleep(0.2)
        assert get('/api/progress')['running'] is False
        assert isinstance(get('/api/crates'), list) and get('/api/settings')['data_dir'] == paths.DATA
        assert isinstance(get('/api/backups'), list) and 'kept' in get('/api/corrections')
        p = copy('flac'); v = get('/api/preview?path=' + urllib.parse.quote(p))
        assert v.get('proposed'), v.get('plan_error')
        req = urllib.request.Request(f'http://127.0.0.1:{port}/api/tracks', data=b'{"paths":["/tmp/x.flac"]}',
                                     headers={'Content-Type': 'application/json', 'Origin': 'http://evil.example'})
        try: urllib.request.urlopen(req, timeout=5); raise AssertionError('origine étrangère acceptée')
        except urllib.error.HTTPError as e: assert e.code == 403
    finally:
        srv.terminate(); srv.wait()


def test_server_write_progress():
    """'Écrire' through the server on copies: the progress goes through its steps in order, then gives the result."""
    import subprocess, urllib.request
    if subprocess.run(['pgrep', '-x', 'Serato DJ Pro'], capture_output=True).returncode == 0:   # the real one
        print('    (Serato ouvert : écriture impossible, test sauté)'); return
    port = '8798'
    srv = subprocess.Popen([sys.executable, os.path.join(HERE, 'app', 'server.py'), port], cwd=HERE,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ))
    try:
        url = f'http://127.0.0.1:{port}'
        get = lambda u: json.loads(urllib.request.urlopen(url + u, timeout=20).read())
        post = lambda u, d: json.loads(urllib.request.urlopen(urllib.request.Request(url + u, data=json.dumps(d).encode(),
                                       headers={'Content-Type': 'application/json'}), timeout=20).read())
        for _ in range(50):
            try: get('/api/progress'); break
            except Exception: time.sleep(0.2)
        ps = [copy('flac'), copy('mp3')]
        post('/api/write', dict(paths=ps, fix_grid=True))
        seen = []
        for _ in range(300):
            w = get('/api/progress')['write']
            if w.get('phase') and (not seen or seen[-1] != w['phase']): seen.append(w['phase'])
            if not w['running']: break
            time.sleep(0.05)
        assert not w['running'] and w['result'] and 'error' not in w['result'], w
        assert w['steps'] == ['grilles', 'préparation', 'écriture', 'caisses'], w['steps']
        assert seen == sorted(seen, key=w['steps'].index), seen          # never goes back a step
        assert w['result']['written'] >= 1, w['result']
    finally:
        srv.terminate(); srv.wait()


def test_worker_analysis_reproducible():
    """real analysis of a copied track with the optimised engine (GPU Demucs, PyTorch attention), twice:
    identical results; same tempo and sections as the reference analysis. ~1 min."""
    if 'rapide' in sys.argv: return
    import subprocess
    p = copy('mp3'); ref = json.load(open(EN.result_file(p))); os.unlink(EN.result_file(p))
    lst = os.path.join(TMP, 'l.json'); json.dump([p], open(lst, 'w'))
    runs = []
    for _ in range(2):
        out = subprocess.run([sys.executable, os.path.join(HERE, 'app', 'worker.py'), lst], capture_output=True,
                             text=True, cwd=HERE, env=dict(os.environ)).stdout
        assert '"ok": true' in out, out[-500:]
        runs.append(json.load(open(EN.result_file(p)))); os.unlink(EN.result_file(p))
    a, b = runs
    assert a['segments'] == b['segments'] and a['beats'] == b['beats'], 'analyse non reproductible'
    assert round(a['bpm']) == round(ref['bpm']), (a['bpm'], ref['bpm'])
    common = {(s['label'], round(s['start'])) for s in a['segments']} & {(s['label'], round(s['start'])) for s in ref['segments']}
    assert len(common) >= 0.7 * len(ref['segments']), 'sections trop différentes de la référence'
    json.dump(ref, open(EN.result_file(p), 'w'))



def test_preview_during_write_keeps_its_exclusions():
    """a preview opened while a write runs never changes what the write leaves out (cues switched off / refused),
    nor sees the write's in-memory copy of a track (each thread plans on its own)."""
    import threading
    seen, go, inside = {}, threading.Event(), threading.Event()
    real = EN._plan_inner
    def slow(p, start):
        if p == 'write':
            tags.VIRTUAL['write'] = b'x'; inside.set(); go.wait(5)
            seen['ms'], seen['refused'], seen['virtual'] = EN._EXCL.ms, EN._EXCL.show_refused, 'write' in tags.VIRTUAL
            tags.VIRTUAL.pop('write'); return [], [], [], 'w'
        seen['preview_sees_write'] = 'write' in tags.VIRTUAL; return [], [], [], 'p'
    EN._plan_inner, m2m = slow, EN.m2_missing
    EN.m2_missing = lambda p: False
    try:
        t = threading.Thread(target=EN._plan, args=('write', None, [1234])); t.start(); inside.wait(5)
        EN._plan('preview', None, None, True)             # preview of another track, ends while the write plans
        go.set(); t.join(5)
    finally: EN._plan_inner, EN.m2_missing = real, m2m
    assert seen['ms'] == [1234] and seen['refused'] is False and seen['virtual'], seen
    assert seen['preview_sees_write'] is False, seen


def test_crate_state_safe_under_concurrency_and_crash():
    """many threads updating caisses.json at once lose nothing; a cut file left by a crash is never read as
    half a state (writes are atomic: the previous whole file stays until the new one is complete)."""
    import threading
    ps = [f'/tmp/concurrent-{i}.flac' for i in range(40)]
    ts = [threading.Thread(target=EN._awaiting_note, args=([dict(path=p, raw=EN.GRID_REFUSED)], [])) for p in ps]
    for t in ts: t.start()
    for t in ts: t.join()
    assert set(ps) <= set(EN._crate_state()['awaiting'])
    before = open(EN.CRATES_F).read()
    real = json.dump
    def crash(obj, f, **kw): f.write('{"awaiting": ['); raise KeyboardInterrupt   # app quit mid-write
    json.dump = crash
    try: EN._awaiting_note([dict(path='/tmp/other.flac', raw=EN.GRID_REFUSED)], [])
    except KeyboardInterrupt: pass
    finally: json.dump = real
    assert open(EN.CRATES_F).read() == before and set(ps) <= set(EN._crate_state()['awaiting'])
    for f in glob.glob(EN.CRATES_F + '*.part'): os.unlink(f)
    EN._awaiting_note([], ps)


def test_one_failing_file_never_stops_a_write():
    """the single write path: a file changed since it was planned is refused (plain message) and left as it is;
    the other files of the batch are written and verified; the backup lists both, undo restores the written one."""
    a, b = copy('flac'), copy('mp3'); ha, hb = sha(a), sha(b)
    pa, _, ea, ma = EN.plan_wipe(a); pb, _, eb, mb = EN.plan_wipe(b)       # a real change on both
    k, o, n = pb[0]; pb = [(k, bytes([o[0] ^ 1]) + o[1:], n)] + pb[1:]       # b no longer holds what was planned
    done, errors, bk = EN._commit([(b, pb, eb, mb), (a, pa, ea, ma)], 'cues', EN._same_cues)
    assert done == 1 and len(errors) == 1 and errors[0]['path'] == b, errors
    assert 'modifié entre-temps' in errors[0]['raw'] and 'entre-temps' not in errors[0]['error']
    assert sha(b) == hb and sha(a) != ha
    EN.undo(bk); assert sha(a) == ha and sha(b) == hb


def test_server_refuses_other_sites():
    """the engine answers only its own page: another site name pointing at 127.0.0.1 (DNS rebinding), a request
    marked cross-site by the browser, or a huge body are refused; the page itself gets a strict CSP."""
    import subprocess, http.client
    port = '8797'
    srv = subprocess.Popen([sys.executable, os.path.join(HERE, 'app', 'server.py'), port], cwd=HERE,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=dict(os.environ))
    def ask(path, method='GET', body=None, **h):
        c = http.client.HTTPConnection('127.0.0.1', int(port), timeout=20); hd = dict(Host=f'127.0.0.1:{port}'); hd.update(h)
        c.request(method, path, body=body, headers=hd); r = c.getresponse(); r.read(); c.close(); return r
    try:
        for _ in range(50):
            try: ask('/api/progress'); break
            except OSError: time.sleep(0.2)
        assert ask('/api/progress').status == 200
        assert ask('/api/progress', **{'Sec-Fetch-Site': 'same-origin'}).status == 200
        assert ask('/api/crates', Host=f'evil.example:{port}').status == 403
        assert ask('/api/audio?path=/x.mp3', **{'Sec-Fetch-Site': 'cross-site'}).status == 403
        assert ask('/api/crates', **{'Sec-Fetch-Site': 'same-site'}).status == 403      # another localhost port
        assert ask('/api/status', 'POST', b'{}', Host=f'evil.example:{port}').status == 403
        assert ask('/api/status', 'POST', b'{}', **{'Content-Length': str(1 << 30)}).status == 500
        csp = ask('/').getheader('Content-Security-Policy') or ''
        assert "script-src 'self'" in csp and 'unsafe-eval' not in csp, csp
    finally:
        srv.terminate(); srv.wait()

# ------------------------------------------------------------------ runner
if __name__ == '__main__':
    only = [a for a in sys.argv[1:] if a != 'rapide']
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith('test_') and (not only or any(w in n for w in only))]
    ok = skipped = 0; t0 = time.time()
    for name, fn in tests:
        t = time.time()
        try:
            fn(); ok += 1; print(f'  ok    {name}  ({time.time() - t:.1f} s)', flush=True)
        except Skip as ex:
            skipped += 1; print(f'  sauté {name}  ({ex})', flush=True)
        except Exception:
            print(f'  ÉCHEC {name}'); traceback.print_exc(limit=3)
    shutil.rmtree(TMP, ignore_errors=True)
    if _real_fingerprint() != REAL_BEFORE:                       # absolute rule: the real library is untouched
        print('  ÉCHEC LA VRAIE BIBLIOTHÈQUE SERATO A ÉTÉ MODIFIÉE PAR LES TESTS'); ok = -1
    print(f'\n{ok}/{len(tests)} tests réussis en {time.time() - t0:.0f} s' + (f', {skipped} sautés (morceaux de test absents)' if skipped else ''))
    sys.exit(0 if ok + skipped == len(tests) else 1)
