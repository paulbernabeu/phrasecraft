<p align="center"><img src="docs/img/phrasecraft-icon.png" width="128" alt="PhraseCraft icon"></p>

<h1 align="center">PhraseCraft</h1>

<p align="center"><b>Phrase-aware cue points for Serato DJ. Analysed on your Mac, 100&nbsp;% offline.</b></p>

<p align="center"><a href="https://paulbernabeu.github.io/phrasecraft/"><b>🌐 paulbernabeu.github.io/phrasecraft</b></a></p>

<p align="center">
  <a href="https://github.com/paulbernabeu/phrasecraft/releases/latest"><img alt="Download" src="https://img.shields.io/github/v/release/paulbernabeu/phrasecraft?label=download&color=d22f8a"></a>
  <img alt="macOS 14+ on Apple silicon" src="https://img.shields.io/badge/macOS%2014%2B-Apple%20silicon-111">
  <img alt="Serato DJ Pro / Lite" src="https://img.shields.io/badge/Serato-DJ%20Pro%20%2F%20Lite-111">
  <a href="LICENSE"><img alt="License GPL-3.0" src="https://img.shields.io/badge/license-GPL--3.0-111"></a>
</p>

<p align="center"><img src="docs/img/phrasecraft-demo.gif" width="720" alt="PhraseCraft in 10 seconds: analysing a crate and writing phrase-aware cues into Serato"></p>

PhraseCraft listens to the tracks in your Serato crates, finds their structure (intro, verses, choruses, breaks,
instrumentals, outro) and writes ready-to-mix cue points straight into Serato:

- **START** and a **16 / 8 / 4 BARS** countdown: where to launch the track, counted in bars.
- **Exits** in magenta (`CHOR 8`, `BRK 16`, `INST 8`, `OUT 8`…): the right places to bring in the next track,
  never in the middle of a verse.
- **Full structure** (`INTRO`, `VERS 8`, `CHOR 16`…) for tracks without a START.
- **Beatgrid check**: flags grids whose downbeat or BPM is off, and fixes the simple cases.

Every cue lands exactly on a beat of your Serato grid. Your own cues are kept unless you choose to replace them. Every write is
backed up and **can be undone byte for byte**. Nothing is uploaded: the models run on your Mac.

<p align="center"><img src="docs/img/screenshot-exits.png" width="900" alt="PhraseCraft: a track with its START, 16/8/4 BARS countdown and exit cues"></p>

## Download

**[⬇ Download the latest PhraseCraft-x.y.z.dmg](https://github.com/paulbernabeu/phrasecraft/releases/latest)**
(Assets section of the release).

Requirements:

| | |
|---|---|
| Mac | **Apple silicon** (M1, M2, M3, M4…), macOS 14 Sonoma or later. No Intel, Windows or Linux version. |
| DJ software | **Serato DJ Pro or Serato DJ Lite**, with your tracks already analysed by Serato. |
| Formats | **MP3, FLAC, WAV, AIFF.** Other files (M4A/AAC, ALAC, OGG…) are listed but never touched. |
| Disk | About 1 GB for the app (analysis engine and models included, nothing else to download). |

## Install (3 steps, once)

<img src="docs/img/dmg-window.png" width="520" align="right" alt="The PhraseCraft DMG window: drag to Applications, then the 3 first-launch steps">

1. Open the DMG and **drag PhraseCraft to Applications**.
2. Open PhraseCraft. PhraseCraft is free and not signed with a paid Apple developer account, so macOS shows
   *"PhraseCraft" Not Opened*. Click **Done**.
3. Open **System Settings › Privacy & Security**, scroll down to *"PhraseCraft" was blocked…*, click
   **Open Anyway** and enter your password.

From then on PhraseCraft opens like any other app. These steps are also drawn in the DMG window, with a
French / English / Spanish note next to the app.

<br clear="right">

## Update

Download the new DMG and drag PhraseCraft to Applications again (**Replace**). That's all.

Your work is not inside the app: analyses, settings, cue names, the START detector it learned from you and all
backups live in `~/Music/PhraseCraft/`, which an update never touches. The new version picks everything up where you
left it.

## How it works

<img src="docs/img/guide-cue-names.png" width="420" align="right" alt="Start guide: choose your cue names">

On first launch a short start guide (6 screens) sets the language, explains what PhraseCraft does, lets you choose
your cue names and the few settings that matter. Then:

1. **Pick crates.** PhraseCraft shows your Serato crates and smart crates, in Serato's order. Tick some, load them.
   New tracks are added in Serato, never in PhraseCraft.
2. **Analyse.** About **30 seconds per track** on an M2. The Mac works hard meanwhile: not during a gig.
   If the app or the Mac stops, the queue resumes at next launch.
3. **Check.** Click a track: the waveform shows its sections, the cues in Serato now (top) and the proposed ones
   (bottom). Click to listen, refuse a cue with ×, pick one of three START candidates or place your own.
4. **Write to Serato** (Serato must be closed). Each file is patched in place and re-read to check it.
   Open Serato: the cues are there.

<br clear="right">

Undo is always one click away: **Earlier cues…** on one track, or **Undo a write…** for a whole batch.
A *PhraseCraft* crate in Serato collects the tracks that need a look (grid to check, START to confirm…).

Full user guide: [docs/GUIDE.md](docs/GUIDE.md).

## What it does not do

Being clear about the limits, so nobody is surprised:

- **Serato only.** Not rekordbox, Traktor, Engine DJ or djay.
- **Files on your Mac only.** Streaming tracks (Beatport, Tidal, SoundCloud…) are not files PhraseCraft can write to.
- **Tracks Serato has analysed.** Cues are placed on Serato's beatgrid. Tracks not analysed in Serato yet are flagged
  at the top of the list: select their crate in Serato and click **Analyze Files**. Tracks without any cue are fine:
  PhraseCraft creates Serato's cue tag itself, without changing the file size or the audio.
- **Serato must be closed to write.** Analysing works while Serato is open.
- **The analysis is good, not perfect.** Check the tracks you play: it takes a few seconds per track with the
  keyboard shortcuts, and anything can be undone.

## Privacy

PhraseCraft has no account, no analytics and makes no network connection: the analysis models ship inside the app.
It reads your Serato library, writes only to the tracks you choose, and keeps its own data in `~/Music/PhraseCraft/`.

## FAQ

**Will it mess up my library?** Before each write PhraseCraft saves the original bytes it is about to change. Every
patch is checked (same file size, cues read back). Undo restores the exact previous bytes; a file changed in Serato
since then is left alone.

**What happens to my own cues?** You choose, at each write or in ⚙︎ Settings. **Keep my cues** (default): every cue
you placed, named or not, and cues from other tools stay where they are; PhraseCraft only writes on free pads and
updates its own earlier cues. **Replace everything**: all cues are replaced except your START and countdown.

**Can I rename the cues?** Yes. Preset names in English, French and Spanish, or your own (6 characters max), in
the start guide or ⚙︎ Settings. START and `N BARS` never change.

**Why only Apple silicon?** The analysis (source separation + structure model) runs on the Apple GPU (Core ML
and Metal). On an M2 it takes about 30 s per track; elsewhere it would be several times slower.

**Does it need the internet?** No, never.

## Feedback

PhraseCraft is a one-person project made by a DJ, and your feedback shapes what comes next.

- 🐞 **[Report a bug](https://github.com/paulbernabeu/phrasecraft/issues/new?template=bug_report.yml)**: something
  does not work as expected.
- 💡 **[Suggest an idea](https://github.com/paulbernabeu/phrasecraft/issues/new?template=feature_request.yml)**: a cue,
  a genre, a workflow you miss.
- ⭐ **Like it?** A star on this page helps other DJs find PhraseCraft.

## Build from source

```sh
git clone https://github.com/paulbernabeu/phrasecraft && cd phrasecraft
phrasecraft/setup.sh                       # Python 3.11 + PyTorch + allin1 + Demucs in phrasecraft/.venv (Xcode CLT required)
phrasecraft/app/build_app.sh --dmg         # Rust + npm required: tests, PhraseCraft.app, then dist/PhraseCraft-x.y.z.dmg
```

`phrasecraft/app/build_app.sh` runs the tests first (on copies, never on your library), builds the Tauri shell,
embeds a standalone Python with the engine and model weights, installs the app in /Applications and, with `--dmg`,
makes the DMG. Architecture and the Serato tag formats: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```
phrasecraft/        engine (Python): analysis, START detector, exits, structure, safe tag writing
  app/              server.py (local API) · worker.py (analysis) · engine.py · ui/ (HTML/CSS/JS) · tauri/ (Rust shell)
  tests/            test_phrasecraft.py
base/tags.py        Serato tag reader (Markers2, BeatGrid, crates)
```

## Credits

PhraseCraft stands on the work of others:

- [All-In-One](https://github.com/mir-aidj/all-in-one) by Taejun Kim and Juhan Nam: beats, downbeats and sections.
- [Demucs](https://github.com/adefossez/demucs) by Alexandre Défossez (Meta AI): drums / bass / vocals / other separation.
- [PyTorch](https://pytorch.org/), [Tauri](https://tauri.app/), [madmom](https://github.com/CPJKU/madmom),
  [NATTEN](https://github.com/SHI-Labs/NATTEN), [scikit-learn](https://scikit-learn.org/) and more:
  [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

## License

PhraseCraft is free software under the [GNU General Public License v3.0](LICENSE).

PhraseCraft is an independent project, not affiliated with or endorsed by Serato. Serato, Serato DJ Pro and Serato DJ
Lite are trademarks of Serato Limited.
