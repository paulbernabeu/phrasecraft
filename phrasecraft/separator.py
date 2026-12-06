"""Demucs htdemucs kept in memory (no process start + model load per track): neural core on Core ML (Apple GPU,
1.5-2x faster than PyTorch MPS, identical results) when the converted model is present, else PyTorch on MPS.
Same maths as `python -m demucs.separate --shifts 0` (demucs.api.Separator + save_audio 16-bit, clip 'rescale'),
long convolutions refused by Metal on CPU (demucs_mps patch). Options measured in bench_sep.py: overlap, fp16."""
import os
from pathlib import Path
import demucs_mps                     # noqa: F401  (patches conv1d / conv_transpose1d for MPS)
import torch


def use_coreml(model, mlpackage, units='CPU_AND_GPU'):
    """replace HTDemucs.forward: STFT / iSTFT in PyTorch (CPU), neural core in Core ML (Apple GPU)."""
    import coremltools as ct, numpy as np
    from coreml_demucs import inputs, finish
    ml = ct.models.MLModel(mlpackage, compute_units=getattr(ct.ComputeUnit, units))
    L = int(model.segment * model.samplerate)
    import torch.nn.functional as F

    def forward(mix):
        length = mix.shape[-1]
        if length < L: mix = F.pad(mix, (0, L - length))
        outs = []
        for b in range(mix.shape[0]):                        # Core ML model is traced for batch 1
            x, xt, ctx = inputs(model, mix[b:b + 1].float().cpu())
            o = ml.predict({'x': x.numpy(), 'xt': xt.numpy()})
            outs.append(finish(model, torch.from_numpy(np.asarray(o['y'])), torch.from_numpy(np.asarray(o['yt'])), ctx, L))
        y = torch.cat(outs)
        return y[..., :length]
    model.forward = forward


COREML = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models', 'htdemucs-core-fp32.mlpackage')


def coreml_available():
    try:
        import coremltools  # noqa
        return os.path.isdir(COREML)
    except ImportError:
        return False


class Separator:
    def __init__(self, device=None, overlap=0.25, half=False, coreml=None):
        """coreml = path of the converted core (.mlpackage) -> neural core on Core ML, rest on CPU."""
        from demucs.api import Separator as S
        self.device = 'cpu' if coreml else (device or ('mps' if torch.backends.mps.is_available() else 'cpu'))
        self.half = half and self.device == 'mps'
        self.cb = None
        self.s = S(model='htdemucs', device=self.device, shifts=0, overlap=overlap, progress=False, callback=self._cb)
        if coreml:
            for m in self.s.model.models: use_coreml(m, coreml)

    def _cb(self, d):
        if self.cb and d.get('audio_length'):
            try: self.cb(min(1.0, (d['segment_offset'] + 1) / d['audio_length']))
            except Exception: pass

    def run(self, wav, out_dir, progress=None):
        """separate `wav` into out_dir/{drums,bass,other,vocals}.wav (16-bit, like demucs.separate)."""
        from demucs.audio import save_audio
        self.cb = progress
        os.makedirs(out_dir, exist_ok=True)
        if self.half:
            with torch.autocast(device_type='mps', dtype=torch.float16):
                _, res = self.s.separate_audio_file(Path(wav))
        else:
            _, res = self.s.separate_audio_file(Path(wav))
        for name, src in res.items():
            save_audio(src.float(), os.path.join(out_dir, f'{name}.wav'), samplerate=self.s.samplerate,
                       clip='rescale', as_float=False, bits_per_sample=16)
        self.cb = None
