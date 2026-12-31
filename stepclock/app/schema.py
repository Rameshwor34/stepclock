"""The tables of a study, and the steps from an older layout to the newest one.

`PRAGMA user_version` in the file says which layout it has. FIRST is layout 1, and files from
before the layouts had numbers say 0 and get the same treatment. Each later layout is a list of
statements in STEPS. Never change a step that was published: add a new one. tests/studies holds a
study from each older version, and a test opens them all.
"""
FIRST = """
CREATE TABLE IF NOT EXISTS video (
  id INTEGER PRIMARY KEY, path TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE, fps REAL, seconds REAL,
  camera TEXT CHECK (camera IN ('head', 'fixed')), factory TEXT NOT NULL, worker TEXT NOT NULL,
  consent TEXT NOT NULL, delete_after TEXT, added TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS job (
  id TEXT NOT NULL, version INTEGER NOT NULL, sheet TEXT NOT NULL, made TEXT NOT NULL,
  approved_by TEXT, PRIMARY KEY (id, version));
CREATE TABLE IF NOT EXISTS repeat (
  id INTEGER PRIMARY KEY, video INTEGER NOT NULL REFERENCES video ON DELETE CASCADE,
  job TEXT NOT NULL, version INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('normal', 'odd', 'unfinished')), reason TEXT,
  split TEXT NOT NULL CHECK (split IN ('learn', 'tune', 'exam', 'work')),
  round INTEGER NOT NULL DEFAULT 1, source TEXT NOT NULL CHECK (source IN ('person', 'model')),
  approved INTEGER NOT NULL, made TEXT NOT NULL,
  FOREIGN KEY (job, version) REFERENCES job);
CREATE TABLE IF NOT EXISTS edge (          -- step 0 is the start of the repeat
  id INTEGER PRIMARY KEY, repeat INTEGER NOT NULL REFERENCES repeat ON DELETE CASCADE,
  step INTEGER NOT NULL, seconds REAL NOT NULL, doubt REAL,
  source TEXT NOT NULL CHECK (source IN ('person', 'model')), who TEXT, run INTEGER,
  made TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS factory_exam (
  factory TEXT PRIMARY KEY, git TEXT NOT NULL, made TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dismissed (
  original INTEGER PRIMARY KEY REFERENCES repeat(id) ON DELETE CASCADE,
  who TEXT NOT NULL, at_seconds REAL, made TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS run (
  id INTEGER PRIMARY KEY, job TEXT NOT NULL, version INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('model', 'exam')), labels TEXT NOT NULL,
  scores TEXT NOT NULL, git TEXT, file TEXT, made TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS practice (      -- rating and allowance, as a person entered them
  id INTEGER PRIMARY KEY, job TEXT NOT NULL, version INTEGER NOT NULL, entered TEXT NOT NULL,
  who TEXT NOT NULL, made TEXT NOT NULL, FOREIGN KEY (job, version) REFERENCES job);
CREATE TRIGGER IF NOT EXISTS practice_is_never_overwritten BEFORE UPDATE ON practice
  BEGIN SELECT RAISE(ABORT, 'add a change as a new row'); END;
CREATE TRIGGER IF NOT EXISTS edge_is_never_overwritten BEFORE UPDATE ON edge
  BEGIN SELECT RAISE(ABORT, 'add a correction as a new row'); END;
CREATE INDEX IF NOT EXISTS repeat_of_job ON repeat (job, version, video);
CREATE INDEX IF NOT EXISTS edge_of_repeat ON edge (repeat, step, id);
CREATE VIEW IF NOT EXISTS edge_now AS      -- the newest value of each edge
  SELECT * FROM edge WHERE id IN (SELECT max(id) FROM edge GROUP BY repeat, step);
"""

STEPS: dict[int, list[str]] = {2: [
    # What people say about a video, such as the ground for filming, and what the program found.
    "ALTER TABLE video ADD COLUMN facts TEXT NOT NULL DEFAULT '{}'",
    # The step that may have been skipped. Before, it stood in the reason as an English sentence.
    "ALTER TABLE repeat ADD COLUMN asks INTEGER",
    "UPDATE repeat SET asks = CAST(substr(reason, 16) AS INTEGER), reason = NULL "
    "WHERE reason LIKE 'Check for step %: %'",
    "ALTER TABLE repeat ADD COLUMN note TEXT",
    "ALTER TABLE repeat ADD COLUMN removed TEXT",       # when. The labels stay in the file
    "ALTER TABLE job ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0",
    # The account of the computer beside the initials. A record, and not a signature.
    "ALTER TABLE edge ADD COLUMN account TEXT",
    "ALTER TABLE practice ADD COLUMN account TEXT",
    # who is empty where an approval ended, and why says what ended it.
    """CREATE TABLE approval (
      id INTEGER PRIMARY KEY, job TEXT NOT NULL, version INTEGER NOT NULL, who TEXT, account TEXT,
      why TEXT, numbers TEXT, made TEXT NOT NULL, FOREIGN KEY (job, version) REFERENCES job)""",
    "INSERT INTO approval (job, version, who, made) "
    "SELECT id, version, approved_by, '' FROM job WHERE approved_by IS NOT NULL",
    """CREATE TRIGGER approval_is_never_overwritten BEFORE UPDATE ON approval
      BEGIN SELECT RAISE(ABORT, 'add a new row'); END""",
    # Every other decision: accepted, removed, a corrected consent number, a deleted video.
    """CREATE TABLE log (
      id INTEGER PRIMARY KEY, what TEXT NOT NULL, item TEXT, old TEXT, new TEXT, who TEXT,
      account TEXT, made TEXT NOT NULL)""",
    "CREATE INDEX log_of_item ON log (what, item)",
    """CREATE TRIGGER log_is_never_overwritten BEFORE UPDATE ON log
      BEGIN SELECT RAISE(ABORT, 'add a new row'); END""",
    "CREATE TABLE setting (name TEXT PRIMARY KEY, value TEXT NOT NULL)",
    # Which videos show a job, as a person said.
    """CREATE TABLE shows (
      video INTEGER NOT NULL REFERENCES video ON DELETE CASCADE, job TEXT NOT NULL,
      yes INTEGER NOT NULL, PRIMARY KEY (video, job))""",
    # The highest number that was ever given out, so that none is used twice.
    "CREATE TABLE number (name TEXT PRIMARY KEY, last INTEGER NOT NULL)",
    """INSERT INTO number SELECT 'video', max(n) FROM (SELECT 0 AS n UNION ALL
      SELECT id FROM video UNION ALL SELECT CAST(j.value AS INTEGER) FROM run,
      json_each(run.scores, '$.videos') j)""",
    """INSERT INTO number SELECT 'repeat', max(n) FROM (SELECT 0 AS n UNION ALL
      SELECT id FROM repeat UNION ALL SELECT CAST(j.value AS INTEGER) FROM run,
      json_each(run.labels) j)""",
    """CREATE TRIGGER a_result_is_never_overwritten BEFORE UPDATE OF scores ON run
      WHEN old.scores <> '{}' BEGIN SELECT RAISE(ABORT, 'a result stays as it is'); END""",
    # Several jobs as one line, and times that somebody took with a stopwatch.
    """CREATE TABLE line (
      id INTEGER PRIMARY KEY, name TEXT NOT NULL, content TEXT NOT NULL, who TEXT NOT NULL,
      approved_by TEXT, made TEXT NOT NULL)""",
    """CREATE TABLE stopwatch (
      id INTEGER PRIMARY KEY, job TEXT NOT NULL, version INTEGER NOT NULL, name TEXT NOT NULL,
      times TEXT NOT NULL, who TEXT NOT NULL, made TEXT NOT NULL,
      FOREIGN KEY (job, version) REFERENCES job)""",
], 3: [
    # The first pieces after a change of the machine. They are slower and get a table of their own.
    "ALTER TABLE repeat ADD COLUMN setup INTEGER NOT NULL DEFAULT 0",
    # Seconds inside a repeat in which nobody worked, as [[from, to], ...].
    "ALTER TABLE repeat ADD COLUMN pauses TEXT",
    # What the times of a line were made of when somebody approved it.
    "ALTER TABLE line ADD COLUMN state TEXT",
], 4: [
    # How much better a repeat fitted without the step that `asks` names.
    "ALTER TABLE repeat ADD COLUMN gain REAL",
]}
NEWEST = max(STEPS)


def layout(db) -> int:
    return db.execute("PRAGMA user_version").fetchone()[0]


def is_empty(db) -> bool:
    return not db.execute("SELECT 1 FROM sqlite_master").fetchone()


def upgrade(db):
    """All steps or none. A second Stepclock that starts at the same moment waits, and then finds
    nothing left to do."""
    try:
        db.executescript("BEGIN IMMEDIATE;" + FIRST)
        for n in range(max(1, layout(db)) + 1, NEWEST + 1):
            for statement in STEPS[n]:
                db.execute(statement)
        db.execute(f"PRAGMA user_version = {NEWEST}")
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
