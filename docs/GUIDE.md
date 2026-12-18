# PhraseCraft user guide

## 0. First launch: the start guide

The first time PhraseCraft opens, a 6-screen guide walks you through it (Back / Next, **Skip** at any time):

1. **Language** of the app: English, French or Spanish (your Mac's language is preselected, English for any other language; the guide switches at once).
2. **What PhraseCraft does**: START, countdown, magenta exits, structure, drawn on a waveform.
3. **Before you start**: formats (MP3 / FLAC / WAV / AIFF), Serato closed to write, ~30 s per track, nothing leaves
   the Mac, the Serato library found.
4. **Cue names**: a preset per language or your own names, with a live preview on pads.
5. **Three basic settings**: first exit after N bars, last exit before N minutes (live timeline), automatic START.
6. **How it works**: load a crate, analyse, check, write. Everything can be undone.

It is shown once. If you quit halfway, it comes back at the next launch. Everything can be changed later in ⚙︎ Settings.

<p align="center"><img src="img/guide-what-it-does.png" width="460" alt="Start guide, screen 2"></p>

## 1. Choose tracks

PhraseCraft works on your Serato library: add new tracks **in Serato** (to a crate), then they show up in PhraseCraft.

- **Crates** (left column, same order as Serato, smart crates marked ◎): tick, then **Load ticked crates**.
  The field at the top filters the column.
- **Not analysed**: tracks never analysed, from the crates chosen in ⚙︎ Settings (all crates if none is chosen).
- **Not analysed in Serato yet** (no Serato beatgrid): a banner at the top of the list counts them and **Show these
  tracks** lists them. In Serato, select the crate, click **Analyze Files**, then close Serato: PhraseCraft picks them
  up on its own. You can run the PhraseCraft analysis meanwhile.

List filters: All · To analyse · Analysed · To write · START to confirm · Errors. Next to them, the
**Writing** menu (all · exits · structure · BARS without START) shows one kind of writing and works with the filters
(e.g. *Analysed* + *Writing: structure*). Click the **What will be written** header to sort by kind (▲, ▼, off).
A track you change in the app (START chosen, cues written…) stays in a filtered list, dimmed, until you change the
filter or click the active filter again.
Search: *Search for a track* (⌘F), by title or crate, all words; Enter opens the preview, Esc clears.
Nothing ticked = the buttons act on the whole list.

**Formats**: MP3, FLAC, WAV and AIFF. Any other file (M4A, OGG…) stays in the list as *M4A: not supported* and is
never analysed or changed (the counter at the top shows how many).

## 2. Analyse

**Analyse (n)** → a progress bar per track (decoding → separation → structure → energy), time left, **Stop**.
**About 30 s per track** on an M2, with the GPU and CPU at full speed: **not during a gig**. The Mac does not go to
sleep while analysing (on power). If the app is closed or the Mac restarts, PhraseCraft offers to **resume** next time.

## 3. Check (preview)

<p align="center"><img src="img/screenshot-preview.png" width="900" alt="Preview of a track: sections, current and suggested cues"></p>

Click a track: the waveform is coloured by section (Intro/Outro blue, Verse teal, Chorus purple, Bridge orange,
Instrumental green, Solo yellow, Break grey). **Current** cues (in Serato now) are on top, **suggested** cues below.
Click the waveform or a cue to listen. Sections follow the Serato grid and the cues (a `BRK` exit opens a Break…).
**Reanalyse** runs the analysis again (tick several analysed tracks → *Reanalyse (n)*).

- **Suggested START** (track without a START): three candidates with their probability and countdown; click one to
  choose it and listen; **No START** keeps the full structure instead. "detector sure" means the first choice is very
  likely right.
- **Place the START…** (or **⌥ Option-click** on the waveform) when no candidate fits: the START snaps to the nearest
  bar line of the Serato grid; countdown and exits follow.
- **Move the START…** (track that already has one): same, snapped to a bar line, never between two. The write
  summary mentions it before you confirm.
- **Confirm this START** (or key **V**) for a START placed automatically (`START ?`): it becomes `START`.
- **Grid**: ✓ good · ⚠ shifted (**Realign the grid**) · ⚠ wrong BPM (realigned with the measured BPM) ·
  ? the downbeat may be 2 beats off (check by ear) · ✗ redo it or rerun the analysis in Serato ·
  missing: analyse the track in Serato.
- **Everything is quantised**: each cue lands exactly on a beat of the Serato grid (like Quantize).
- **Choose what is written**: **×** on a suggested cue refuses it (crossed out, never written, and remembered for
  later writes, even batch ones). **+** brings it back. On the right: what really changes ("2 new, 1 replaced" or
  "already up to date").
- **Zoom**: mouse wheel or pinch around the pointer, horizontal scroll to move, double-click to see the whole track.
  Bar numbers (Serato's) appear when zoomed in.

### Keyboard shortcuts (check a big batch fast)

| Key | Action |
|---|---|
| ↑ ↓ (or K J) | previous / next track |
| 1 2 3 | choose START candidate n (and listen) |
| 0 (or S) | keep the structure (no START) |
| Space | play / pause |
| Enter | listen from 4 s before the START |
| M | metronome on the Serato grid (high click on each downbeat) |
| X | tick / untick |
| ⌥ Option-click on the waveform | place the START on that bar |
| Esc | cancel *Place the START…* |

### Right-click on a track

Preview / listen · Analyse or Reanalyse · Write to Serato · Confirm the START · Show in Finder · Tick / untick ·
Clear all cues of this track… (asks first, can be undone). If the track is ticked, the action applies to every
ticked track.

## 4. Write to Serato

**Close Serato first.** **Write to Serato (n)** shows a summary, then writes and checks each file. A progress window
follows the steps (grids → preparation → writing → crates) with the time left; for ~2,000 tracks count a few
minutes. Do not quit PhraseCraft meanwhile. At the end, tracks left untouched are grouped by reason.

**Existing cues** (in the write window, default in ⚙︎ Settings): **Keep my cues** keeps every cue already on the
pads, named or not, and writes on the free pads only (PhraseCraft's own earlier cues are updated); **Replace
everything** replaces all cues except START and the countdown.

Options: realign off-beat grids first; automatic `START ?` (orange) when the detector is confident (never on tracks
with your own named cues). Confirm it in the preview (key **V**): the detector learns from your choices.

**After a session in Serato** (grid redone, cues moved): when PhraseCraft starts, or as soon as Serato closes, the
tracks of the PhraseCraft crates that changed are checked again (greyed out with a progress bar meanwhile; a message then says how many
were fixed). Tracks whose grid is now good but that have no cues yet are offered: **Write now** or
**Show the list**.

## 4b. The "PhraseCraft" crates in Serato

At the top of Serato's crate list: **PhraseCraft** › *Auto START to check*, *Grid to check* (redo the grid in
Serato), *No exit found* (place exits by hand), *START off the beat*, *Cues to realign*, *Analysis failed*. Each
sub-crate empties itself once the track is fixed. In the preview of a flagged track: why it is there, how to fix it,
and a button to keep it as it is (you have the last word). Updated only while Serato is closed; option in ⚙︎.

## 5. Undo

- **One track**: **Earlier cues…** in the preview (or right-click) lists PhraseCraft's writes on that track and what
  they changed; it goes back to the state before, other tracks do not move.
- **Right after a write**: the result window has an undo button.
- **Undo a write…**: choose a backup (cues or grid), then **Undo all** or **Choose tracks…** → the files return
  exactly to their previous bytes. A file changed in Serato since then is left as it is.

Backups: `~/Music/PhraseCraft/Sauvegardes/`.

## 6. Settings (⚙︎)

- **Language**: English, French or Spanish, for the app, its messages and the PhraseCraft crates in Serato.
- **Cue names**: a preset per language (EN `INTRO VERS CHOR BRDG BRK INST SOLO OUT`, FR `INTRO COUP REF PONT BRK INS
  SOLO FIN`, ES `INTRO ESTR CORO PUEN BRK INST SOLO FIN`), each name editable (6 characters max). START and
  `N BARS` never change. Cues written earlier under other names are still recognised and replaced at the next write.
- **Serato library** (found automatically; choose one if there are several) and folders (data, backups, logs) with
  an *Open* button; free disk space.
- **Crates for "Not analysed"**.
- **Exit window** (default: from START + 16 bars to START + 5 min); **Complete the countdown** (tracks with a START:
  adds the missing 16/8/4 BARS that fit).
- **Automatic START**: only when very confident (≈ 1 track in 4, right 9 times out of 10), more often (≈ 1 in 2,
  right 8 times out of 10) or never. The figures come from the detector's measurements.
- **Learning**: accuracy of the START detector and its trend, STARTs confirmed since the last training (automatic
  retraining every 25, ~30 s, kept only if it does better), pending `START ?`; retrain now or go back to the
  previous detector.

## Where your data lives

`~/Music/PhraseCraft/` (created at first launch, next to `_Serato_`). Folder names are in French:

| Folder | Content |
|---|---|
| `Analyses/` | analysis results, one file per track (keep them when you move to another Mac) |
| `Formes d'onde/` | preview cache |
| `Modèles/` | the START detector trained on your STARTs |
| `Sauvegardes/` | original bytes before each write → *Undo a write…* |
| `Journaux/` | technical logs |
| `reglages.json`, `file-attente.json` | settings, pending analyses |

Updating the app never touches this folder.
