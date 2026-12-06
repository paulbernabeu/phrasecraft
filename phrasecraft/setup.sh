#!/bin/zsh
# Rebuild the PhraseCraft development environment from scratch (Apple Silicon, macOS, Xcode CLT required).
set -e
cd "$(dirname "$0")"
UV=~/.local/bin/uv
[ -x $UV ] || curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
$UV venv --python 3.11 .venv
export PATH=$PWD/.venv/bin:$PATH
$UV pip install --python .venv/bin/python "torch==2.5.1" "torchaudio==2.5.1" "numpy<2" cython cmake ninja wheel setuptools soundfile scipy coremltools
$UV pip install --python .venv/bin/python --no-build-isolation "git+https://github.com/CPJKU/madmom"

# NATTEN 0.17.5 from source, patched (clang 21 flag + no-CUDA guard)
mkdir -p build_src && cd build_src
if [ ! -d natten-0.17.5 ]; then
  curl -sL https://files.pythonhosted.org/packages/source/n/natten/natten-0.17.5.tar.gz -o natten.tar.gz && tar xzf natten.tar.gz
  sed -i '' 's|-std=c++17")|-std=c++17 -Wno-invalid-specialization")|' natten-0.17.5/csrc/CMakeLists.txt
  sed -i '' 's|^    major, minor = torch.cuda.get_device_capability(device_index)|    if not torch.cuda.is_available():\n        return 0\n    major, minor = torch.cuda.get_device_capability(device_index)|' natten-0.17.5/src/natten/utils/misc.py
fi
cd ..
NATTEN_N_WORKERS=6 $UV pip install --python .venv/bin/python --no-build-isolation ./build_src/natten-0.17.5
$UV pip install --python .venv/bin/python --no-build-isolation allin1 demucs "numpy<2"

# allin1 -> natten>=0.17 API
.venv/bin/python - <<'EOF'
import allin1, os
p = os.path.join(os.path.dirname(allin1.__file__), 'models', 'dinat.py')
s = open(p).read()
old = 'from natten.functional import natten1dav, natten1dqkrpb, natten2dav, natten2dqkrpb\n'
if old in s:
    s = s.replace(old, '''# patched (PhraseCraft setup): natten>=0.17 API
from natten.functional import na1d_qk, na1d_av, na2d_qk, na2d_av
def natten1dqkrpb(q, k, rpb, kernel_size, dilation): return na1d_qk(q, k, kernel_size=kernel_size, dilation=dilation, rpb=rpb)
def natten2dqkrpb(q, k, rpb, kernel_size, dilation): return na2d_qk(q, k, kernel_size=kernel_size, dilation=dilation, rpb=rpb)
def natten1dav(a, v, kernel_size, dilation): return na1d_av(a, v, kernel_size=kernel_size, dilation=dilation)
def natten2dav(a, v, kernel_size, dilation): return na2d_av(a, v, kernel_size=kernel_size, dilation=dilation)
''')
    open(p, 'w').write(s)
EOF
.venv/bin/python -c "import allin1; print('phrasecraft env OK')"
