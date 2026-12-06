"""Names of the cues PhraseCraft writes, in the language the user chose (settings: cue_lang + cue_names).

PhraseCraft must always recognise its own cues, whatever language they were written in (the user may switch), so
recognition accepts every preset, the current names and every name used before (cue_names_seen).
START, 'START ?' and the countdown 'N BARS' are the same in every language (Serato / DJ conventions).
"""
import json, os, re

import paths

LABELS = ('intro', 'verse', 'chorus', 'bridge', 'break', 'inst', 'solo', 'outro')
PRESETS = {
    'fr': dict(intro='INTRO', verse='COUP', chorus='REF', bridge='PONT', break_='BRK', inst='INS', solo='SOLO', outro='FIN'),
    'en': dict(intro='INTRO', verse='VERS', chorus='CHOR', bridge='BRDG', break_='BRK', inst='INST', solo='SOLO', outro='OUT'),
    'es': dict(intro='INTRO', verse='ESTR', chorus='CORO', bridge='PUEN', break_='BRK', inst='INST', solo='SOLO', outro='FIN'),
}
for _p in PRESETS.values(): _p['break'] = _p.pop('break_')
MAX_LEN = 6              # a base name: short, so that 'BASE 16' stays readable on a pad
EXIT_LABELS = ('chorus', 'inst', 'break', 'bridge', 'solo', 'outro')
_LEGACY = {'CHORUS': 'chorus', 'INSTRU': 'inst', 'BREAK': 'break', 'BRIDGE': 'bridge', 'SOLO': 'solo', 'OUTRO': 'outro'}


_CACHE = {}


def _settings():
    """the settings file, re-read only when it changed (names are looked up for every cue of every track)."""
    try: mt = os.path.getmtime(paths.SETTINGS)
    except OSError: return {}
    if _CACHE.get('mt') != mt:
        try: _CACHE.update(mt=mt, st=json.load(open(paths.SETTINGS)), bases=None)
        except (OSError, ValueError): return {}
    return _CACHE['st']


def clean(name):
    """a base name as stored: upper case, letters/digits only, at most MAX_LEN."""
    return re.sub(r'[^0-9A-ZÀ-Ý]', '', (name or '').upper())[:MAX_LEN]


def names(st=None):
    """{label: base} in use: the preset of cue_lang, then the user's own changes (cue_names)."""
    st = _settings() if st is None else st
    out = dict(PRESETS.get(st.get('cue_lang') or 'fr', PRESETS['fr']))
    for k, v in (st.get('cue_names') or {}).items():
        if k in out and clean(v): out[k] = clean(v)
    return out


def join(base, n):
    s = f'{base} {n}'
    return s if len(s) <= 6 else f'{base}{n}'


def exit_name(label, long16=False):
    """'REF 8' / 'REF 16' (or the chosen language)."""
    return join(names()[label], 16 if long16 else 8)


def struct_name(label, n):
    """structure cue: 'INTRO' alone, else 'COUP 8', 'REF16'..."""
    b = names()[label]
    return b if label == 'intro' else join(b, n)


def _bases():
    """{BASE: label} for every name PhraseCraft may have written: presets, current, earlier ones."""
    st = _settings()
    if st and _CACHE.get('bases') is not None: return _CACHE['bases']
    out = {}
    for p in list(PRESETS.values()) + [names(st)] + [dict(x) for x in st.get('cue_names_seen', [])]:
        for lab, b in p.items():
            if lab in LABELS and b: out.setdefault(b.upper(), lab)
    if st: _CACHE['bases'] = out
    return out


def _parse(name):
    """'REF 16' -> ('REF', '16'); 'INTRO' -> ('INTRO', ''); None if not that shape."""
    m = re.fullmatch(r'([0-9A-ZÀ-Ý]*?[A-ZÀ-Ý]) ?(\d*)', name.strip().upper())
    return (m[1], m[2]) if m else None


def label_of(name):
    """section label of one of our names ('REF 8' -> 'chorus'), or None."""
    m = _parse(name)
    if not m: return None
    lab = _bases().get(m[0])
    if lab == 'intro' or (lab and m[1]): return lab
    return None


def is_ours_name(name):
    """a structure / exit name PhraseCraft writes (any language), or an old 'OUT…' exit."""
    return name.strip().upper().startswith('OUT') or label_of(name) is not None


def is_exit(name):
    """an exit cue name: exit base + 8 or 16 (any language), or legacy 'OUT…'."""
    u = name.strip().upper()
    if u.startswith('OUT'): return True
    m = _parse(u)
    return bool(m and m[1] in ('8', '16') and _bases().get(m[0]) in EXIT_LABELS)


def remember(old):
    """keep the names used so far, so cues written with them stay recognised after a change."""
    st = _settings(); seen = st.get('cue_names_seen', [])
    if old not in seen and old not in PRESETS.values(): seen.append(old)
    return seen
