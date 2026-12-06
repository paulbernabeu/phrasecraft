"""Remove the build machine's traces from the app's embedded engine (called by build_app.sh), then check none is left.

Compiled modules (NATTEN, madmom…) keep the paths they were built from in error messages and debug info, and the
standalone Python keeps its install folder. They are replaced by '/' of the same length (nothing moves in the binary;
only message text changes); build leftovers (CMake files, pip's direct_url.json, bytecode caches) are deleted.
Usage: python scrub_bundle.py ENGINE_DIR PYTHON_INSTALL_DIR   -> exit 1 if a trace remains
"""
import os, re, shutil, subprocess, sys

ENG, PYDIR = sys.argv[1], sys.argv[2]
HOME = os.path.expanduser('~')
FORBIDDEN = [HOME.encode(), b'track' + b'sense', b'_Serato_' + b'Scripts']          # split: this file is checked too
OLD = b'drop' + b'sense'                                                                 # the app's earlier name
if not os.path.isdir(os.path.join(ENG, 'code', OLD.decode())): FORBIDDEN.append(OLD)    # (still the private folder's name)
SP = os.path.join(ENG, 'python', 'lib', 'python3.11', 'site-packages')

for n in ('CMakeFiles', 'CMakeCache.txt', 'Makefile', 'cmake_install.cmake'):
    p = os.path.join(SP, n)
    shutil.rmtree(p) if os.path.isdir(p) else os.path.exists(p) and os.remove(p)
for root, dirs, files in os.walk(ENG):
    for d in [d for d in dirs if d == '__pycache__']: shutil.rmtree(os.path.join(root, d)); dirs.remove(d)
    if root.endswith('.dist-info') and 'direct_url.json' in files: os.remove(os.path.join(root, 'direct_url.json'))

PATH = re.compile(rb'(' + re.escape(HOME.encode()) + rb'[A-Za-z0-9_./+\-]*)')
def blank(m):
    """keep what follows site-packages/ (or the file name), blank the folder part with '/'"""
    s = m.group(1); k = s.rfind(b'/site-packages/')
    keep = s[k + len(b'/site-packages/'):] if k >= 0 else s.rsplit(b'/', 1)[-1]
    return b'/' * (len(s) - len(keep)) + keep

changed = []
for root, dirs, files in os.walk(ENG):
    for n in files:
        p = os.path.join(root, n)
        if os.path.islink(p): continue
        b = open(p, 'rb').read()
        if HOME.encode() not in b: continue
        if n.startswith('_sysconfigdata'):             # Python's own install folder: a neutral one
            nb = b.replace(PYDIR.encode(), b'/opt/python3.11')
        else:
            nb = PATH.sub(blank, b)
        assert len(nb) == len(b) or n.startswith('_sysconfigdata')
        open(p, 'wb').write(nb); changed.append(p)
        if n.endswith(('.so', '.dylib')) or os.access(p, os.X_OK) and b[:4] in (b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe'):
            subprocess.run(['codesign', '--force', '-s', '-', p], check=True, capture_output=True)
lib = os.path.join(ENG, 'python', 'lib', 'libpython3.11.dylib')         # its id still named the install folder
if os.path.exists(lib):
    subprocess.run(['install_name_tool', '-id', '@rpath/libpython3.11.dylib', lib], check=True, capture_output=True)
    subprocess.run(['codesign', '--force', '-s', '-', lib], check=True, capture_output=True)

left = []
for root, dirs, files in os.walk(ENG):
    for n in files:
        p = os.path.join(root, n)
        if os.path.islink(p): continue
        b = open(p, 'rb').read()
        left += [f'{os.path.relpath(p, ENG)}: {w.decode()}' for w in FORBIDDEN if w in b]
print(f'nettoyage du moteur : {len(changed)} fichiers neutralisés')
if left:
    print('TRACES RESTANTES :\n' + '\n'.join(left[:30])); sys.exit(1)
