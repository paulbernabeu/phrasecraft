# Contributing

Thanks for your interest in PhraseCraft.

- **Bugs and ideas**: open an [issue](https://github.com/paulbernabeu/phrasecraft/issues). For a bug, say which
  version, your Mac (chip, macOS), the file format, and what you expected. The logs in `~/Music/PhraseCraft/Journaux/`
  help a lot; please do not attach audio files.
- **Code**: set up with `phrasecraft/setup.sh`, run the tests with
  `phrasecraft/.venv/bin/python phrasecraft/tests/test_phrasecraft.py` (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#tests)),
  then open a pull request. Keep changes small and focused.
- **Your Serato library is precious**: anything that writes to tags must back up the original bytes, keep the file
  size, and read the result back. Tests must only ever touch copies.
- **Translations**: the interface strings are in `phrasecraft/app/ui/i18n/` (French is the source language).

By contributing you agree that your contribution is released under the [GPL-3.0](LICENSE).
