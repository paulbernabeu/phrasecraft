# Changelog

All notable changes to PhraseCraft. Versions follow [Semantic Versioning](https://semver.org/).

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
