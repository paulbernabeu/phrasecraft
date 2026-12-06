# Architecture

```
PhraseCraft.app (Rust / Tauri 2)        native window; starts the embedded engine (tracks = Serato crates)
   │  http://127.0.0.1:8765
server.py (Python, http.server)         JSON API, persistent queue, writes in the background
   ├── worker.py (separate process)     analysis: afconvert → Demucs (stems) → All-In-One → stem energy
   │                                     one JSON event per line (start / progress / done / end); caffeinate
   └── engine.py                        crates, status, preview, write plans, grids, undo, settings
         ├── write_outs.py               exits after the START (All-In-One candidates + breaks heard in the stems)
         ├── write_structure.py          full structure
         ├── start_eval.py               START detector (HistGradientBoosting on bar lines)
         ├── cuenames.py                 cue names per language / user names, recognised in any language
         └── base/tags.py                Serato tags: Markers2, BeatGrid, Tempo Map (Lucid), crates
ui/ (HTML/CSS/JS, no framework)         list, progress, canvas preview, dialogs, shortcuts, en/es translations
```

## Locations (`phrasecraft/paths.py` is the only file that knows them)

- **Data** `~/Music/PhraseCraft/` (`$PHRASECRAFT_DATA` moves it):
  `Analyses/harmonix-fold0/<md5(path)[:16]>.json` (beats, downbeats, All-In-One segments, `stem_rms` = dB per 0.25 s
  for drums / bass / vocals / other) · `Formes d'onde/<id>.npy` (peak per 20 ms) · `Modèles/start_model.pkl` (else the
  detector shipped in `phrasecraft/models/`) · `Sauvegardes/<type>-<date>/patches.json`
  (`{path, offset, orig_hex, new_hex}`) · `Journaux/` · `reglages.json` · `file-attente.json`.
  The app never writes user data inside its bundle, so replacing the app (update) keeps everything; a test checks it.
- **Serato**: `~/Music/_Serato_` and `/Volumes/*/_Serato_` (crate paths relative to the drive root), or the folder
  chosen in Settings (`$PHRASECRAFT_SERATO` for tests). Crate order: `neworder.pref`.
- **Code**: the repository (development) or `PhraseCraft.app/Contents/Resources/engine/code/` (installed).

## Self-contained app (`phrasecraft/app/build_app.sh`)

`Contents/Resources/engine/` = `python/` (standalone CPython 3.11 + site-packages: torch, allin1, demucs, natten,
scikit-learn…) · `code/` (phrasecraft + base) · `models/hf/` (All-In-One harmonix-fold0 and Demucs htdemucs weights,
read offline through `HF_HUB_CACHE`, `HF_HUB_OFFLINE=1`). NATTEN is compiled locally: its absolute rpath is replaced
by `@loader_path/../torch/lib` and the module re-signed; the app is signed ad hoc (`codesign -s -`).
Not shipped: madmom's trained models (CC BY-NC-SA; only madmom's DBN post-processing is used, which loads none).

The DMG (`--dmg`) is laid out by [dmgbuild](https://github.com/dmgbuild/dmgbuild) (`app/dmg/dmg_settings.py`) on a
background drawn by `app/dmg/make_background.py`: drag arrow and the three first-launch steps for an unsigned app.

## Safe writing to Serato tags

- **Markers2** (cues): base64 (FLAC: double base64 inside the Vorbis comment `SERATO_MARKERS_V2`). The `CUE` entries
  are replaced, then re-encoded **in the same style** (with or without `=`, 72/76-character lines, final newline) and
  padded with `\0` → same length, patched in place.
- **AIFF**: tags in an `ID3 ` chunk (big-endian; WAV: `id3 ` little-endian); `write_sections.chunk_pref` picks the same
  chunk as the reader when a file has both.
- **Markers_** (MP3/WAV/AIFF): Serato reads pads 1-5 here first → copied too (22-byte entries, "serato32" integers).
- **BeatGrid**: markers `float pos, uint beats` + terminal `float pos, float bpm` → offset / BPM patched in place.
- **Tempo Map** (Lucid): `double` anchor at offset 4, segments (tick `int64`, bpm `double`) → only the anchor moves.
- Every patch is checked: expected original bytes, identical file size, cues / grid read back.
  The original bytes are saved first, so undo restores them exactly.

## Apple silicon only

PhraseCraft targets Apple-silicon Macs only. On an M2 an analysis takes **~30 s per track** (vs ~100–130 s naively):

| Step | Before | Now | How |
|---|---|---|---|
| Demucs htdemucs separation | 66 s (CPU) | **~15 s** | Core ML (`coreml_demucs.py`, `separator.py`): the network core (encoders, transformer, decoders) converted to Core ML fp32 at build time; STFT/iSTFT stay in PyTorch; one Demucs process (`sep_server.py`) stays loaded for the batch. Fallback: PyTorch on the GPU (`demucs_mps.py`, MPS), then CPU |
| All-In-One network (DiNAT) | 26.6 s | **2.2 s** | `natten_torch.py`: neighbourhood attention rewritten in plain PyTorch (same maths as NATTEN, checked to 10⁻⁶) |
| Pipelining | — | −20 % | `worker.py`: the GPU separates the next track while the CPU finishes the current one |
| Reproducibility | variable | identical | `--shifts 0`: Demucs without random shifts → same track, same result |

Results are unchanged: with the same separation, sections, beats and downbeats are strictly identical between NATTEN
and `natten_torch`.

## Tests

`phrasecraft/tests/test_phrasecraft.py`, run by `build_app.sh` before building. They work on copies in a temporary
folder with a fake Serato library built from scratch, never on yours. Tests that need real audio read their sample
tracks from `~/Music/PhraseCraft/tests.json` (or `$PHRASECRAFT_TEST_SAMPLES`):

```json
{"mp3": "/path/to/track.mp3", "wav": "/path/to/track.wav", "flac": "/path/to/track.flac", "nostart": "/path/to/track-without-START.mp3"}
```

Each sample must already be analysed by PhraseCraft and by Serato. Without samples those tests are skipped.
`python phrasecraft/tests/test_phrasecraft.py rapide` skips the slow ones.
