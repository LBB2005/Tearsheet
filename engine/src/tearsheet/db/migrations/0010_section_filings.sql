-- Section refresh: the accessions of the run that first wrote a section, kept on each of an
-- update's section_origins rows (a JSON list; NULL on rows saved before this). A carried
-- section is dated by which filings that run used, read from its report; this keeps them when
-- that report is erased (report_marks.erase removes its report and run), so a later update
-- still knows which filings are new. Migrations only add tables and columns.
ALTER TABLE section_origins ADD COLUMN written_filings TEXT;
