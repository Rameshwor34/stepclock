BEGIN TRANSACTION;
CREATE TABLE approval (
      id INTEGER PRIMARY KEY, job TEXT NOT NULL, version INTEGER NOT NULL, who TEXT, account TEXT,
      why TEXT, numbers TEXT, made TEXT NOT NULL, FOREIGN KEY (job, version) REFERENCES job);
INSERT INTO "approval" VALUES(1,'fold_box',1,'QA',NULL,NULL,NULL,'');
CREATE TABLE dismissed (
  original INTEGER PRIMARY KEY REFERENCES repeat(id) ON DELETE CASCADE,
  who TEXT NOT NULL, at_seconds REAL, made TEXT NOT NULL);
CREATE TABLE edge (          -- step 0 is the start of the repeat
  id INTEGER PRIMARY KEY, repeat INTEGER NOT NULL REFERENCES repeat ON DELETE CASCADE,
  step INTEGER NOT NULL, seconds REAL NOT NULL, doubt REAL,
  source TEXT NOT NULL CHECK (source IN ('person', 'model')), who TEXT, run INTEGER,
  made TEXT NOT NULL, account TEXT);
INSERT INTO "edge" VALUES(1,1,0,1.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.962096+00:00',NULL);
INSERT INTO "edge" VALUES(2,1,1,4.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.962101+00:00',NULL);
INSERT INTO "edge" VALUES(3,1,2,6.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.962103+00:00',NULL);
INSERT INTO "edge" VALUES(4,1,3,9.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.962105+00:00',NULL);
INSERT INTO "edge" VALUES(5,2,0,11.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.962948+00:00',NULL);
INSERT INTO "edge" VALUES(6,2,1,14.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.962951+00:00',NULL);
INSERT INTO "edge" VALUES(7,2,2,16.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.962952+00:00',NULL);
INSERT INTO "edge" VALUES(8,2,3,19.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.962953+00:00',NULL);
INSERT INTO "edge" VALUES(9,3,0,21.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.963797+00:00',NULL);
INSERT INTO "edge" VALUES(10,3,1,24.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.963799+00:00',NULL);
INSERT INTO "edge" VALUES(11,3,2,26.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.963800+00:00',NULL);
INSERT INTO "edge" VALUES(12,3,3,29.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.963801+00:00',NULL);
INSERT INTO "edge" VALUES(13,4,0,31.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.964614+00:00',NULL);
INSERT INTO "edge" VALUES(14,4,1,34.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.964616+00:00',NULL);
INSERT INTO "edge" VALUES(15,4,2,36.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.964617+00:00',NULL);
INSERT INTO "edge" VALUES(16,4,3,39.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.964619+00:00',NULL);
INSERT INTO "edge" VALUES(17,5,0,41.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.965446+00:00',NULL);
INSERT INTO "edge" VALUES(18,5,1,44.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.965448+00:00',NULL);
INSERT INTO "edge" VALUES(19,5,2,46.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.965449+00:00',NULL);
INSERT INTO "edge" VALUES(20,5,3,49.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.965451+00:00',NULL);
INSERT INTO "edge" VALUES(21,6,0,51.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.966300+00:00',NULL);
INSERT INTO "edge" VALUES(22,6,1,54.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.966302+00:00',NULL);
INSERT INTO "edge" VALUES(23,6,2,56.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.966303+00:00',NULL);
INSERT INTO "edge" VALUES(24,6,3,59.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.966304+00:00',NULL);
INSERT INTO "edge" VALUES(25,7,0,70.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.967130+00:00',NULL);
INSERT INTO "edge" VALUES(26,7,1,75.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.967132+00:00',NULL);
INSERT INTO "edge" VALUES(27,8,0,5.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.967814+00:00',NULL);
INSERT INTO "edge" VALUES(28,8,1,8.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.967816+00:00',NULL);
INSERT INTO "edge" VALUES(29,8,3,12.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.967818+00:00',NULL);
INSERT INTO "edge" VALUES(30,9,0,90.0,NULL,'model',NULL,1,'2026-12-31T08:35:43.969154+00:00',NULL);
INSERT INTO "edge" VALUES(31,9,1,93.0,0.1,'model',NULL,1,'2026-12-31T08:35:43.969157+00:00',NULL);
INSERT INTO "edge" VALUES(32,9,2,95.0,0.4,'model',NULL,1,'2026-12-31T08:35:43.969158+00:00',NULL);
INSERT INTO "edge" VALUES(33,9,3,98.0,NULL,'model',NULL,1,'2026-12-31T08:35:43.969159+00:00',NULL);
INSERT INTO "edge" VALUES(34,1,1,4.25,NULL,'person','BB',NULL,'2026-12-31T08:35:43.970136+00:00',NULL);
CREATE TABLE factory_exam (
  factory TEXT PRIMARY KEY, git TEXT NOT NULL, made TEXT NOT NULL);
CREATE TABLE job (
  id TEXT NOT NULL, version INTEGER NOT NULL, sheet TEXT NOT NULL, made TEXT NOT NULL,
  approved_by TEXT, hidden INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (id, version));
INSERT INTO "job" VALUES('fold_box',1,'{"job": "fold_box", "version": 1, "repeat_starts": "The hand touches the next box", "steps": [{"id": 1, "name": "Fold", "ends": "The lid is down", "may_skip": false}, {"id": 2, "name": "Tape", "ends": "The hand leaves the tape", "may_skip": true}, {"id": 3, "name": "Put away", "ends": "The box touches the stack", "may_skip": false}], "odd_when": ["Dropped box"]}','2026-12-31T08:35:43.959877+00:00','QA',0);
CREATE TABLE line (
      id INTEGER PRIMARY KEY, name TEXT NOT NULL, content TEXT NOT NULL, who TEXT NOT NULL,
      approved_by TEXT, made TEXT NOT NULL, state TEXT);
INSERT INTO "line" VALUES(1,'L','{"stations": [{"jobs": [{"job": "fold_box"}]}]}','AA','QA','2026-12-31T08:35:43+00:00',NULL);
CREATE TABLE log (
      id INTEGER PRIMARY KEY, what TEXT NOT NULL, item TEXT, old TEXT, new TEXT, who TEXT,
      account TEXT, made TEXT NOT NULL);
CREATE TABLE number (name TEXT PRIMARY KEY, last INTEGER NOT NULL);
INSERT INTO "number" VALUES('video',2);
INSERT INTO "number" VALUES('repeat',9);
CREATE TABLE practice (      -- rating and allowance, as a person entered them
  id INTEGER PRIMARY KEY, job TEXT NOT NULL, version INTEGER NOT NULL, entered TEXT NOT NULL,
  who TEXT NOT NULL, made TEXT NOT NULL, account TEXT, FOREIGN KEY (job, version) REFERENCES job);
INSERT INTO "practice" VALUES(1,'fold_box',1,'{"steps": {"1": {"rating": 1.1, "allowance": 0.12}, "2": {"rating": 1.0, "allowance": 0.12}, "3": {"rating": 1.0, "allowance": 0.12}}, "pieces": 2, "facts": {"operation": "Folding"}}','QA','2026-12-31T08:35:43.972082+00:00',NULL);
CREATE TABLE repeat (
  id INTEGER PRIMARY KEY, video INTEGER NOT NULL REFERENCES video ON DELETE CASCADE,
  job TEXT NOT NULL, version INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('normal', 'odd', 'unfinished')), reason TEXT,
  split TEXT NOT NULL CHECK (split IN ('learn', 'tune', 'exam', 'work')),
  round INTEGER NOT NULL DEFAULT 1, source TEXT NOT NULL CHECK (source IN ('person', 'model')),
  approved INTEGER NOT NULL, made TEXT NOT NULL, asks INTEGER, note TEXT, removed TEXT, setup INTEGER NOT NULL DEFAULT 0, pauses TEXT,
  FOREIGN KEY (job, version) REFERENCES job);
INSERT INTO "repeat" VALUES(1,1,'fold_box',1,'normal',NULL,'learn',1,'person',1,'2026-12-31T08:35:43.961953+00:00',NULL,NULL,NULL,0,NULL);
INSERT INTO "repeat" VALUES(2,1,'fold_box',1,'normal',NULL,'learn',1,'person',1,'2026-12-31T08:35:43.962897+00:00',NULL,NULL,NULL,0,NULL);
INSERT INTO "repeat" VALUES(3,1,'fold_box',1,'normal',NULL,'learn',1,'person',1,'2026-12-31T08:35:43.963751+00:00',NULL,NULL,NULL,0,NULL);
INSERT INTO "repeat" VALUES(4,1,'fold_box',1,'normal',NULL,'learn',1,'person',1,'2026-12-31T08:35:43.964570+00:00',NULL,NULL,NULL,0,NULL);
INSERT INTO "repeat" VALUES(5,1,'fold_box',1,'normal',NULL,'learn',1,'person',1,'2026-12-31T08:35:43.965405+00:00',NULL,NULL,NULL,0,NULL);
INSERT INTO "repeat" VALUES(6,1,'fold_box',1,'normal',NULL,'learn',1,'person',1,'2026-12-31T08:35:43.966259+00:00',NULL,NULL,NULL,0,NULL);
INSERT INTO "repeat" VALUES(7,1,'fold_box',1,'odd','Dropped box','learn',1,'person',1,'2026-12-31T08:35:43.967080+00:00',NULL,NULL,NULL,0,NULL);
INSERT INTO "repeat" VALUES(8,2,'fold_box',1,'normal',NULL,'exam',1,'person',1,'2026-12-31T08:35:43.967776+00:00',NULL,NULL,NULL,0,NULL);
INSERT INTO "repeat" VALUES(9,1,'fold_box',1,'normal',NULL,'work',1,'model',0,'2026-12-31T08:35:43.969110+00:00',2,NULL,NULL,0,NULL);
CREATE TABLE run (
  id INTEGER PRIMARY KEY, job TEXT NOT NULL, version INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('model', 'exam')), labels TEXT NOT NULL,
  scores TEXT NOT NULL, git TEXT, file TEXT, made TEXT NOT NULL);
INSERT INTO "run" VALUES(1,'fold_box',1,'model','[1, 2, 3, 4, 5, 6]','{"method": "matching", "videos": [1], "encoder": "vitl"}','abc1234',NULL,'2026-12-31T08:35:43.968421+00:00');
INSERT INTO "run" VALUES(2,'fold_box',1,'exam','[8]','{"method": "matching", "found": 1, "of": 1}',NULL,NULL,'2026-12-31T08:35:43.970838+00:00');
CREATE TABLE setting (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE shows (
      video INTEGER NOT NULL REFERENCES video ON DELETE CASCADE, job TEXT NOT NULL,
      yes INTEGER NOT NULL, PRIMARY KEY (video, job));
CREATE TABLE stopwatch (
      id INTEGER PRIMARY KEY, job TEXT NOT NULL, version INTEGER NOT NULL, name TEXT NOT NULL,
      times TEXT NOT NULL, who TEXT NOT NULL, made TEXT NOT NULL,
      FOREIGN KEY (job, version) REFERENCES job);
CREATE TABLE video (
  id INTEGER PRIMARY KEY, path TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE, fps REAL, seconds REAL,
  camera TEXT CHECK (camera IN ('head', 'fixed')), factory TEXT NOT NULL, worker TEXT NOT NULL,
  consent TEXT NOT NULL, delete_after TEXT, added TEXT NOT NULL, facts TEXT NOT NULL DEFAULT '{}');
INSERT INTO "video" VALUES(1,'raw/line.blurred.mp4','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',30.0,200.0,'fixed','F1','W01','C-001','2027-06-30','2026-12-31T08:35:43.960576+00:00','{}');
INSERT INTO "video" VALUES(2,'raw/late.blurred.mp4','bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',25.0,100.0,'fixed','F1','W02','C-002',NULL,'2026-12-31T08:35:43.961161+00:00','{}');
CREATE TRIGGER practice_is_never_overwritten BEFORE UPDATE ON practice
  BEGIN SELECT RAISE(ABORT, 'add a change as a new row'); END;
CREATE TRIGGER edge_is_never_overwritten BEFORE UPDATE ON edge
  BEGIN SELECT RAISE(ABORT, 'add a correction as a new row'); END;
CREATE VIEW edge_now AS      -- the newest value of each edge
  SELECT * FROM edge WHERE id IN (SELECT max(id) FROM edge GROUP BY repeat, step);
CREATE INDEX repeat_of_job ON repeat (job, version, video);
CREATE INDEX edge_of_repeat ON edge (repeat, step, id);
CREATE TRIGGER approval_is_never_overwritten BEFORE UPDATE ON approval
      BEGIN SELECT RAISE(ABORT, 'add a new row'); END;
CREATE INDEX log_of_item ON log (what, item);
CREATE TRIGGER log_is_never_overwritten BEFORE UPDATE ON log
      BEGIN SELECT RAISE(ABORT, 'add a new row'); END;
CREATE TRIGGER a_result_is_never_overwritten BEFORE UPDATE OF scores ON run
      WHEN old.scores <> '{}' BEGIN SELECT RAISE(ABORT, 'a result stays as it is'); END;
COMMIT;
PRAGMA user_version = 3;
