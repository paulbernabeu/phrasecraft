"""Analysis worker (run by the app under caffeinate). Same pipeline as analyse.py, one JSON event per line on stdout:
  {"ev":"start","path"} {"ev":"progress","path","pct","stage"} {"ev":"done","path","ok","seconds","error"} {"ev":"end"}
Usage: .venv/bin/python app/worker.py LIST.json"""
import json, os, re, shutil, subprocess, sys, time, warnings
warnings.filterwarnings('ignore')
os.environ.setdefault('ALLIN1_MODEL', 'harmonix-fold0')
os.environ.setdefault('PYTORCH_ENABLE_MPS_FALLBACK', '1')
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import analyse as A          # to_wav, stem_rms, result_path, track_id, MODEL

OUT = sys.stdout
sys.stdout = sys.stderr      # libraries print a lot: keep stdout for events only


def emit(**k):
    OUT.write(json.dumps(k, ensure_ascii=False) + '\n'); OUT.flush()


def main(paths):
    """Pipeline on Apple silicon: Demucs on the GPU for track N+1 runs while the CPU finishes track N
    (spectrograms, allin1 network with plain-PyTorch attention, beat tracking, stem energy)."""
    import threading
    import torch, allin1
    import natten_torch; natten_torch.patch_allin1()   # attention in plain PyTorch: 12x faster than NATTEN on CPU, same result
    an = sys.modules['allin1.analyze']
    cur = {}
    gpu = torch.backends.mps.is_available()
    os.makedirs(A.RES, exist_ok=True)

    def work_of(p):
        tid = A.track_id(p); return tid, os.path.join(A.TMP, tid)

    def separate(p):
        """decode + Demucs (GPU, CPU fallback) into the track's work dir; progress shown when it is the current track."""
        tid, work = work_of(p); os.makedirs(work, exist_ok=True)
        wav = os.path.join(work, tid + '.wav'); demix_dir = os.path.join(work, 'demix')
        if cur.get('p') == p: emit(ev='progress', path=p, pct=1, stage='décodage')
        if not os.path.exists(wav): A.to_wav(p, wav)
        out = os.path.join(demix_dir, 'htdemucs', tid)
        if os.path.exists(os.path.join(out, 'vocals.wav')): return
        prog = lambda f: emit(ev='progress', path=p, pct=5 + f * 65, stage='séparation') if cur.get('p') == p else None
        try: separate_in_server(wav, out, prog)              # Demucs kept loaded on the GPU (same maths)
        except Exception:
            if cur.get('p') == p: emit(ev='progress', path=p, pct=5, stage='séparation (CPU)')   # GPU failed: CPU
            separate_in_server(wav, out, prog, device='cpu')

    sp = {}

    def separate_in_server(wav, out, prog, device=None):
        """Demucs in its own long-lived process (model loaded once, true parallelism with allin1)."""
        if 'p' not in sp or sp['p'].poll() is not None:
            sp['p'] = subprocess.Popen([sys.executable, os.path.join(HERE, 'sep_server.py')], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
            json.loads(sp['p'].stdout.readline())               # {"ready": true}
        sp['p'].stdin.write(json.dumps(dict(wav=wav, out=out, device=device)) + '\n'); sp['p'].stdin.flush()
        for line in sp['p'].stdout:
            m = json.loads(line)
            if 'pct' in m: prog(m['pct'])
            elif m.get('done'): return
            elif 'error' in m: raise RuntimeError(m['error'])
        raise RuntimeError('processus Demucs arrêté')

    _load = an.load_pretrained_model       # allin1 model loaded once too
    _models = {}
    an.load_pretrained_model = lambda model_name, device: _models.setdefault((model_name, str(device)), _load(model_name=model_name, device=device))

    pre = {}                               # path -> [thread, error] : separation started ahead of time

    def prefetch(p):
        box = [None, None]
        def run():
            try: separate(p)
            except Exception as e: box[1] = e
        box[0] = threading.Thread(target=run, daemon=True); box[0].start(); pre[p] = box

    def demix(ps, demix_dir, dev):         # called by allin1.analyze: stems are ready (prefetched) or made now
        p = cur['p']
        if p in pre:
            if cur.get('p') == p and pre[p][0].is_alive(): emit(ev='progress', path=p, pct=5, stage='séparation')
            pre[p][0].join(); err = pre.pop(p)[1]
            if err: raise err
        else:
            separate(p)
        nxt = cur.get('next')
        if nxt and nxt not in pre: prefetch(nxt)   # GPU starts the next track while the CPU finishes this one
        emit(ev='progress', path=p, pct=72, stage='structure')
        return [demix_dir / 'htdemucs' / q.stem for q in ps]
    an.demix = demix

    for k, p in enumerate(paths):
        cur['p'] = p; cur['next'] = paths[k + 1] if k + 1 < len(paths) else None; t0 = time.time()
        emit(ev='start', path=p)
        tid, work = work_of(p); os.makedirs(work, exist_ok=True)
        rec = dict(path=p, id=tid, model=A.MODEL, analysed=time.strftime('%Y-%m-%d %H:%M'), engine='coreml' if os.path.isdir(os.path.join(HERE, 'models', 'htdemucs-core-fp32.mlpackage')) else ('mps' if gpu else 'cpu'))
        try:
            wav = os.path.join(work, tid + '.wav')
            if p not in pre: A.to_wav(p, wav)
            r = allin1.analyze(wav, out_dir=None, demix_dir=os.path.join(work, 'demix'),
                               spec_dir=os.path.join(work, 'spec'), device='cpu', multiprocess=False,
                               keep_byproducts=True, include_activations=False, model=A.MODEL)
            emit(ev='progress', path=p, pct=95, stage='énergie')
            rec.update(bpm=r.bpm, beats=[round(x, 3) for x in r.beats], beat_positions=r.beat_positions,
                       downbeats=[round(x, 3) for x in r.downbeats],
                       segments=[dict(start=round(s.start, 3), end=round(s.end, 3), label=s.label) for s in r.segments],
                       seconds=round(time.time() - t0, 1))
            rec.update(stem_hop=A.STEM_HOP, stem_rms=A.stem_rms(os.path.join(work, 'demix', 'htdemucs', tid)))
        except Exception as e:
            rec['error'] = repr(e)[:300]
        finally:
            if p in pre: pre[p][0].join(); pre.pop(p, None)
            shutil.rmtree(work, ignore_errors=True)
        json.dump(rec, open(A.result_path(p), 'w'), ensure_ascii=False)
        emit(ev='done', path=p, ok='error' not in rec, seconds=round(time.time() - t0, 1), error=rec.get('error'))
    if 'p' in sp: sp['p'].stdin.close(); sp['p'].wait(timeout=10)
    emit(ev='end')


if __name__ == '__main__':
    L = json.load(open(sys.argv[1]))
    main([x['path'] if isinstance(x, dict) else x for x in L])
