-- Schema v4: remember decisions about Drive folders (PRD R8, decision D30).
-- Rows are only ever added; the newest row for a folder is the current decision, older rows are its history.
CREATE TABLE folder_decisions(
  decision_id TEXT PRIMARY KEY NOT NULL,
  source_id TEXT NOT NULL REFERENCES sources,
  folder_id TEXT NOT NULL,
  folder_name TEXT NOT NULL,
  decision TEXT NOT NULL CHECK(decision IN ('collect','block')),  -- collect = trusted teacher folder; block = never opened
  decided_by TEXT NOT NULL CHECK(decided_by IN ('user','claude')),
  reason TEXT NOT NULL,
  recorded_at TEXT NOT NULL
) STRICT;
CREATE INDEX folder_decisions_lookup ON folder_decisions(source_id, folder_id, recorded_at);
CREATE TRIGGER folder_decisions_immutable_update BEFORE UPDATE ON folder_decisions BEGIN SELECT RAISE(ABORT,'immutable folder decision'); END;
CREATE TRIGGER folder_decisions_immutable_delete BEFORE DELETE ON folder_decisions BEGIN SELECT RAISE(ABORT,'immutable folder decision'); END;
PRAGMA user_version=4;
