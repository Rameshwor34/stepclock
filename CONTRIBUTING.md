# Contributing

Bug reports and questions are welcome: please [open an issue](https://github.com/Rameshwor34/stepclock/issues). Say what you did, what you saw, and what `stepclock doctor` prints. Never attach video of people, labels of a real study, or names.

Code from others is not accepted at the moment. The project is under the [PolyForm Noncommercial License](LICENSE.md) and is also meant to be sold, and there is no agreement yet that settles the rights to code from others. Please open an issue instead.

## How this repository works

1. Every change comes with a test that failed before it.
2. These checks must pass. GitHub runs them on Linux with three versions of Python, and the tests on Windows, on a Mac and in Docker too. axe looks at the page for faults that shut out people with a screen reader, and a job once a month puts mistakes into the program to see whether the tests notice (`scripts/mutate.py`).

   ```
   pip install --no-deps --require-hashes -r requirements.lock
   pip install --no-deps -e .
   ruff check .
   mypy
   pytest -q --cov --cov-fail-under=85
   npm ci --prefix tests/page
   node --test tests/test_labels.mjs tests/test_sender.mjs tests/page/*.test.mjs
   node tests/page/node_modules/eslint/bin/eslint.js .
   ```

   Every package comes with a checksum from `requirements.lock`. After a change in `requirements.txt` or `constraints.txt`, run `python scripts/lock.py`.

3. Nobody changes a test limit, a factory split or an exam result to make a number look better. The limits of the exam are in `stepclock/exam.py` and in the [roadmap](docs/ROADMAP.md).
4. Every step gets a short entry in the [build log](docs/BUILD_LOG.md), and every visible change a line in the [changelog](CHANGELOG.md).

## Languages

A machine wrote the translations. If one is your first language and you know the words of a factory, please open an issue with the sentence that sounds wrong and a better one.

- `python scripts/words.py` lists what is missing in each language. A new text on the page or in a message fails a test until it is in the files. `--write` puts it there, empty.
- `python scripts/words.py --sheet de check.xlsx` makes a file for the native speaker: each text with its place, what a short one means, and room for a better one. `--read de "Name" check.xlsx` takes it back. A new short text needs a line in `scripts/notes.json` when it could mean two things.
- Without that file, after a native speaker has read the texts: `python scripts/words.py --check de "Name"`. Only then does the note in the program go away. Put in the name only if that person agrees, because it is public.
- For a new language, copy a file in `stepclock/languages` and translate it. The tests check the gaps for numbers, the names of the Excel sheets and the letters of the PDF.
- Use the words of work study, not of a dictionary. German for standard time is Vorgabezeit, and for rating Leistungsgrad.

## Versions

`stepclock/__init__.py` holds the version. The second number goes up when something new comes in or when a result would come out differently. The third goes up for repairs. A released version has a tag such as `v0.2.0`, and any other build names its commit.

To release: write the day into the changelog, commit, then `git tag v0.2.0` and `git push origin v0.2.0`. GitHub builds the installers, the checksums, the list of parts and a signed record of their origin, and keeps them as a draft. Look at the draft, install it once, and press **Publish release**.
