"""Core ML spike for Demucs htdemucs (Apple silicon). The neural core (encoders + cross-transformer + decoders) is
converted to Core ML; STFT / iSTFT / normalisation stay in PyTorch (complex numbers). Measures speed and output
difference vs PyTorch on a real 7.8 s segment.  Usage: .venv/bin/python coreml_demucs.py TRACK [--convert]"""
import os, sys, time, warnings
warnings.filterwarnings('ignore')
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import numpy as np, torch
from einops import rearrange
MODELS = os.path.join(os.path.expanduser('~'), 'Music', 'PhraseCraft', 'Modèles')


class Core(torch.nn.Module):
    """HTDemucs.forward between the normalised inputs and the decoders' outputs (no STFT, no complex)."""
    def __init__(self, m):
        super().__init__(); self.m = m

    def forward(self, x, xt):
        m = self.m
        saved, saved_t, lengths, lengths_t = [], [], [], []
        for idx, encode in enumerate(m.encoder):
            lengths.append(x.shape[-1]); inject = None
            if idx < len(m.tencoder):
                lengths_t.append(xt.shape[-1]); tenc = m.tencoder[idx]; xt = tenc(xt)
                if not tenc.empty: saved_t.append(xt)
                else: inject = xt
            x = encode(x, inject)
            if idx == 0 and m.freq_emb is not None:
                frs = torch.arange(x.shape[-2], device=x.device)
                emb = m.freq_emb(frs).t()[None, :, :, None].expand_as(x)
                x = x + m.freq_emb_scale * emb
            saved.append(x)
        if m.crosstransformer:
            if m.bottom_channels:
                b, c, f, t = x.shape
                x = rearrange(x, "b c f t-> b c (f t)"); x = m.channel_upsampler(x)
                x = rearrange(x, "b c (f t)-> b c f t", f=f); xt = m.channel_upsampler_t(xt)
            x, xt = m.crosstransformer(x, xt)
            if m.bottom_channels:
                x = rearrange(x, "b c f t-> b c (f t)"); x = m.channel_downsampler(x)
                x = rearrange(x, "b c (f t)-> b c f t", f=f); xt = m.channel_downsampler_t(xt)
        for idx, decode in enumerate(m.decoder):
            skip = saved.pop(-1); x, pre = decode(x, skip, lengths.pop(-1))
            offset = m.depth - len(m.tdecoder)
            if idx >= offset:
                tdec = m.tdecoder[idx - offset]; length_t = lengths_t.pop(-1)
                if tdec.empty: pre = pre[:, :, 0]; xt, _ = tdec(pre, None, length_t)
                else: skip = saved_t.pop(-1); xt, _ = tdec(xt, skip, length_t)
        return x, xt


def inputs(m, mix):
    """same pre-processing as HTDemucs.forward -> (x, xt) normalised + what is needed to finish."""
    z = m._spec(mix); mag = m._magnitude(z)
    mean, std = mag.mean(dim=(1, 2, 3), keepdim=True), mag.std(dim=(1, 2, 3), keepdim=True)
    x = (mag - mean) / (1e-5 + std)
    meant, stdt = mix.mean(dim=(1, 2), keepdim=True), mix.std(dim=(1, 2), keepdim=True)
    xt = (mix - meant) / (1e-5 + stdt)
    return x, xt, (z, mean, std, meant, stdt)


def finish(m, x, xt, ctx, length):
    z, mean, std, meant, stdt = ctx
    B, C, Fq, T = z.shape[0], None, z.shape[-2], z.shape[-1]
    S = len(m.sources)
    x = x.view(B, S, -1, Fq, T) * std[:, None] + mean[:, None]
    x = m._ispec(m._mask(z, x), length)
    xt = xt.view(B, S, -1, length) * stdt[:, None] + meant[:, None]
    return xt + x


def main():
    import soundfile as sf, coremltools as ct, subprocess, tempfile
    from demucs.pretrained import get_model
    m = get_model('htdemucs').models[0].eval()
    L = int(m.segment * m.samplerate)
    tr = sys.argv[1]; wav = os.path.join(tempfile.mkdtemp(), 't.wav')
    subprocess.run(['afconvert', '-f', 'WAVE', '-d', 'LEI16@44100', '-c', '2', tr, wav], check=True)
    y, sr = sf.read(wav, dtype='float32'); seg = torch.from_numpy(y[int(60 * sr):int(60 * sr) + L].T.copy())[None]
    core = Core(m).eval()
    with torch.no_grad():
        x, xt, ctx = inputs(m, seg)
        ref_x, ref_xt = core(x, xt); ref = finish(m, ref_x, ref_xt, ctx, L)
        # PyTorch timings: CPU and MPS (the current engine uses MPS + CPU fallback for long convs)
        t = time.time(); [core(x, xt) for _ in range(3)]; t_cpu = (time.time() - t) / 3
        import demucs_mps  # noqa
        cm = Core(m).to('mps').eval(); xm, xtm = x.to('mps'), xt.to('mps')
        cm(xm, xtm); torch.mps.synchronize(); t = time.time()
        for _ in range(3): cm(xm, xtm)
        torch.mps.synchronize(); t_mps = (time.time() - t) / 3
        cm.to('cpu')
    print(f'segment 7,8 s : PyTorch CPU {t_cpu:.2f} s | PyTorch GPU (actuel) {t_mps:.2f} s')
    os.makedirs(MODELS, exist_ok=True)
    traced = torch.jit.trace(core, (x, xt), check_trace=False)
    for prec, units, name in ((ct.precision.FLOAT32, ct.ComputeUnit.CPU_AND_GPU, 'fp32-GPU'),
                              (ct.precision.FLOAT16, ct.ComputeUnit.ALL, 'fp16-NeuralEngine'),
                              (ct.precision.FLOAT16, ct.ComputeUnit.CPU_AND_GPU, 'fp16-GPU')):
        f = os.path.join(MODELS, f'htdemucs-core-{name}.mlpackage')
        if not os.path.exists(f):
            t = time.time()
            ml = ct.convert(traced, inputs=[ct.TensorType(name='x', shape=x.shape), ct.TensorType(name='xt', shape=xt.shape)],
                            outputs=[ct.TensorType(name='y'), ct.TensorType(name='yt')], compute_precision=prec,
                            minimum_deployment_target=ct.target.macOS14, convert_to='mlprogram')
            ml.save(f); print(f'  conversion {name} : {time.time() - t:.0f} s')
        ml = ct.models.MLModel(f, compute_units=units)
        feed = {'x': x.numpy(), 'xt': xt.numpy()}
        ml.predict(feed); t = time.time()
        for _ in range(3): out = ml.predict(feed)
        dt = (time.time() - t) / 3
        out_x, out_xt = torch.from_numpy(out['y']), torch.from_numpy(out['yt'])
        res = finish(m, out_x, out_xt, ctx, L)
        db = 10 * np.log10(float((ref ** 2).mean() / max(((ref - res) ** 2).mean(), 1e-20)))
        print(f'  Core ML {name:<18} {dt:.2f} s / segment ({t_mps / dt:.1f}× vs actuel) | écart {db:.0f} dB sous le signal')


def build(out):
    """convert the neural core of htdemucs to Core ML (fp32, Apple GPU) -> out (.mlpackage). Used by build_app.sh."""
    import coremltools as ct
    from demucs.pretrained import get_model
    m = get_model('htdemucs').models[0].eval(); L = int(m.segment * m.samplerate)
    with torch.no_grad():
        x, xt, _ = inputs(m, torch.zeros(1, 2, L).normal_(0, 0.1))
        traced = torch.jit.trace(Core(m).eval(), (x, xt), check_trace=False)
    ml = ct.convert(traced, inputs=[ct.TensorType(name='x', shape=x.shape), ct.TensorType(name='xt', shape=xt.shape)],
                    outputs=[ct.TensorType(name='y'), ct.TensorType(name='yt')], compute_precision=ct.precision.FLOAT32,
                    minimum_deployment_target=ct.target.macOS14, convert_to='mlprogram')
    ml.save(out)


if __name__ == '__main__':
    if '--build' in sys.argv: build(sys.argv[sys.argv.index('--build') + 1])
    else: main()
