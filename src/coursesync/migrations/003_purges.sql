-- Schema v3: record deliberate deletions of student uploads collected by mistake (PRD R10, decision D19).
-- One row per deleted file version. Rows are never changed or removed: they are the proof of what was deleted and why.
CREATE TABLE purges(
  purge_id TEXT PRIMARY KEY NOT NULL,
  resource_id TEXT NOT NULL REFERENCES resources,
  version_id TEXT NOT NULL UNIQUE REFERENCES resource_versions,
  artifact_id TEXT NOT NULL REFERENCES artifacts,
  content_sha256 TEXT NOT NULL,
  original_deleted INTEGER NOT NULL CHECK(original_deleted IN (0,1)),  -- 0 = kept, because a non-student file has the same content
  staging_copies_deleted INTEGER NOT NULL CHECK(staging_copies_deleted >= 0),
  folder_id TEXT NOT NULL,      -- the blocked Drive folder the file was in
  reason TEXT NOT NULL,
  recorded_at TEXT NOT NULL
) STRICT;
CREATE TRIGGER purges_immutable_update BEFORE UPDATE ON purges BEGIN SELECT RAISE(ABORT,'immutable purge'); END;
CREATE TRIGGER purges_immutable_delete BEFORE DELETE ON purges BEGIN SELECT RAISE(ABORT,'immutable purge'); END;
PRAGMA user_version=3;
