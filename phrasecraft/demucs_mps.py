"""Demucs on the Apple GPU (MPS): the few conv1d / conv_transpose1d over very long signals (> 65536 samples, refused
by MPS) run on CPU, everything else on the GPU. Usage: same arguments as `python -m demucs.separate`."""
import os, sys
os.environ.setdefault('PYTORCH_ENABLE_MPS_FALLBACK', '1')
import torch, torch.nn.functional as F

LIMIT = 65536
_c1, _ct1 = F.conv1d, F.conv_transpose1d


def _on_cpu(fn, x, w, b, *a, **k):
    out = fn(x.cpu(), w.cpu(), None if b is None else b.cpu(), *a, **k)
    return out.to(x.device)


def conv1d(x, w, b=None, *a, **k):
    if x.device.type == 'mps' and (x.shape[-1] > LIMIT or w.shape[0] > LIMIT): return _on_cpu(_c1, x, w, b, *a, **k)
    try: return _c1(x, w, b, *a, **k)
    except NotImplementedError: return _on_cpu(_c1, x, w, b, *a, **k)


def conv_transpose1d(x, w, b=None, *a, **k):
    if x.device.type == 'mps' and x.shape[-1] > LIMIT // 4: return _on_cpu(_ct1, x, w, b, *a, **k)
    try: return _ct1(x, w, b, *a, **k)
    except NotImplementedError: return _on_cpu(_ct1, x, w, b, *a, **k)


F.conv1d, F.conv_transpose1d = conv1d, conv_transpose1d
torch.conv1d = conv1d

if __name__ == '__main__':
    from demucs.separate import main
    main(sys.argv[1:])
