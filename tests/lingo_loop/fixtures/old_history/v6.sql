BEGIN TRANSACTION;
CREATE TABLE answer_events (
  id TEXT PRIMARY KEY,
  idempotency_key TEXT UNIQUE,
  session_id TEXT NOT NULL,
  skill TEXT NOT NULL,
  prompt_ref TEXT NOT NULL,
  learner_answer TEXT NOT NULL,
  outcome TEXT NOT NULL,
  feedback_envelope_json TEXT,
  recorded_at TEXT NOT NULL
, support TEXT CHECK (support IN ('independent', 'assisted')));
INSERT INTO "answer_events" VALUES('answer-01',NULL,'session-1','writing','p','I bought new bicycle last week.','partial','{"verdict": "partial", "corrected_answer": "I bought a new bicycle last week."}','2026-03-02T10:00:00+00:00',NULL);
INSERT INTO "answer_events" VALUES('answer-02',NULL,'session-1','writing','p','She go to the office by bus.','partial','{"verdict": "partial", "corrected_answer": "She goes to the office by bus."}','2026-03-03T10:00:00+00:00',NULL);
INSERT INTO "answer_events" VALUES('answer-03',NULL,'session-1','lesson','p','We are planting tomatoes this year.','correct','{"verdict": "correct", "corrected_answer": ""}','2026-03-04T10:00:00+00:00',NULL);
INSERT INTO "answer_events" VALUES('answer-04',NULL,'session-1','grammar','p','He is engineer in a small company.','missed','{"verdict": "missed", "corrected_answer": "He is an engineer in a small company."}','2026-03-05T10:00:00+00:00',NULL);
INSERT INTO "answer_events" VALUES('answer-05',NULL,'session-1','reading','p','The story is about a man which lost his dog.','partial','{"verdict": "partial", "corrected_answer": "The story is about a man who lost his dog."}','2026-03-06T10:00:00+00:00',NULL);
INSERT INTO "answer_events" VALUES('answer-06',NULL,'session-1','writing','p','I am living here since two years.','partial','{"verdict": "partial", "corrected_answer": "I have been living here for two years."}','2026-03-07T10:00:00+00:00',NULL);
INSERT INTO "answer_events" VALUES('answer-07',NULL,'session-1','lesson','p','Yesterday I cook soup for my neighbour.','partial','{"verdict": "partial", "corrected_answer": "Yesterday I cooked soup for my neighbour."}','2026-03-08T10:00:00+00:00',NULL);
INSERT INTO "answer_events" VALUES('answer-08',NULL,'session-1','writing','p','My brother work at night.','partial','{"verdict": "partial", "corrected_answer": "My brother works at night."}','2026-03-09T10:00:00+00:00',NULL);
INSERT INTO "answer_events" VALUES('answer-09',NULL,'session-1','vocabulary','p','The deadline is on Friday.','correct','{"verdict": "correct", "corrected_answer": ""}','2026-03-10T10:00:00+00:00',NULL);
INSERT INTO "answer_events" VALUES('answer-10',NULL,'session-1','vocab','p','postpone','correct','{"verdict": "correct", "corrected_answer": ""}','2026-03-11T10:00:00+00:00',NULL);
INSERT INTO "answer_events" VALUES('answer-11',NULL,'session-1','vocab','p','postpon','partial','{"verdict": "partial", "corrected_answer": ""}','2026-03-12T10:00:00+00:00',NULL);
INSERT INTO "answer_events" VALUES('answer-12',NULL,'session-1','writing','p','Tomorrow I will ride to the lake.','pending',NULL,'2026-03-13T10:00:00+00:00',NULL);
CREATE TABLE book_lookups (
  lookup_id        TEXT PRIMARY KEY,
  book_session_id  TEXT NOT NULL REFERENCES book_sessions(book_session_id),
  kind             TEXT NOT NULL,
  content          TEXT NOT NULL,
  content_norm     TEXT,
  context          TEXT,
  explanation_json TEXT NOT NULL,
  vocab_item_id    TEXT REFERENCES vocabulary_items(id) ON DELETE SET NULL,
  created_at       TEXT NOT NULL
);
INSERT INTO "book_lookups" VALUES('lookup-1','book-1','word','postpone','postpone','They had to postpone the night train.','{}','card-postpone','2026-03-09T10:00:00+00:00');
CREATE TABLE book_sessions (
  book_session_id  TEXT PRIMARY KEY,
  session_id       TEXT NOT NULL REFERENCES sessions(id),
  title            TEXT NOT NULL,
  title_norm       TEXT NOT NULL,
  author           TEXT,
  status           TEXT NOT NULL DEFAULT 'open',
  started_at       TEXT NOT NULL,
  closed_at        TEXT
);
INSERT INTO "book_sessions" VALUES('book-1','session-1','Night Train','night train',NULL,'open','2026-03-09T10:00:00+00:00',NULL);
CREATE TABLE "checkpoints" (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES sessions(id),
  modality TEXT NOT NULL CHECK (modality IN ('lesson', 'reading', 'transcript', 'vocab', 'writing', 'progress', 'book')),
  step_kind TEXT NOT NULL CHECK (step_kind IN ('started', 'prompt_shown', 'feedback_shown', 'progress_shown', 'answer_recorded')),
  prompt_ref TEXT,
  state_json TEXT NOT NULL,
  summary TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE cost_events (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  operation TEXT NOT NULL,
  model TEXT NOT NULL,
  input_tokens INTEGER NOT NULL CHECK (input_tokens >= 0),
  output_tokens INTEGER NOT NULL CHECK (output_tokens >= 0),
  cache_read_tokens INTEGER NOT NULL CHECK (cache_read_tokens >= 0),
  estimated_cost_usd REAL CHECK (estimated_cost_usd IS NULL OR estimated_cost_usd >= 0),
  pricing_source TEXT NOT NULL,
  source_event_id TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE lifecycle_events (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  occurred_at TEXT NOT NULL,
  source TEXT NOT NULL
);
CREATE TABLE migration_records (
  version INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  checksum TEXT NOT NULL,
  applied_at TEXT NOT NULL
);
INSERT INTO "migration_records" VALUES(1,'001_initial','x','2026-03-01T10:00:00+00:00');
INSERT INTO "migration_records" VALUES(2,'002_vocab_depth','x','2026-03-01T10:00:00+00:00');
INSERT INTO "migration_records" VALUES(3,'003_progress_indexes','x','2026-03-01T10:00:00+00:00');
INSERT INTO "migration_records" VALUES(4,'004_sessions_checkpoints','x','2026-03-01T10:00:00+00:00');
INSERT INTO "migration_records" VALUES(5,'005_book_lookups','x','2026-03-01T10:00:00+00:00');
INSERT INTO "migration_records" VALUES(6,'006_attempt_support','x','2026-03-01T10:00:00+00:00');
CREATE TABLE mistake_events (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  answer_event_id TEXT REFERENCES answer_events(id),
  skill TEXT NOT NULL,
  span_start INTEGER,
  span_end INTEGER,
  span_text TEXT,
  severity TEXT NOT NULL,
  tag TEXT NOT NULL,
  explanation TEXT NOT NULL,
  confidence TEXT NOT NULL,
  created_at TEXT NOT NULL
);
INSERT INTO "mistake_events" VALUES('mistake-1','session-1','answer-01','writing',NULL,NULL,'bought new bicycle','minor','article','Note 1.','high','2026-03-02T10:01:00+00:00');
INSERT INTO "mistake_events" VALUES('mistake-2','session-1','answer-02','writing',NULL,NULL,'She go','minor','agreement','Note 2.','high','2026-03-03T10:02:00+00:00');
INSERT INTO "mistake_events" VALUES('mistake-3','session-1','answer-04','writing',0,14,'','minor','articles','Note 3.','high','2026-03-05T10:03:00+00:00');
INSERT INTO "mistake_events" VALUES('mistake-4','session-1','answer-05','writing',NULL,NULL,'a man which','minor','pronouns','Note 4.','high','2026-03-06T10:04:00+00:00');
INSERT INTO "mistake_events" VALUES('mistake-5','session-1','answer-06','writing',NULL,NULL,'am living','minor','tense','Note 5.','high','2026-03-07T10:05:00+00:00');
INSERT INTO "mistake_events" VALUES('mistake-6','session-1','answer-06','writing',NULL,NULL,'since two years','minor','prepositions','Note 6.','high','2026-03-07T10:06:00+00:00');
INSERT INTO "mistake_events" VALUES('mistake-7','session-1','answer-07','writing',NULL,NULL,'','minor','tense','Note 7.','high','2026-03-08T10:07:00+00:00');
INSERT INTO "mistake_events" VALUES('mistake-8','session-1','answer-08','writing',NULL,NULL,'brother work','minor','agreement','Note 8.','high','2026-03-09T10:08:00+00:00');
INSERT INTO "mistake_events" VALUES('mistake-9','session-1','answer-08','writing',NULL,NULL,'brother work','minor','agreement','Note 9.','high','2026-03-09T10:09:00+00:00');
CREATE TABLE session_summaries (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL UNIQUE,
  summary_for_user TEXT NOT NULL,
  summary_for_next_boot TEXT NOT NULL,
  weak_tags_json TEXT NOT NULL,
  next_focus TEXT NOT NULL,
  cost_snapshot_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE sessions (
  id TEXT PRIMARY KEY,
  host TEXT NOT NULL,
  host_conversation_id TEXT,
  status TEXT NOT NULL CHECK (status IN ('open', 'closed')),
  started_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  closed_at TEXT,
  CHECK ((status = 'closed' AND closed_at IS NOT NULL) OR (status = 'open' AND closed_at IS NULL))
);
INSERT INTO "sessions" VALUES('session-1','claude_code',NULL,'open','2026-03-01T10:00:00+00:00','2026-03-13T10:00:00+00:00',NULL);
CREATE TABLE skill_metrics (
  id TEXT PRIMARY KEY,
  metric_date TEXT NOT NULL,
  metric_name TEXT NOT NULL,
  metric_value REAL NOT NULL,
  dimensions_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE vocabulary_items (
  id TEXT PRIMARY KEY,
  target_language TEXT NOT NULL,
  prompt TEXT NOT NULL,
  lemma TEXT,
  accepted_answers_json TEXT NOT NULL,
  hint TEXT,
  tags_json TEXT NOT NULL,
  state TEXT NOT NULL,
  ease_factor REAL NOT NULL CHECK (ease_factor >= 1.3),
  repetition_count INTEGER NOT NULL CHECK (repetition_count >= 0),
  interval_days INTEGER NOT NULL CHECK (interval_days >= 0),
  due_at TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  dedupe_key TEXT NOT NULL UNIQUE
, card_type TEXT NOT NULL DEFAULT 'standard'
  CHECK (card_type IN ('standard', 'cloze')), notes_json TEXT NOT NULL DEFAULT '[]', sources_json TEXT NOT NULL DEFAULT '[]');
INSERT INTO "vocabulary_items" VALUES('card-postpone','en','postpone','postpone','["відкласти"]',NULL,'[]','learning',2.5,1,1,'2026-03-20T10:00:00+00:00','2026-03-01T10:00:00+00:00','2026-03-01T10:00:00+00:00','standard:card-postpone','standard','[]','[]');
INSERT INTO "vocabulary_items" VALUES('card-deadline','en','deadline',NULL,'["термін"]',NULL,'[]','learning',2.5,1,1,'2026-03-15T10:00:00+00:00','2026-03-01T10:00:00+00:00','2026-03-01T10:00:00+00:00','standard:card-deadline','standard','[]','[]');
INSERT INTO "vocabulary_items" VALUES('sample-hello','en','hello','привіт','["привіт", "privit"]',NULL,'[]','learning',2.5,1,1,'2026-03-01T10:00:00+00:00','2026-03-01T10:00:00+00:00','2026-03-01T10:00:00+00:00','standard:sample-hello','standard','[]','[]');
INSERT INTO "vocabulary_items" VALUES('sample-thanks','en','thank you','дякую','["дякую", "diakuiu", "dyakuyu"]',NULL,'[]','learning',2.5,1,1,'2026-03-01T10:00:00+00:00','2026-03-01T10:00:00+00:00','2026-03-01T10:00:00+00:00','standard:sample-thanks','standard','[]','[]');
CREATE TABLE vocabulary_reviews (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  vocabulary_item_id TEXT NOT NULL REFERENCES vocabulary_items(id),
  answer_event_id TEXT NOT NULL UNIQUE REFERENCES answer_events(id),
  verdict TEXT NOT NULL,
  quality INTEGER NOT NULL CHECK (quality BETWEEN 0 AND 5),
  previous_state_json TEXT NOT NULL,
  next_state_json TEXT NOT NULL,
  reviewed_at TEXT NOT NULL
);
INSERT INTO "vocabulary_reviews" VALUES('review-1','session-1','card-postpone','answer-10','correct',4,'{}','{}','2026-03-11T10:00:00+00:00');
INSERT INTO "vocabulary_reviews" VALUES('review-2','session-1','card-postpone','answer-11','partial',4,'{}','{}','2026-03-12T10:00:00+00:00');
CREATE INDEX idx_vocabulary_due ON vocabulary_items(due_at, state);
CREATE INDEX idx_answers_session ON answer_events(session_id, recorded_at);
CREATE INDEX idx_mistakes_tag ON mistake_events(tag, created_at);
CREATE INDEX idx_cost_month ON cost_events(created_at);
CREATE INDEX idx_progress_sessions_created
  ON session_summaries(created_at DESC, session_id);
CREATE INDEX idx_progress_reviews_session_time
  ON vocabulary_reviews(session_id, reviewed_at);
CREATE INDEX idx_progress_mistakes_session_time
  ON mistake_events(session_id, created_at);
CREATE INDEX idx_progress_answers_session_skill_time
  ON answer_events(session_id, skill, recorded_at);
CREATE INDEX idx_progress_vocab_due_state
  ON vocabulary_items(due_at, state);
CREATE INDEX idx_sessions_last_seen ON sessions(last_seen_at DESC);
CREATE INDEX idx_sessions_status ON sessions(status);
CREATE INDEX idx_checkpoints_session ON checkpoints(session_id, created_at);
CREATE INDEX idx_checkpoints_created ON checkpoints(created_at);
CREATE INDEX idx_book_sessions_session ON book_sessions(session_id);
CREATE UNIQUE INDEX idx_book_sessions_open_per_session
  ON book_sessions(session_id, title_norm) WHERE status='open';
CREATE INDEX idx_book_sessions_title_norm ON book_sessions(title_norm, started_at DESC);
CREATE INDEX idx_book_lookups_session ON book_lookups(book_session_id);
CREATE UNIQUE INDEX idx_book_lookups_word ON book_lookups(book_session_id, content_norm) WHERE kind='word';
COMMIT;
