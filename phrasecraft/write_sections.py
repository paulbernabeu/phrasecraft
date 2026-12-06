"""Write section cues (BREAK / last CHORUS / OUTRO ...) on the free pads after START (pads 5-7 typically).

Source: results/fusion/<id>.json (fusion.py). Rules (user, 2026-12-01):
  - countdown 16/8/4/START, OUT (pad 8) and personal cues are NEVER touched;
  - a pad is writable only if it sits after the START pad, before pad 8, and is empty or holds a MIK cue
    (MIK / E<n> / Cue <n> / Energy <n>) -> MIK cues there are replaced;
  - sections closer than MIN_AFTER_START bars to START are ignored (first chorus is usually on START);
  - picks = the next section changes after START in time order (user plays short, rarely reaches the outro).
Same-length in-place patch of Serato Markers2 (+ Markers_ legacy pads 1-5 mirrored for MP3/WAV: Serato reads them first).
Dry run by default. --write applies (Serato must be closed) and saves a byte-exact backup (patches.json).
Usage: .venv/bin/python write_sections.py LIST.json [--write] [--backup DIR]
"""
import base64, json, os, re, struct, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'base'))
import tags

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths
COLOR = '88cc00'            # lime: free in palette v2 (countdown jaune/vert/bleu, START rouge, OUT rose, MIK/perso marine)
MIN_AFTER_START = 8         # bars
NAMES = {'break': 'BREAK', 'bridge': 'BRIDGE', 'inst': 'INSTRU', 'solo': 'SOLO', 'verse': 'VERSE',
         'chorus': 'CHORUS', 'outro': 'OUTRO', 'intro': 'INTRO'}
BREAKLIKE = {'break', 'bridge', 'inst', 'solo'}


def tid(p):
    import hashlib
    return hashlib.md5(p.encode('utf8')).hexdigest()[:16]


def is_mik(n):
    u = n.strip().upper()
    return u == 'MIK' or re.fullmatch(r'(E|ENERGY )\d+|CUE \d+', u) is not None


def pick_sections(secs, start_t, beat_at):
    b0 = beat_at(start_t)
    bar = lambda t: (beat_at(t) - b0) / 4
    # User plays short (rarely reaches the outro): next section changes after START, in time order.
    return [dict(s, b=bar(s['t'])) for s in secs if s['t'] > 0 and bar(s['t']) >= MIN_AFTER_START - 0.01]


# ---------- Markers2 in-place patch (same technique as out_rose.py) ----------
def enc_variants(b):
    for strip in (False, True):
        for ll in (72, 76, 0):
            for nl in (False, True):        # some Serato tags end with a trailing newline (IAM, Mamacita)
                yield (strip, ll, nl), encode(b, (strip, ll, nl))

def encode(b, st):
    strip, ll = st[:2]; nl = st[2] if len(st) > 2 else False
    t = base64.b64encode(b).decode()
    if strip: t = t.rstrip('=')
    t = '\n'.join(t[i:i+ll] for i in range(0, len(t), ll)) if ll else t
    return t + '\n' if nl else t

def find_style(b, text):
    for st, v in enc_variants(b):
        if v == text: return st

def split_entries(payload):
    ents = []; p = 2
    while p < len(payload):
        e = payload.index(b'\0', p); name = payload[p:e]
        if not name: break
        ln = struct.unpack('>I', payload[e+1:e+5])[0]
        ents.append([name, payload[e+5:e+5+ln]]); p = e + 5 + ln
    return ents, payload[p:]

def chunk_pref(ext, data):
    """WAV / AIFF can hold two ID3 chunks ('id3 ' written by Serato in WAV, 'ID3 ' by Serato in AIFF and by MIK):
    patch the one tags.get_raw reads. WAV: lowercase first; AIFF: uppercase first (lowercase if it is the only one)."""
    if ext == '.wav': return lambda k: data.rfind(b'id3 ', 0, k) > data.rfind(b'ID3 ', 0, k)
    if ext in ('.aif', '.aiff') and b'ID3 ' in data and b'id3 ' in data:
        return lambda k: data.rfind(b'ID3 ', 0, k) > data.rfind(b'id3 ', 0, k)
    return None


def locate(data, needle, prefer=None):
    idx = []; s = 0
    while True:
        k = data.find(needle, s)
        if k < 0: break
        idx.append(k); s = k + 1
    if prefer: idx = [k for k in idx if prefer(k)]
    if len(idx) != 1: raise ValueError(f'bloc trouvé {len(idx)} fois')
    return idx[0]

def cname(b): return b[12:].split(b'\0')[0].decode('utf8', 'replace')
def cms(b): return struct.unpack('>i', b[2:6])[0]
def cue(idx, ms, col, name):
    return b'\x00' + bytes([idx]) + struct.pack('>i', ms) + b'\x00' + bytes.fromhex(col) + b'\x00\x00' + name.encode() + b'\0'


def plan(fp):
    ext = os.path.splitext(fp)[1].lower()
    f = os.path.join(paths.RESULTS, 'fusion', tid(fp) + '.json')
    if not os.path.exists(f): raise ValueError('pas analysé')
    fu = json.load(open(f))
    raw = tags.get_raw(fp); m2 = raw.get('Serato Markers2')
    if not m2: raise ValueError('pas de Markers2')
    _, ba = tags.grid_beat_times(fp, raw)
    text = m2[2:].split(b'\0')[0].decode('latin1')
    payload = tags._b64(text); head = payload[:2]
    ents, tail = split_entries(payload)
    assert head + b''.join(n + b'\0' + struct.pack('>I', len(b)) + b for n, b in ents) + tail == payload
    cues = {e[1][1]: e for e in ents if e[0] == b'CUE'}
    start = [e for e in cues.values() if cname(e[1]).strip().upper() == 'START']
    if not start: raise ValueError('pas de START')
    start_pad = start[0][1][1]; start_t = cms(start[0][1]) / 1000
    free = [i for i in range(start_pad + 1, 7) if i not in cues or is_mik(cname(cues[i][1]))]
    picks = pick_sections(fu['sections'], start_t, ba)
    existing = [cms(e[1]) for i, e in cues.items() if i not in free]
    chosen = []
    for s in picks:
        ms = int(round(s['t'] * 1000))
        if any(abs(ba(ms / 1000) - ba(x / 1000)) < 1.01 for x in existing + [c[1] for c in chosen]): continue
        chosen.append((NAMES.get(s['label'], s['label'].upper()), ms, s['b']))
        if len(chosen) == len(free): break
    chosen.sort(key=lambda c: c[1])
    ch = []
    newcues = {pad: cue(pad, ms, COLOR, name) for pad, (name, ms, b) in zip(free, chosen)}
    for pad, (name, ms, b) in zip(free, chosen):
        ch.append(f'pad{pad+1} {name:<7} S+{b:.0f}')
    return make_patch(fp, raw, m2, text, payload, head, ents, tail, free, newcues, ch)


def make_patch(fp, raw, m2, text, payload, head, ents, tail, free, newcues, ch):
    """Remove CUE entries on pads `free`, insert `newcues` {pad: entry}; same-length in-place patch(es)."""
    ext = os.path.splitext(fp)[1].lower()
    new_ents = []; replaced = []
    for e in ents:
        if e[0] == b'CUE' and e[1][1] in free:
            replaced.append(e[1][1]); ch.append(f'pad{e[1][1]+1} "{cname(e[1])}" remplacé'); continue
        new_ents.append(e)
    # insert new cues right after the last CUE entry, ordered by pad
    lastcue = max([i for i, e in enumerate(new_ents) if e[0] == b'CUE'], default=-1)
    for k, pad in enumerate(sorted(newcues)):
        new_ents.insert(lastcue + 1 + k, [b'CUE', newcues[pad]])
    newpayload = head + b''.join(n + b'\0' + struct.pack('>I', len(b)) + b for n, b in new_ents) + tail
    st = find_style(payload, text)
    if st is None: raise ValueError('style base64 inconnu')
    new2 = m2[:2] + encode(newpayload, st).encode()
    if len(new2) > len(m2): raise ValueError(f'pas assez de place dans le tag (+{len(new2)-len(m2)} o)')
    new2 += b'\0' * (len(m2) - len(new2))
    assert tags._b64(new2[2:].split(b'\0')[0].decode()) == newpayload
    data = open(fp, 'rb').read(); pt = []
    if ext == '.flac':
        vc = tags._flac_vorbis(fp)['SERATO_MARKERS_V2']
        outer = tags._b64(vc); hdr = outer[:len(outer) - len(m2)]
        assert hdr + m2 == outer
        st2 = find_style(outer, vc.strip())
        if st2 is None:     # Dutronc: non-canonical last base64 char (spare bits set); same bytes once decoded
            st2 = next((st for st, v in enc_variants(outer) if len(v) == len(vc.strip()) and v[:-1] == vc.strip()[:-1]), None)
        if st2 is None: raise ValueError('style base64 FLAC inconnu')
        newvc = encode(hdr + new2, st2)
        if len(newvc) != len(vc.strip()): raise ValueError('longueur FLAC différente')
        # key case varies with the tool that wrote it (Serato: upper case; some taggers: 'serato_markers_v2')
        key = next((kk for kk in (b'SERATO_MARKERS_V2=', b'serato_markers_v2=') if data.find(kk + vc.encode()) >= 0),
                   b'SERATO_MARKERS_V2=')
        k = locate(data, key + vc.encode()) + len(key)
        pt.append((k, vc.encode(), newvc.encode() + vc.encode()[len(vc.strip()):]))
    else:
        wavpref = chunk_pref(ext, data)
        k = locate(data, b'Serato Markers2\0' + m2, prefer=wavpref) + len(b'Serato Markers2\0')
        pt.append((k, m2, new2))
        m_ = raw.get('Serato Markers_')
        lp = [i for i in set(replaced) | set(newcues) if i < 5]
        if m_ and lp:
            out = bytearray(m_); n5 = struct.unpack('>I', m_[2:6])[0]
            # Serato reads pads 1-5 of MP3/WAV/AIFF from Markers_ first: mirror the new cues there (not just clear).
            import markers_legacy as ML
            empty = next((bytes(out[6+i*22:6+i*22+22]) for i in range(n5) if out[6+i*22] == 0x7f), None)
            filled = next((bytes(out[6+i*22:6+i*22+22]) for i in range(n5) if out[6+i*22] == 0x00), None)
            if filled is None:  # no cue at all (20 Fingers): standard Serato entry, same on all 292 filled pads seen
                filled = bytes.fromhex('00' + '00000000' + '7f7f7f7f7f007f7f7f7f7f' + '00000000' + '0100')
            for i in lp:
                o = 6 + i * 22
                if i in newcues:
                    if filled is None: raise ValueError("Markers_: pas de modèle d'entrée remplie")
                    nb = newcues[i]; out[o:o+22] = ML.make(filled, cms(nb), nb[7:10].hex()); ch.append(f'Markers_ pad{i+1} écrit')
                elif out[o] == 0x00:
                    if empty is None: raise ValueError("Markers_: pas de modèle d'entrée vide")
                    out[o:o+22] = empty; ch.append(f'Markers_ pad{i+1} vidé')
            if bytes(out) != m_:
                k2 = locate(data, b'Serato Markers_\0' + m_, prefer=wavpref) + len(b'Serato Markers_\0')
                pt.append((k2, m_, bytes(out)))
    for k, old, new in pt:
        assert len(old) == len(new) and data[k:k+len(old)] == old
    expect = sorted(cname(e[1]) for e in new_ents if e[0] == b'CUE')
    return pt, ch, expect


if __name__ == '__main__':
    L = json.load(open(sys.argv[1])); paths = [x['path'] if isinstance(x, dict) else x for x in L]
    WRITE = '--write' in sys.argv
    bk = sys.argv[sys.argv.index('--backup') + 1] if '--backup' in sys.argv else \
        os.path.join(paths.BACKUPS, 'sections-' + time.strftime('%Y%m%d-%H%M'))
    plans = []; errors = []
    for fp in paths:
        try:
            pt, ch, expect = plan(fp); plans.append((fp, pt, expect))
            print(os.path.basename(fp)[:60]); [print('   ', c) for c in ch]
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
