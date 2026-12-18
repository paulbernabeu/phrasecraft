# Changelog

All notable changes to PhraseCraft. Versions follow [Semantic Versioning](https://semver.org/).

## 0.5.2 — December 2026

- **Tracks without any cue.** Serato 5 does not create its cue tag for a FLAC that never had a cue, even after
  loading it on a deck, so PhraseCraft could not suggest anything ("load it once in Serato"). PhraseCraft now creates
  that tag itself, identical to Serato's, in the room Serato keeps in the file: same file size, audio untouched,
  undoable. Suggested cues, START and countdown work as for any other track.
- **Tracks not analysed in Serato yet** (no beatgrid): a banner at the top of the list says how many and how to fix it
  (**Analyze Files** in Serato), the list shows *to analyse in Serato*, the preview shows *Grid: missing*, and these
  tracks are left out of writing. The banner turns green when the grids arrive. Before, the preview showed a
  technical error and the write said the grid did not follow the music.

## 0.5.1 — December 2026

- **Existing cues: keep or replace.** New choice in the write window and in ⚙︎ Settings. *Keep my cues* (default)
  never touches a cue you placed, named or not, nor cues from other tools, and writes on free pads only.
  *Replace everything* replaces all cues except START and the countdown. Unnamed cues are no longer replaced by default.
- The preview has the same *Keep my cues / Replace everything* switch and shows what would really be written; when
  all pads are taken by your cues it says so instead of "up to date".
- No more rules tied to one specific tool's cue names: every cue is treated the same way.
- **No Serato library found**: the crate panel says so, with the steps (install Serato DJ Pro, open it once) and a
  button to pick a moved `_Serato_` folder in the Finder (also in ⚙︎ Settings).
- **Library without crates**: the crate panel explains that PhraseCraft works on crates and how to create one.

## 0.5.0 — first public release (December 2026)

- Analyses the structure of each track (Demucs separation + All-In-One) on Apple silicon, ~30 s per track, offline.
- Writes into Serato's tags: START and 16 / 8 / 4 BARS countdown, exits after the START (chorus, break,
  instrumental, bridge, solo, outro), full structure for tracks without a START. Every cue quantised on the Serato grid.
- START detector proposing three candidates, learning from the STARTs you confirm; automatic `START ?` when confident.
- Beatgrid check and realignment (shifted downbeat, wrong BPM), Lucid tempo maps left intact.
- MP3, FLAC, WAV and AIFF; other formats listed as not supported and never touched.
- Byte-exact backups and undo, per track or per batch; every write verified.
- *PhraseCraft* crates in Serato for the tracks that need a look.
- English, French and Spanish interface; cue names per language or your own.
- Start guide on first launch; illustrated DMG with the first-launch steps for an unsigned app.
- Updates keep all user data (`~/Music/PhraseCraft/`).
