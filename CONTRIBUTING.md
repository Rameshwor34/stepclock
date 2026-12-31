# Contributing

Bug reports and questions are welcome: please [open an issue](https://github.com/Rameshwor34/stepclock/issues). Say what you did, what you saw, and what `stepclock doctor` prints. Never attach video of people, labels of a real study, or names.

Code from others is not accepted at the moment. The project is under the [PolyForm Noncommercial License](LICENSE.md) and is also meant to be sold, and there is no agreement yet that settles the rights to code from others. Please open an issue instead.

## How this repository works

1. Every change comes with a test that failed before it.
2. These six checks must pass. GitHub runs them on Linux, and the tests on Windows and in Docker too.

   ```
   pip install -r requirements.txt -c constraints.txt
   pip install --no-deps -e .
   ruff check .
   mypy
   pytest -q --cov --cov-fail-under=85
   npm ci --prefix tests/page
   node --test tests/test_labels.mjs tests/test_sender.mjs tests/page/*.test.mjs
   ```

3. Nobody changes a test limit, a factory split or an exam result to make a number look better. The limits of the exam are in `stepclock/exam.py` and in the [roadmap](docs/ROADMAP.md).
4. Every step gets a short entry in the [build log](docs/BUILD_LOG.md), and every visible change a line in the [changelog](CHANGELOG.md).

## Versions

`stepclock/__init__.py` holds the version. The second number goes up when something new comes in or when a result would come out differently. The third goes up for repairs. A released version has a tag such as `v0.2.0`.
