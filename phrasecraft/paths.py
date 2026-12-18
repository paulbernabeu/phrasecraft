"""Where PhraseCraft keeps things — the ONLY place that knows paths (agnostic of the user's own organisation).

  Data      ~/Music/PhraseCraft/  (next to Serato's ~/Music/_Serato_; override: $PHRASECRAFT_DATA)
              Analyses/            allin1 results (<engine>/<id>.json), one file per track
              Formes d'onde/       waveform cache of the preview
              Modèles/             START detector trained on the user's own STARTs (+ features cache)
              Sauvegardes/         byte-exact backups of every write (patches.json) -> undo
              Journaux/            logs
              reglages.json        settings          file-attente.json   analysis queue (resume)
  Serato    ~/Music/_Serato_  (+ _Serato_ folders of external drives under /Volumes), or the one chosen in settings
  Code      wherever this file is (repo in development, PhraseCraft.app/Contents/Resources/engine once installed)
"""
import glob, json, os

VERSION = '0.6.0'
MIN_FREE_GB = 2.0          # free disk space needed to analyse (temporary audio + stems)

HOME = os.path.expanduser('~')
CODE = os.path.dirname(os.path.abspath(__file__))                 # .../phrasecraft
BASE = os.path.join(os.path.dirname(CODE), 'base')                # tags.py
DATA = os.environ.get('PHRASECRAFT_DATA') or os.path.join(HOME, 'Music', 'PhraseCraft')
RESULTS = os.path.join(DATA, 'Analyses')
PEAKS = os.path.join(DATA, "Formes d'onde")
MODELS = os.path.join(DATA, 'Modèles')
BACKUPS = os.path.join(DATA, 'Sauvegardes')
LOGS = os.path.join(DATA, 'Journaux')
TMP = os.path.join(DATA, '.temp')
SETTINGS = os.path.join(DATA, 'reglages.json')
QUEUE = os.path.join(DATA, 'file-attente.json')
STATS = os.path.join(DATA, 'durees.json')       # recent analysis times -> realistic time estimates
LEGACY_BACKUPS = '/nonexistent' if os.environ.get('PHRASECRAFT_DATA') else os.path.join(HOME, 'Music', '_Serato_Backup_*')     # backups made before PhraseCraft had its folder
BUNDLED_MODEL = os.path.join(CODE, 'models', 'start_model.pkl')      # default START detector shipped with the app

README = """PhraseCraft — dossier de données
===============================
Ce dossier est créé et géré par l'app PhraseCraft (à côté de _Serato_, la bibliothèque Serato).

Analyses/          résultats d'analyse (un fichier par morceau) : on peut le garder d'un Mac à l'autre.
Formes d'onde/     cache de l'aperçu (peut être supprimé : il se recrée).
Modèles/           détecteur de START appris sur TES START (réentraîné depuis l'app).
Sauvegardes/       copie exacte des octets avant chaque écriture dans tes fichiers : sert à « Annuler une écriture ».
Journaux/          journaux techniques.
reglages.json      réglages de l'app.
file-attente.json  analyses en attente (reprise après redémarrage).

Ne pas renommer ce dossier. Pour le déplacer : variable d'environnement PHRASECRAFT_DATA.
"""


def save_json(path, obj, **kw):
    """write a JSON file atomically: a crash or a quit mid-write never leaves a cut file (the old one stays whole)."""
    tmp = f'{path}.{os.getpid()}.part'
    with open(tmp, 'w') as f: json.dump(obj, f, ensure_ascii=False, **kw)
    os.replace(tmp, path)


def ensure():
    for d in (DATA, RESULTS, PEAKS, MODELS, BACKUPS, LOGS):
        os.makedirs(d, exist_ok=True)
    for f in glob.glob(os.path.join(LOGS, '*.log')):          # logs never grow without limit (keep one old copy)
        try:
            if os.path.getsize(f) > 5e6: os.replace(f, f + '.1')
        except OSError: pass
    f = os.path.join(DATA, 'LISEZ-MOI.txt')
    if not os.path.exists(f):
        open(f, 'w').write(README)


def engine_results(engine):
    d = os.path.join(RESULTS, engine); os.makedirs(d, exist_ok=True); return d


def start_model_path():
    """user-trained model if any, else the one shipped with the app."""
    f = os.path.join(MODELS, 'start_model.pkl')
    return f if os.path.exists(f) else BUNDLED_MODEL


def is_serato_library(d):
    """a Serato library folder: Serato makes 'database V2' on first launch, 'Subcrates' with the first crate."""
    return bool(d) and (os.path.isdir(os.path.join(d, 'Subcrates')) or os.path.isfile(os.path.join(d, 'database V2')))


def serato_candidates():
    """Serato library folders on this Mac: ~/Music/_Serato_, the _Serato_ folder of each external drive, and the
    one picked by hand in settings."""
    if os.environ.get('PHRASECRAFT_SERATO'): return [os.environ['PHRASECRAFT_SERATO']]     # imposed (tests): nothing else offered
    try: chosen = json.load(open(SETTINGS)).get('serato_dir')
    except (OSError, ValueError): chosen = None
    c = [os.path.join(HOME, 'Music', '_Serato_')] + sorted(glob.glob('/Volumes/*/_Serato_')) + ([chosen] if chosen else [])
    return list(dict.fromkeys(d for d in c if is_serato_library(d)))


def serato_dir():
    if os.environ.get('PHRASECRAFT_SERATO'): return os.environ['PHRASECRAFT_SERATO']    # imposed (tests: a copy)
    try: chosen = json.load(open(SETTINGS)).get('serato_dir')
    except (OSError, ValueError): chosen = None
    if chosen and os.path.isdir(chosen): return chosen
    c = serato_candidates()
    return c[0] if c else os.path.join(HOME, 'Music', '_Serato_')


def track_root(serato):
    """crate paths are stored without the leading part: '/' for the system drive, the volume for external drives."""
    return '/' if not serato.startswith('/Volumes/') else '/'.join(serato.split('/')[:3]) + '/'


def backup_dirs():
    """every backup folder (PhraseCraft's own + the older ~/Music/_Serato_Backup_*), newest first."""
    ds = glob.glob(os.path.join(BACKUPS, '*')) + glob.glob(LEGACY_BACKUPS)
    return sorted((d for d in ds if os.path.isdir(d)), key=os.path.getmtime, reverse=True)


def new_backup(kind):
    """unique folder per write (two writes in the same second get -2, -3...)."""
    import time
    base = os.path.join(BACKUPS, kind + '-' + time.strftime('%Y%m%d-%H%M%S')); d, n = base, 1
    while True:
        try: os.makedirs(d); return d
        except FileExistsError: n += 1; d = f'{base}-{n}'
