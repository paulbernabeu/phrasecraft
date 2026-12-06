"""PhraseCraft structure analysis with All-In-One (allin1). READ-ONLY on music files.

Usage:
  .venv/bin/python analyse.py track1.flac track2.mp3 ...
  .venv/bin/python analyse.py --list tracks.json        (list of paths or of {"path": ...})

For each track: decode to a temp WAV (afconvert, built into macOS), run allin1
(Demucs stems + beats/downbeats + segments), save results/<id>.json, delete temp files.
Resumable: tracks already in results/ are skipped. Runs sequentially on purpose
(multiprocessing + numpy can hang silently on this Mac).
"""
import hashlib, json, os, subprocess, sys, time, shutil, warnings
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


def load_result(path):
    p = result_path(path)
    if not os.path.exists(p): return None
    r = json.load(open(p))
    return None if 'error' in r else r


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


def analyse(paths, device=None):
    import torch, allin1; _an = sys.modules['allin1.analyze']
    device = device or 'cpu'  # NATTEN has no MPS kernels
    # Demucs hits an MPS limit (conv1d > 65536 channels) -> stems on CPU too.
    _demix = _an.demix
    _an.demix = lambda paths, demix_dir, dev: _demix(paths, demix_dir, 'cpu')
    os.makedirs(RES, exist_ok=True)
    todo = [p for p in paths if load_result(p) is None or 'stem_rms' not in load_result(p)]
    print(f'{len(paths)} tracks, {len(todo)} to analyse on {device}', flush=True)
    t0 = time.time()
    for k, p in enumerate(todo):
        tid = track_id(p)
        work = os.path.join(TMP, tid)
        os.makedirs(work, exist_ok=True)
        rec = dict(path=p, id=tid, model=MODEL, analysed=time.strftime('%Y-%m-%d %H:%M'))
        try:
            wav = os.path.join(work, tid + '.wav')
            to_wav(p, wav)
            t1 = time.time()
            r = allin1.analyze(wav, out_dir=None, demix_dir=os.path.join(work, 'demix'),
                               spec_dir=os.path.join(work, 'spec'), device=device,
                               keep_byproducts=True, include_activations=False, model=MODEL)
            rec.update(bpm=r.bpm, beats=[round(x, 3) for x in r.beats], beat_positions=r.beat_positions,
                       downbeats=[round(x, 3) for x in r.downbeats],
                       segments=[dict(start=round(s.start, 3), end=round(s.end, 3), label=s.label) for s in r.segments],
                       seconds=round(time.time() - t1, 1))
            rec.update(stem_hop=STEM_HOP, stem_rms=stem_rms(os.path.join(work, 'demix', 'htdemucs', tid)))
        except Exception as e:
            rec['error'] = repr(e)[:300]
        finally:
            shutil.rmtree(work, ignore_errors=True)
        json.dump(rec, open(result_path(p), 'w'), ensure_ascii=False)
        el = time.time() - t0
        print(f'{k+1}/{len(todo)} {rec.get("seconds", "ERR")}s  {os.path.basename(p)[:60]}'
              f'  (reste ~{el/(k+1)*(len(todo)-k-1)/60:.0f} min)', flush=True)
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a and a[0] == '--list':
        L = json.load(open(a[1]))
        paths = [x['path'] if isinstance(x, dict) else x for x in L]
    else:
        paths = a
    analyse(paths)
