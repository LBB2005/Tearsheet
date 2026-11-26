-- Section refresh (pipeline.py, an update of an earlier report). Migrations only add tables and
-- columns.
--
-- runs.updates_report_id is the report an update run refreshes; NULL for a full report. Updates
-- stay out of Goal 1 and out of the typical figures, which keep measuring full reports.
-- section_origins has one row per AI-written section of a report, for the date menu and for
-- later carries: when its text was first written and by which report's run.
ALTER TABLE runs ADD COLUMN updates_report_id TEXT;

CREATE TABLE section_origins (
    report_id         TEXT NOT NULL,
    key               TEXT NOT NULL,
    status            TEXT NOT NULL,  -- rewritten | carried | kept_old | not_updated | late
    written_at        TEXT NOT NULL,  -- when this text was first written (ISO)
    written_report_id TEXT NOT NULL,  -- the report whose run wrote it
    checked_rating    TEXT,           -- the rating its skeptic check ran against
    why               TEXT NOT NULL,
    PRIMARY KEY (report_id, key)
);
