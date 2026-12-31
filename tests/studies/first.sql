BEGIN TRANSACTION;
CREATE TABLE edge (          -- step 0 is the start of the repeat
  id INTEGER PRIMARY KEY, repeat INTEGER NOT NULL REFERENCES repeat ON DELETE CASCADE,
  step INTEGER NOT NULL, seconds REAL NOT NULL, doubt REAL,
  source TEXT NOT NULL CHECK (source IN ('person', 'model')), who TEXT, run INTEGER,
  made TEXT NOT NULL);
INSERT INTO "edge" VALUES(1,1,0,1.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.529173+00:00');
INSERT INTO "edge" VALUES(2,1,1,4.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.529179+00:00');
INSERT INTO "edge" VALUES(3,1,2,6.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.529180+00:00');
INSERT INTO "edge" VALUES(4,1,3,9.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.529181+00:00');
INSERT INTO "edge" VALUES(5,2,0,11.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.529672+00:00');
INSERT INTO "edge" VALUES(6,2,1,14.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.529674+00:00');
INSERT INTO "edge" VALUES(7,2,2,16.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.529675+00:00');
INSERT INTO "edge" VALUES(8,2,3,19.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.529676+00:00');
INSERT INTO "edge" VALUES(9,3,0,21.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.530148+00:00');
INSERT INTO "edge" VALUES(10,3,1,24.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.530150+00:00');
INSERT INTO "edge" VALUES(11,3,2,26.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.530152+00:00');
INSERT INTO "edge" VALUES(12,3,3,29.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.530154+00:00');
INSERT INTO "edge" VALUES(13,4,0,31.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.530755+00:00');
INSERT INTO "edge" VALUES(14,4,1,34.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.530757+00:00');
INSERT INTO "edge" VALUES(15,4,2,36.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.530759+00:00');
INSERT INTO "edge" VALUES(16,4,3,39.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.530760+00:00');
INSERT INTO "edge" VALUES(17,5,0,41.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.531539+00:00');
INSERT INTO "edge" VALUES(18,5,1,44.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.531542+00:00');
INSERT INTO "edge" VALUES(19,5,2,46.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.531544+00:00');
INSERT INTO "edge" VALUES(20,5,3,49.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.531545+00:00');
INSERT INTO "edge" VALUES(21,6,0,51.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.532139+00:00');
INSERT INTO "edge" VALUES(22,6,1,54.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.532142+00:00');
INSERT INTO "edge" VALUES(23,6,2,56.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.532144+00:00');
INSERT INTO "edge" VALUES(24,6,3,59.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.532145+00:00');
INSERT INTO "edge" VALUES(25,7,0,70.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.532623+00:00');
INSERT INTO "edge" VALUES(26,7,1,75.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.532625+00:00');
INSERT INTO "edge" VALUES(27,8,0,5.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.533091+00:00');
INSERT INTO "edge" VALUES(28,8,1,8.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.533095+00:00');
INSERT INTO "edge" VALUES(29,8,3,12.0,NULL,'person','AA',NULL,'2026-12-31T08:35:43.533096+00:00');
INSERT INTO "edge" VALUES(30,9,0,90.0,NULL,'model',NULL,1,'2026-12-31T08:35:43.533905+00:00');
INSERT INTO "edge" VALUES(31,9,1,93.0,0.1,'model',NULL,1,'2026-12-31T08:35:43.533908+00:00');
INSERT INTO "edge" VALUES(32,9,2,95.0,0.4,'model',NULL,1,'2026-12-31T08:35:43.533909+00:00');
INSERT INTO "edge" VALUES(33,9,3,98.0,NULL,'model',NULL,1,'2026-12-31T08:35:43.533911+00:00');
INSERT INTO "edge" VALUES(34,1,1,4.25,NULL,'person','BB',NULL,'2026-12-31T08:35:43.534566+00:00');
CREATE TABLE job (
  id TEXT NOT NULL, version INTEGER NOT NULL, sheet TEXT NOT NULL, made TEXT NOT NULL,
  approved_by TEXT, PRIMARY KEY (id, version));
INSERT INTO "job" VALUES('fold_box',1,'{"job": "fold_box", "version": 1, "repeat_starts": "The hand touches the next box", "steps": [{"id": 1, "name": "Fold", "ends": "The lid is down", "may_skip": false}, {"id": 2, "name": "Tape", "ends": "The hand leaves the tape", "may_skip": true}, {"id": 3, "name": "Put away", "ends": "The box touches the stack", "may_skip": false}], "odd_when": ["Dropped box"]}','2026-12-31T08:35:43.527753+00:00','QA');
CREATE TABLE repeat (
  id INTEGER PRIMARY KEY, video INTEGER NOT NULL REFERENCES video ON DELETE CASCADE,
  job TEXT NOT NULL, version INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('normal', 'odd', 'unfinished')), reason TEXT,
  split TEXT NOT NULL CHECK (split IN ('learn', 'tune', 'exam', 'work')),
  round INTEGER NOT NULL DEFAULT 1, source TEXT NOT NULL CHECK (source IN ('person', 'model')),
  approved INTEGER NOT NULL, made TEXT NOT NULL,
  FOREIGN KEY (job, version) REFERENCES job);
INSERT INTO "repeat" VALUES(1,1,'fold_box',1,'normal',NULL,'learn',1,'person',1,'2026-12-31T08:35:43.529028+00:00');
INSERT INTO "repeat" VALUES(2,1,'fold_box',1,'normal',NULL,'learn',1,'person',1,'2026-12-31T08:35:43.529630+00:00');
INSERT INTO "repeat" VALUES(3,1,'fold_box',1,'normal',NULL,'learn',1,'person',1,'2026-12-31T08:35:43.530109+00:00');
INSERT INTO "repeat" VALUES(4,1,'fold_box',1,'normal',NULL,'learn',1,'person',1,'2026-12-31T08:35:43.530717+00:00');
INSERT INTO "repeat" VALUES(5,1,'fold_box',1,'normal',NULL,'learn',1,'person',1,'2026-12-31T08:35:43.531459+00:00');
INSERT INTO "repeat" VALUES(6,1,'fold_box',1,'normal',NULL,'learn',1,'person',1,'2026-12-31T08:35:43.532070+00:00');
INSERT INTO "repeat" VALUES(7,1,'fold_box',1,'odd','Dropped box','learn',1,'person',1,'2026-12-31T08:35:43.532581+00:00');
INSERT INTO "repeat" VALUES(8,2,'fold_box',1,'normal',NULL,'exam',1,'person',1,'2026-12-31T08:35:43.533027+00:00');
INSERT INTO "repeat" VALUES(9,1,'fold_box',1,'normal','Check for step 2: Tape','work',1,'model',0,'2026-12-31T08:35:43.533864+00:00');
CREATE TABLE run (
  id INTEGER PRIMARY KEY, job TEXT NOT NULL, version INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('model', 'exam')), labels TEXT NOT NULL,
  scores TEXT NOT NULL, git TEXT, file TEXT, made TEXT NOT NULL);
INSERT INTO "run" VALUES(1,'fold_box',1,'model','[1, 2, 3, 4, 5, 6]','{"method": "matching", "videos": [1], "encoder": "vitl"}','abc1234',NULL,'2026-12-31T08:35:43.533465+00:00');
INSERT INTO "run" VALUES(2,'fold_box',1,'exam','[8]','{"method": "matching", "found": 1, "of": 1}',NULL,NULL,'2026-12-31T08:35:43.535232+00:00');
CREATE TABLE video (
  id INTEGER PRIMARY KEY, path TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE, fps REAL, seconds REAL,
  camera TEXT CHECK (camera IN ('head', 'fixed')), factory TEXT NOT NULL, worker TEXT NOT NULL,
  consent TEXT NOT NULL, delete_after TEXT, added TEXT NOT NULL);
INSERT INTO "video" VALUES(1,'raw/line.blurred.mp4','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',30.0,200.0,'fixed','F1','W01','C-001','2027-06-30','2026-12-31T08:35:43.528248+00:00');
INSERT INTO "video" VALUES(2,'raw/late.blurred.mp4','bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',25.0,100.0,'fixed','F1','W02','C-002',NULL,'2026-12-31T08:35:43.528615+00:00');
CREATE TRIGGER edge_is_never_overwritten BEFORE UPDATE ON edge
  BEGIN SELECT RAISE(ABORT, 'add a correction as a new row'); END;
CREATE VIEW edge_now AS      -- the newest value of each edge
  SELECT * FROM edge WHERE id IN (SELECT max(id) FROM edge GROUP BY repeat, step);
COMMIT;
