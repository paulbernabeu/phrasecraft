"""Building blocks of every cue write: Serato Markers2 entries (split, read, build a cue) and the same-length
in-place patch of the tag in MP3 / FLAC / WAV / AIFF (+ Markers_ legacy pads 1-5 mirrored for MP3/WAV/AIFF: Serato
reads them first). The base64 style of each file is found and kept, so the file only changes where the cues are."""
import base64, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'base'))
import tags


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
    """WAV / AIFF can hold two ID3 chunks ('id3 ' written by Serato in WAV, 'ID3 ' by Serato in AIFF and by other tools):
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
    data = tags.read_bytes(fp); pt = []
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
