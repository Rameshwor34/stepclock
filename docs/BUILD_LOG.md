# Build log

One entry for each step: what it is, why it is needed, how it works. Read them in order.
Newer steps are at the bottom.

## 1. The project folder and its rules

**What.** The folder structure, the list of packages, and two safety rules: what git must ignore, and a hook that keeps other names out of the commits.

**Why.** Video shows real people, and model weights are 5 GB. Neither belongs in a public repository, where a file stays in the history even after you delete it. It is much easier to block this on day one than to clean it up later.

**How it works.** `.gitignore` names the folders and file types that git should not see. `hooks/commit-msg` is a small shell script. Git runs it on every commit message and stops the commit if it finds a co-author line.

**Word to know: package.** A folder with an `__init__.py`, so that Python code elsewhere can write `from stepclock.sheet import load`.

## 2. The step sheet

**What.** A short text file for each job. It lists the steps and says what you *see* when each one ends. `stepclock/sheet.py` reads it and refuses a bad one.

**Why.** Two people only time a step the same way if they agree on its end. "Starts to fold" is a feeling. "Hand lets go of the shirt" is an event. The model can never be sharper than this definition.

**How it works.** The file is YAML, a format that people can write by hand. The loader checks that steps are numbered 1, 2, 3, that each has a visible end, and that there is a version number. When the definition changes, the version changes, so old and new labels never get mixed.

**Word to know: validation.** Checking input at the door, so the rest of the program can trust it.
