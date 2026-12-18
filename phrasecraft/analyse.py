"""Shared pieces of the analysis (run by app/worker.py): where a track's result lives, decoding to a temporary WAV
(afconvert, built into macOS), stem energy curves. READ-ONLY on music files."""
import hashlib, os, subprocess, sys, warnings
warnings.filterwarnings('ignore')
os.environ.setdefault('PYTORCH_ENABLE_MPS_FALLBACK', '1')  # demucs conv1d > 65536 ch unsupported on MPS
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths
MODEL = os.environ.get('ALLIN1_MODEL', 'harmonix-all')  # 'harmonix-all' = ensemble of 8 folds; 'harmonix-fold0' = 1 model, ~8x faster
paths.ensure()
RES = paths.engine_results(MODEL)
TMP = paths.TMP


def track_id(path):
    return hashlib.md5(path.encode('utf8')).hexdigest()[:16]


def result_path(path):
    return os.path.join(RES, track_id(path) + '.json')


STEM_HOP = 0.25  # s


def stem_rms(stem_dir):
    """RMS in dB per STEM_HOP seconds for each Demucs stem (drums/bass/vocals/other) -> breaks = drums ~off."""
    import numpy as np, soundfile as sf
    out = {}
    for st in ('drums', 'bass', 'vocals', 'other'):
        y, sr = sf.read(os.path.join(stem_dir, st + '.wav'), always_2d=True)
        y = y.mean(1); h = int(sr * STEM_HOP); n = len(y) // h
        e = (y[:n * h].reshape(n, h) ** 2).mean(1)
        out[st] = [round(float(v), 1) for v in 10 * np.log10(e + 1e-10)]
    return out


def to_wav(path, dst):
    subprocess.run(['afconvert', '-f', 'WAVE', '-d', 'LEI16@44100', '-c', '2', path, dst],
                   check=True, capture_output=True)
