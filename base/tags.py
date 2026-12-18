"""Raw read-only reader of Serato tags (Markers2, Markers_, Tempo Map, BeatGrid) for MP3 / FLAC / WAV / AIFF."""
import base64, io, struct, os, threading


class _PerThread(threading.local):
    """a dict of its own for each thread: what one thread plans is never seen by another (preview vs write job)."""
    def __init__(self): self.d = {}
    def __contains__(self, k): return k in self.d
    def __getitem__(self, k): return self.d[k]
    def __setitem__(self, k, v): self.d[k] = v
    def __len__(self): return len(self.d)
    def pop(self, k, *default): return self.d.pop(k, *default)


# path -> bytes: read these instead of the file (a planned change seen as if it were written, nothing on disk)
VIRTUAL = _PerThread()


def _open(path):
    return io.BytesIO(VIRTUAL[path]) if path in VIRTUAL else open(path, 'rb')


def read_bytes(path):
    with _open(path) as f: return f.read()

def _syncsafe(b):
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]

def _id3_geobs(buf):
    """Return list of (mime, desc, data) for GEOB frames in an ID3v2 block (buf starts with 'ID3')."""
    out = []
    if buf[:3] != b'ID3':
        return out
    ver = buf[3]
    size = _syncsafe(buf[6:10])
    pos = 10
    if buf[5] & 0x40:  # extended header
        ext = _syncsafe(buf[10:14]) if ver == 4 else struct.unpack('>I', buf[10:14])[0] + 4
        pos += ext
    end = 10 + size
    while pos + 10 <= end:
        fid = buf[pos:pos+4]
        if fid[0] == 0:
            break
        fs = _syncsafe(buf[pos+4:pos+8]) if ver == 4 else struct.unpack('>I', buf[pos+4:pos+8])[0]
        data = buf[pos+10:pos+10+fs]
        pos += 10 + fs
        if fid != b'GEOB':
            continue
        enc = data[0]
        i = data.index(b'\0', 1); mime = data[1:i].decode('latin1')
        term = b'\0\0' if enc in (1, 2) else b'\0'
        j = data.index(term, i+1); fn = data[i+1:j]; j += len(term)
        k = data.index(term, j); desc = data[j:k].decode('utf-16' if enc == 1 else 'latin1', 'replace'); k += len(term)
        out.append((mime, desc, data[k:]))
    return out

def _geobs_file(path):
    ext = os.path.splitext(path)[1].lower()
    with _open(path) as f:
        if ext == '.mp3':
            head = f.read(10)
            if head[:3] != b'ID3':
                return []
            size = _syncsafe(head[6:10])
            return _id3_geobs(head + f.read(size))
        data = f.read()
    res = []
    if ext in ('.wav', '.aif', '.aiff'):
        big = ext != '.wav'
        pos = 12
        while pos + 8 <= len(data):
            cid = data[pos:pos+4]
            cs = struct.unpack('>I' if big else '<I', data[pos+4:pos+8])[0]
            if cid in (b'id3 ', b'ID3 '):
                # Serato writes lowercase 'id3 ' in WAV; MIK writes 'ID3 '. Prefer lowercase.
                g = _id3_geobs(data[pos+8:pos+8+cs])
                res.append((cid, g))
            pos += 8 + cs + (cs & 1)
        lower = [g for c, g in res if c == b'id3 ']
        upper = [g for c, g in res if c == b'ID3 ']
        if ext == '.wav':
            return lower[0] if lower else (upper[0] if upper else [])
        return (upper or lower or [[]])[0]
    return []

def _flac_vorbis(path):
    out = {}
    with _open(path) as f:
        if f.read(4) != b'fLaC':
            return out
        last = False
        while not last:
            h = f.read(4)
            if len(h) < 4:
                break
            last = bool(h[0] & 0x80); t = h[0] & 0x7f
            ln = int.from_bytes(h[1:4], 'big')
            blk = f.read(ln)
            if t == 4:
                vl = struct.unpack('<I', blk[:4])[0]; p = 4 + vl
                n = struct.unpack('<I', blk[p:p+4])[0]; p += 4
                for _ in range(n):
                    l = struct.unpack('<I', blk[p:p+4])[0]; p += 4
                    kv = blk[p:p+l].decode('utf8', 'replace'); p += l
                    k, _, v = kv.partition('=')
                    out[k.upper()] = v
    return out

def _b64(s):
    s = s.replace('\n', '').replace(' ', '').strip()
    s = s.rstrip('=')
    # Serato sometimes leaves a lone trailing char
    if len(s) % 4 == 1:
        s = s[:-1]
    return base64.b64decode(s + '=' * (-len(s) % 4))

def _flac_payload(v):
    raw = _b64(v)
    # 'application/octet-stream\0\0<desc>\0' + data
    i = raw.index(b'\0'); j = raw.index(b'\0', i+2)
    return raw[j+1:]

def get_raw(path):
    """Return dict desc -> raw data for Serato Markers2/Markers_/Tempo Map/BeatGrid."""
    ext = os.path.splitext(path)[1].lower()
    d = {}
    if ext == '.flac':
        vc = _flac_vorbis(path)
        m = {'SERATO_MARKERS_V2': 'Serato Markers2', 'SERATO_TEMPO_MAP': 'Serato Tempo Map',
             'SERATO_BEATGRID': 'Serato BeatGrid'}
        for k, desc in m.items():
            if k in vc:
                try:
                    d[desc] = _flac_payload(vc[k])
                except Exception:
                    pass
        return d
    for mime, desc, data in _geobs_file(path):
        if desc in d and mime != 'application/octet-stream':
            continue  # keep Serato's own copy, not Mixed In Key's json copy
        d[desc] = data
    return d

def parse_markers2(data):
    cues = []
    if not data or len(data) < 3:
        return cues
    payload = _b64(data[2:].split(b'\0')[0].decode('latin1'))
    p = 2
    while p < len(payload):
        e = payload.index(b'\0', p)
        name = payload[p:e].decode('latin1'); p = e + 1
        if not name:
            break
        ln = struct.unpack('>I', payload[p:p+4])[0]; p += 4
        body = payload[p:p+ln]; p += ln
        if name == 'CUE':
            idx = body[1]
            pos = struct.unpack('>i', body[2:6])[0]
            col = body[7:10].hex()
            lab = body[12:].split(b'\0')[0].decode('utf8', 'replace')
            cues.append({'pad': idx + 1, 'ms': pos, 'color': col, 'name': lab})
    return sorted(cues, key=lambda c: c['ms'])

def parse_tempo_map(data):
    if not data or len(data) < 16:
        return None
    anchor = struct.unpack('>d', data[4:12])[0]
    n = struct.unpack('>I', data[12:16])[0]
    segs = []
    p = 16
    for _ in range(n):
        tick, bpm = struct.unpack('>qd', data[p:p+16]); p += 33
        segs.append((tick / 960.0, bpm))
    return {'anchor': anchor, 'segs': segs}

def parse_beatgrid(data):
    if not data or len(data) < 6:
        return None
    n = struct.unpack('>I', data[2:6])[0]
    marks = []
    p = 6
    for i in range(n):
        pos = struct.unpack('>f', data[p:p+4])[0]
        if i == n - 1:
            bpm = struct.unpack('>f', data[p+4:p+8])[0]; marks.append((pos, None, bpm))
        else:
            beats = struct.unpack('>I', data[p+4:p+8])[0]; marks.append((pos, beats, None))
        p += 8
    return marks

def grid_beat_times(path, raw=None):
    """Return (kind, function t->beat index float) using Tempo Map if present, else BeatGrid."""
    raw = raw or get_raw(path)
    tm = parse_tempo_map(raw.get('Serato Tempo Map'))
    if tm and tm['segs']:
        segs = sorted(tm['segs']); a = tm['anchor']
        # Lucid / flexible grid: the ANCHOR is the time of beat 0 (tick 0), segments may start before it (negative
        # ticks). Each segment's tempo applies from its beat to the next segment's beat. Start times are integrated
        # from beat 0 in both directions.
        def time_of(beat):
            t = 0.0
            for i, (b0, bpm) in enumerate(segs):
                b1 = segs[i + 1][0] if i + 1 < len(segs) else float('inf')
                lo, hi = (0.0, beat) if beat >= 0 else (beat, 0.0)
                if i == 0: b0 = float('-inf')          # first tempo extends backwards
                ov = min(hi, b1) - max(lo, b0)
                if ov > 0: t += ov * 60.0 / bpm
            return a + (t if beat >= 0 else -t)
        st = [(b0, time_of(b0), bpm) for b0, bpm in segs]
        def beat_at(sec):
            cur = st[0]
            for s in st:
                if sec >= s[1]:
                    cur = s
            b0, t0, bpm = cur
            return b0 + (sec - t0) * bpm / 60.0
        return ('tempomap%d' % len(segs), beat_at)
    bg = parse_beatgrid(raw.get('Serato BeatGrid'))
    if bg:
        pts = []
        beat = 0
        for i, (pos, beats, bpm) in enumerate(bg):
            pts.append((beat, pos, beats, bpm))
            if beats is not None:
                beat += beats
        def beat_at(sec):
            cur = 0
            for i, p in enumerate(pts):
                if sec >= p[1]:
                    cur = i
            b, pos, beats, bpm = pts[cur]
            if bpm is None:
                nxt = pts[cur + 1]
                bpm = beats * 60.0 / (nxt[1] - pos)
            return b + (sec - pos) * bpm / 60.0
        return ('beatgrid%d' % len(bg), beat_at)
    return (None, None)
