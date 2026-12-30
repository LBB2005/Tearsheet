"""Saved chats. An answer is stored exactly as it was shown, with its sources and tables, so an
old chat opens as it was after the data has moved on."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

TITLE_CHARS = 70
# Questions sent along with a follow-up.
EARLIER = 3


class NoChat(ValueError):
    """There is no such chat: it was deleted, or never was."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def title_of(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= TITLE_CHARS:
        return text
    return text[:TITLE_CHARS].rsplit(" ", 1)[0] + "…"


def begin(
    conn: sqlite3.Connection,
    *,
    chat_id: str | None,
    question: str,
    mode: str,
    skill: str | None,
    subject: str | None = None,
) -> tuple[str, str]:
    """Store a question before it is answered, in a new chat when `chat_id` is None. Returns
    (chat id, message id)."""
    now, message_id = _now(), f"msg-{uuid.uuid4().hex}"
    with conn:
        if chat_id is None:
            chat_id = f"chat-{uuid.uuid4().hex}"
            conn.execute(
                "INSERT INTO chats (chat_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (chat_id, title_of(question), now, now),
            )
        elif not conn.execute("SELECT 1 FROM chats WHERE chat_id = ?", (chat_id,)).fetchone():
            raise NoChat("This chat was deleted.")
        position = conn.execute(
            "SELECT COALESCE(MAX(position), 0) + 1 FROM chat_messages WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO chat_messages (message_id, chat_id, position, asked_at, question, mode,"
            " skill, subject, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'running')",
            (message_id, chat_id, position, now, question, mode, skill, subject),
        )
        conn.execute("UPDATE chats SET updated_at = ? WHERE chat_id = ?", (now, chat_id))
    return chat_id, message_id


def finish(
    conn: sqlite3.Connection,
    message_id: str,
    *,
    status: str,
    ciks: Sequence[int],
    lookups: dict[str, Any],
    answer: dict[str, Any] | None,
) -> bool:
    """Store the answer. False when the chat was deleted while it was being written."""
    with conn:
        done = conn.execute(
            "UPDATE chat_messages SET status = ?, companies_json = ?, lookups_json = ?,"
            " answer_json = ? WHERE message_id = ?",
            (
                status,
                json.dumps(list(ciks)),
                json.dumps(lookups),
                json.dumps(answer, ensure_ascii=False) if answer is not None else None,
                message_id,
            ),
        )
    return done.rowcount > 0


def sweep(conn: sqlite3.Connection) -> None:
    """At start: a question that was being answered when the engine stopped was stopped."""
    with conn:
        conn.execute("UPDATE chat_messages SET status = 'stopped' WHERE status = 'running'")


def list_chats(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every chat, the last used first."""
    return [
        {**dict(r), "pinned": bool(r["pinned"])}
        for r in conn.execute(
            "SELECT c.chat_id, c.title, c.created_at, c.updated_at,"
            " (SELECT COUNT(*) FROM chat_messages m WHERE m.chat_id = c.chat_id) AS questions,"
            " p.chat_id IS NOT NULL AS pinned"
            " FROM chats c LEFT JOIN pinned_chats p ON p.chat_id = c.chat_id"
            " ORDER BY c.updated_at DESC, c.rowid DESC"
        )
    ]


def get_chat(conn: sqlite3.Connection, chat_id: str) -> dict[str, Any]:
    chat = conn.execute(
        "SELECT chat_id, title, created_at, updated_at FROM chats WHERE chat_id = ?", (chat_id,)
    ).fetchone()
    if chat is None:
        raise NoChat("This chat was deleted.")
    messages = conn.execute(
        "SELECT * FROM chat_messages WHERE chat_id = ? ORDER BY position", (chat_id,)
    ).fetchall()
    return {
        **dict(chat),
        "messages": [
            {
                "message_id": m["message_id"],
                "asked_at": m["asked_at"],
                "question": m["question"],
                "mode": m["mode"],
                "skill": m["skill"],
                "subject": m["subject"],
                "status": m["status"],
                "companies": json.loads(m["companies_json"]),
                "answer": json.loads(m["answer_json"]) if m["answer_json"] else None,
            }
            for m in messages
        ],
    }


def rename_chat(conn: sqlite3.Connection, chat_id: str, title: str) -> None:
    """Give a chat a name of its own. Its place in the list stays: only a question moves it."""
    title = title_of(title)
    if not title:
        raise ValueError("Type a name for this chat.")
    with conn:
        named = conn.execute("UPDATE chats SET title = ? WHERE chat_id = ?", (title, chat_id))
    if named.rowcount == 0:
        raise NoChat("This chat was deleted.")


def pin_chat(conn: sqlite3.Connection, chat_id: str, pinned: bool) -> None:
    with conn:
        if not pinned:
            conn.execute("DELETE FROM pinned_chats WHERE chat_id = ?", (chat_id,))
            return
        if not conn.execute("SELECT 1 FROM chats WHERE chat_id = ?", (chat_id,)).fetchone():
            raise NoChat("This chat was deleted.")
        conn.execute(
            "INSERT INTO pinned_chats (chat_id, pinned_at) VALUES (?, ?)"
            " ON CONFLICT (chat_id) DO NOTHING",
            (chat_id, _now()),
        )


def delete_chat(conn: sqlite3.Connection, chat_id: str) -> None:
    with conn:
        conn.execute("DELETE FROM pinned_chats WHERE chat_id = ?", (chat_id,))
        conn.execute("DELETE FROM chat_messages WHERE chat_id = ?", (chat_id,))
        conn.execute("DELETE FROM chats WHERE chat_id = ?", (chat_id,))


def earlier(
    conn: sqlite3.Connection, chat_id: str, before: str
) -> list[tuple[str, list[int], str]]:
    """The last few answered questions before a message, oldest first: the question, the
    companies it was about and the answer's words."""
    rows = conn.execute(
        "SELECT question, companies_json, answer_json FROM chat_messages WHERE chat_id = ?"
        " AND position < (SELECT position FROM chat_messages WHERE message_id = ?)"
        " AND answer_json IS NOT NULL ORDER BY position DESC LIMIT ?",
        (chat_id, before, EARLIER),
    ).fetchall()
    out = []
    for r in reversed(rows):
        answer = json.loads(r["answer_json"])
        lines = answer.get("lines") or []
        words = " ".join(
            x["text"] for x in lines if x["kind"] in ("fact", "say") and not x.get("struck")
        )
        ciks = json.loads(r["companies_json"])
        if answer.get("kind") == "chat" and out:
            ciks = ciks or out[-1][1]  # "thanks", then "and its debt?"
        out.append((r["question"], ciks, words[:900]))
    return out
