# Changelog

All notable changes to PhraseCraft. Versions follow [Semantic Versioning](https://semver.org/).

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
