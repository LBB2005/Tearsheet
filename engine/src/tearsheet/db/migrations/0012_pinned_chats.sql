-- A pinned chat's row sits at the top of the sidebar's chats, above the date groups (chat/store.py).
CREATE TABLE pinned_chats (
    chat_id   TEXT PRIMARY KEY REFERENCES chats(chat_id) ON DELETE CASCADE,
    pinned_at TEXT NOT NULL
);
