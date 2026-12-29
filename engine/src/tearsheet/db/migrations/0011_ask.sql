-- Ask (chat/): which companies a stored filing belongs to, and the saved chats.
-- The search index over filing passages is not here: it is a file of its own beside the
-- database (chat/index.py), so it is never copied into the backups. Migrations only add tables.

-- One filing can belong to more than one company (a parent and its subsidiary file one report),
-- so `filings`, with its one cik per accession, can't hold this. Filled once from the download
-- log and the stored filing lists (chat/filings.py), then by every new download.
CREATE TABLE filing_companies (
    accession TEXT NOT NULL,
    cik INTEGER NOT NULL,
    form TEXT,
    filed TEXT,
    url TEXT NOT NULL,
    PRIMARY KEY (accession, cik)
);
CREATE INDEX filing_companies_cik ON filing_companies (cik, filed);

CREATE TABLE chats (
    chat_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- One question and its checked answer. `answer_json` is the answer exactly as it was shown,
-- sources and tables included, so an old chat opens as it was after the data has moved on.
CREATE TABLE chat_messages (
    message_id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES chats(chat_id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    asked_at TEXT NOT NULL,
    question TEXT NOT NULL,
    mode TEXT NOT NULL,
    skill TEXT,
    subject TEXT, -- what was typed with a skill
    status TEXT NOT NULL,
    companies_json TEXT NOT NULL DEFAULT '[]',
    lookups_json TEXT NOT NULL DEFAULT '[]',
    answer_json TEXT,
    UNIQUE (chat_id, position)
);
