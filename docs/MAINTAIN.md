# If somebody else has to take over

One person builds Stepclock. This page is for the day on which another one has to repair or release it. It needs no secret and no paid service.

## What you need

- The repository. It holds the program, its tests, the website, the installer and every document. Nothing that it needs to build lies elsewhere.
- Python 3.13, Node 22, ffmpeg and git. Windows for the installer.
- Rights on the GitHub repository to publish a release. Without them, a fork builds the same files.

The licence stays as it is. Whoever takes over may use and change the code for noncommercial purposes. For anything else, ask the author or whoever holds the rights then.

## Build and test

```
python -m venv .venv
pip install --no-deps --require-hashes -r requirements.lock
pip install --no-deps -e .
pytest -q
npm ci --prefix tests/page
node --test tests/test_labels.mjs tests/test_sender.mjs tests/page/*.test.mjs
```

[CONTRIBUTING.md](../CONTRIBUTING.md) lists every check. All of them have to pass, and none needs a graphics card or the large video model.

## Where to look

1. [ARCHITECTURE.md](ARCHITECTURE.md): what each part does, the tables and the reasons.
2. [BUILD_LOG.md](BUILD_LOG.md): how it came to be, in order.
3. `stepclock/app/work.py` ties the parts together. `stepclock/app/db.py` is the only place that writes the study.

## Repair something

1. Write a test that fails.
2. Repair it, and run all checks.
3. A change in the layout of the study needs a new step in `schema.py` and one more example in `tests/studies`. Never change an old step: studies out there depend on it.
4. Write a line in the [changelog](../CHANGELOG.md).

## Release

[Versions](../CONTRIBUTING.md#versions) has the four commands. GitHub builds the files and keeps them as a draft. Install the draft once on a clean Windows account before you publish it.

## Every few months

| What | How |
|---|---|
| Weaknesses in packages | The weekly job `audit` turns red. Raise the version in `constraints.txt`, run `python scripts/lock.py`, test |
| Newer actions on GitHub | Dependabot opens a pull request. `python scripts/pin_actions.py` writes the commit numbers |
| A new Python | Add it to `tests.yml`. If all tests pass, raise the range in `pyproject.toml` |
| Meta moves the video model | The addresses are in `features/extract.py`, the checksums in `features/weights.py` |
| The rules on data protection | Read the table in [WORKERS.md](WORKERS.md) again and change its date |

## What users keep if nobody goes on

The installed program works without internet and without the author. It asks no server for permission. `stepclock tables` writes every study as CSV.
