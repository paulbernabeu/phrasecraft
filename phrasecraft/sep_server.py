"""Persistent Demucs process for a whole analysis batch: model loaded once on the Apple GPU, runs in parallel
with allin1 (separate process = no shared CPU lock). Protocol (one JSON per line):
  stdin  {"wav": ..., "out": ...}                  stdout {"pct": 0..1} ... then {"done": true} or {"error": "..."}"""
import json, os, sys, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
OUT = sys.stdout; sys.stdout = sys.stderr


def say(**k): OUT.write(json.dumps(k) + '\n'); OUT.flush()


if __name__ == '__main__':
    from separator import Separator, COREML, coreml_available
    seps = {}
    say(ready=True, coreml=coreml_available())
    for line in sys.stdin:
        job = json.loads(line); dev = job.get('device')
        order = [dev] if dev else (['coreml', None] if coreml_available() else [None])   # Core ML, then PyTorch
        for d in order:
            try:
                if d not in seps: seps[d] = Separator(coreml=COREML) if d == 'coreml' else Separator(device=d)
                seps[d].run(job['wav'], job['out'], progress=lambda f: say(pct=round(f, 3)))
                say(done=True, engine=d or 'mps'); break
            except Exception as e:
                err = repr(e)[:300]
        else:
            say(error=err)
