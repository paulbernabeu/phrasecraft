# Third-party software and models

PhraseCraft is released under the [GNU General Public License v3.0](LICENSE). The app bundles the components below;
each keeps its own license. All of them are compatible with GPL-3.0.

## Models

| Model | Used for | Source | License |
|---|---|---|---|
| All-In-One `harmonix-fold0` | beats, downbeats, song sections | [mir-aidj/all-in-one](https://github.com/mir-aidj/all-in-one) · [Hugging Face](https://huggingface.co/taejunkim/allinone) | MIT (code; the weights are tagged MIT on Hugging Face) |
| Hybrid Transformer Demucs (`htdemucs`) | drums / bass / vocals / other separation | [adefossez/demucs](https://github.com/adefossez/demucs) | MIT (repository license; the published weights carry no separate license) |
| START detector (`phrasecraft/models/`) | proposes a START on tracks without one | trained for PhraseCraft (features only, no audio, no track names) | GPL-3.0 |

Not shipped: madmom's trained models (CC BY-NC-SA 4.0). PhraseCraft only uses madmom's beat-tracking post-processing
(dynamic Bayesian network), which loads no model file.

## Runtime

| Component | License |
|---|---|
| [CPython 3.11](https://www.python.org/) (standalone build by [python-build-standalone](https://github.com/astral-sh/python-build-standalone)) | PSF-2.0 |
| [Tauri 2](https://tauri.app/) and its Rust crates (app window) | MIT OR Apache-2.0 |

## Python packages bundled in the app

| Package | Version | License | Project |
|---|---|---|---|
| allin1 | 1.1.0 | MIT | https://github.com/mir-aidj/all-in-one |
| antlr4-python3-runtime | 4.9.3 | BSD | http://www.antlr.org |
| anyio | 4.16.0 | MIT | https://github.com/agronholm/anyio |
| attrs | 26.1.0 | MIT | https://github.com/python-attrs/attrs |
| audioread | 3.1.0 | MIT | https://github.com/beetbox/audioread |
| cattrs | 26.2.1 | MIT | https://catt.rs |
| certifi | 2026.11.20 | MPL-2.0 | https://github.com/certifi/python-certifi |
| cffi | 2.1.1 | MIT-0 | https://github.com/python-cffi/cffi |
| charset-normalizer | 3.5.3 | MIT |  |
| click | 8.5.1 | BSD-3-Clause | https://github.com/pallets/click/ |
| cloudpickle | 3.1.3 | BSD-3-Clause | https://github.com/cloudpipe/cloudpickle |
| contourpy | 1.3.3 | BSD-3-Clause | https://github.com/contourpy/contourpy |
| coremltools | 9.0 | BSD | https://github.com/apple/coremltools |
| cycler | 0.12.1 | BSD-3-Clause | https://matplotlib.org/cycler/ |
| Cython | 3.3.2 | Apache-2.0 | https://cython.org/ |
| decorator | 5.3.2 | BSD-2-Clause | https://github.com/micheles/decorator |
| demucs | 4.1.0 | MIT | https://github.com/adefossez/demucs |
| einops | 0.8.2 | MIT | https://github.com/arogozhnikov/einops |
| filelock | 4.3.2 | MIT | https://github.com/tox-dev/filelock |
| fonttools | 4.69.1 | MIT | http://github.com/fonttools/fonttools |
| fsspec | 2026.9.0 | BSD-3-Clause | https://github.com/fsspec/filesystem_spec |
| h11 | 0.16.0 | MIT | https://github.com/python-hyper/h11 |
| hf-xet | 1.8.0 | Apache-2.0 | https://github.com/huggingface/xet-core |
| httpcore2 | 2.17.0 | BSD-3-Clause | https://github.com/pydantic/httpx2 |
| httpx2 | 2.17.0 | BSD-3-Clause | https://github.com/pydantic/httpx2 |
| huggingface_hub | 2.5.0 | Apache-2.0 | https://github.com/huggingface/huggingface_hub |
| hydra-core | 1.3.8 | MIT | https://github.com/hydra-ecosystem/hydra |
| idna | 3.20 | BSD-3-Clause | https://github.com/kjd/idna |
| Jinja2 | 3.1.6 | BSD-3-Clause | https://github.com/pallets/jinja/ |
| joblib | 1.6.0 | BSD-3-Clause | https://joblib.readthedocs.io |
| julius | 0.2.8 | MIT | https://github.com/adefossez/julius |
| kiwisolver | 1.5.1 | BSD-3-Clause | https://github.com/nucleic/kiwi |
| lameenc | 1.9.0 | LGPL-3.0-or-later | https://github.com/chrisstaite/lameenc |
| lazy-loader | 0.6 | BSD-3-Clause | https://scientific-python.org/specs/spec-0001/ |
| librosa | 0.11.0 | ISC | https://librosa.org |
| llvmlite | 0.50.0 | BSD-2-Clause AND Apache-2.0 WITH LLVM-exception | http://llvmlite.readthedocs.io |
| madmom | 0.17.dev0 | BSD-3-Clause (code; its CC BY-NC-SA models are NOT shipped) | https://github.com/CPJKU/madmom |
| MarkupSafe | 3.0.4 | BSD-3-Clause | https://github.com/pallets/markupsafe/ |
| matplotlib | 3.11.2 | PSF-based (Matplotlib License) | https://matplotlib.org |
| mido | 1.3.3 | MIT | https://github.com/mido/mido |
| mpmath | 1.3.0 | BSD | http://mpmath.org/ |
| msgpack | 1.2.4 | Apache-2.0 | https://msgpack.org/ |
| narwhals | 2.30.0 | MIT | https://github.com/narwhals-dev/narwhals |
| natten | 0.17.5 | MIT | https://github.com/SHI-Labs/NATTEN |
| networkx | 3.6.1 | BSD-3-Clause | https://networkx.org/ |
| numba | 0.68.1 | BSD | https://numba.pydata.org |
| numpy | 1.26.4 | BSD-3-Clause | https://numpy.org |
| omegaconf | 2.3.1 | BSD-3-Clause | https://github.com/omry/omegaconf |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| pillow | 13.0.0 | MIT-CMU | https://python-pillow.org |
| pip | 26.3 | MIT | https://pip.pypa.io/ |
| platformdirs | 4.14.9 | MIT | https://github.com/tox-dev/platformdirs |
| pooch | 1.9.0 | BSD-3-Clause | https://github.com/fatiando/pooch |
| protobuf | 7.36.2 | BSD-3-Clause | https://developers.google.com/protocol-buffers/ |
| py-spy | 0.4.4 | MIT | https://github.com/benfred/py-spy |
| pyaml | 26.7.0 | WTFPL | https://github.com/mk-fg/pretty-yaml |
| pycparser | 3.12 | BSD-3-Clause | https://github.com/eliben/pycparser |
| pyparsing | 3.3.3 | MIT | https://github.com/pyparsing/pyparsing/ |
| python-dateutil | 4.0.0 | BSD-3-Clause | https://github.com/dateutil/dateutil |
| PyYAML | 6.0.4 | MIT | https://pyyaml.org/ |
| requests | 2.34.2 | Apache-2.0 | https://github.com/psf/requests |
| safetensors | 0.8.0 | Apache-2.0 | https://github.com/huggingface/safetensors |
| scikit-learn | 1.9.1 | BSD-3-Clause | https://scikit-learn.org |
| scipy | 1.17.1 | BSD-3-Clause | https://scipy.org/ |
| setuptools | 84.2.1 | MIT | https://github.com/pypa/setuptools |
| soundfile | 0.14.0 | BSD 3-Clause License | https://github.com/bastibe/python-soundfile |
| soxr | 1.2.0 | LGPL-2.1-or-later | https://github.com/dofuuz/python-soxr |
| sphn | 0.2.1 | MIT OR Apache-2.0 |  |
| sympy | 1.13.1 | BSD | https://sympy.org |
| threadpoolctl | 3.8.0 | BSD-3-Clause | https://github.com/joblib/threadpoolctl |
| torch | 2.5.1 | BSD-3-Clause | https://pytorch.org/ |
| torchaudio | 2.5.1 | BSD-2-Clause | https://github.com/pytorch/audio |
| tqdm | 4.70.1 | MPL-2.0 AND MIT | https://tqdm.github.io |
| truststore | 0.10.5 | MIT | https://github.com/sethmlarson/truststore |
| typing_extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |
| tzdata | 2026.6 | Apache-2.0 | https://github.com/python/tzdata |
| urllib3 | 2.8.0 | MIT |  |
| wheel | 0.48.0 | MIT | https://github.com/pypa/wheel |

The full license texts are inside the app: `PhraseCraft.app/Contents/Resources/engine/python/lib/python3.11/site-packages/<package>.dist-info/`.
