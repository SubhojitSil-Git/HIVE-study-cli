#!/usr/bin/env python3
"""
db.py — SQLite backend for Hive
Drop-in replacements for all JSON-based storage functions.

Usage in hive.py:
    import db
    USE_DB = True   # or False to keep using JSON

Switch any function like:
    def get_due_cards():
        if USE_DB: return db.get_due_cards()
        return _json_get_due_cards()  # your original
"""

import sqlite3
import json
from pathlib import Path
from datetime import date, datetime, timedelta
from contextlib import contextmanager

import os

# ─── CONFIG ──────────────────────────────────────────────────────────────────
# Set HIVE_DB env var to override the path (used by tests to point at a temp file).
DB_PATH = Path(os.environ.get("HIVE_DB", str(Path.home() / "hive.db")))


# ─── CONNECTION ───────────────────────────────────────────────────────────────
@contextmanager
def get_conn():
    """Thread-safe connection context manager with WAL mode for reliability."""
    conn = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row          # access columns by name
    # Pragmas are connection-level, not transactional — set BEFORE try/except
    # so a rollback can't accidentally undo them (they'd be no-ops anyway, but
    # keeping them outside makes the intent clear and avoids any engine quirks).
    conn.execute("PRAGMA journal_mode=WAL") # safer for concurrent access
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ══════════════════════════════════════════════════════════════════════════════
# ─── SCHEMA CREATION ─────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def init_db(verbose: bool = False):
    """
    Create all tables if they don't exist.
    Safe to call multiple times — uses IF NOT EXISTS.
    Uses individual execute() calls (not executescript) so every statement
    participates in the contextmanager's commit/rollback properly.
    """
    ddl_statements = [
        # ── SRS Cards ──────────────────────────────────────────────────────
        # Each card is uniquely identified by (topic, front_text).
        # SM-2 fields: interval, ef (ease factor), reps, due date.
        """CREATE TABLE IF NOT EXISTS srs_cards (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            topic       TEXT    NOT NULL,
            front       TEXT    NOT NULL,
            back        TEXT    NOT NULL,
            interval    INTEGER NOT NULL DEFAULT 1,
            ef          REAL    NOT NULL DEFAULT 2.5,
            reps        INTEGER NOT NULL DEFAULT 0,
            due         TEXT    NOT NULL,
            added       TEXT    NOT NULL,
            last_quality INTEGER,
            UNIQUE(topic, front)
        )""",
        "CREATE INDEX IF NOT EXISTS idx_srs_due   ON srs_cards(due)",
        "CREATE INDEX IF NOT EXISTS idx_srs_topic ON srs_cards(topic)",

        # ── Study Sessions ─────────────────────────────────────────────────
        """CREATE TABLE IF NOT EXISTS study_sessions (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            date    TEXT    NOT NULL,
            time    TEXT    NOT NULL,
            mode    TEXT    NOT NULL,
            topic   TEXT    NOT NULL DEFAULT '',
            UNIQUE(date, time, mode, topic)   -- prevents duplicate rows on re-migration
        )""",
        "CREATE INDEX IF NOT EXISTS idx_sessions_date ON study_sessions(date)",

        # ── Streak Days ────────────────────────────────────────────────────
        """CREATE TABLE IF NOT EXISTS streak_days (
            day TEXT PRIMARY KEY
        )""",

        # ── Quiz Scores ────────────────────────────────────────────────────
        """CREATE TABLE IF NOT EXISTS quiz_scores (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            date    TEXT    NOT NULL,
            topic   TEXT    NOT NULL,
            score   INTEGER NOT NULL,
            total   INTEGER NOT NULL,
            pct     INTEGER NOT NULL DEFAULT 0
        )""",
        "CREATE INDEX IF NOT EXISTS idx_quiz_topic ON quiz_scores(topic)",

        # ── Concept Graph: Nodes ───────────────────────────────────────────
        """CREATE TABLE IF NOT EXISTS concept_nodes (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            topic           TEXT    NOT NULL UNIQUE,
            first_seen      TEXT    NOT NULL,
            last_studied    TEXT,
            times_studied   INTEGER NOT NULL DEFAULT 0
        )""",

        # ── Concept Graph: Subtopics ───────────────────────────────────────
        """CREATE TABLE IF NOT EXISTS concept_subtopics (
            topic    TEXT NOT NULL,
            subtopic TEXT NOT NULL,
            PRIMARY KEY (topic, subtopic),
            FOREIGN KEY (topic) REFERENCES concept_nodes(topic) ON DELETE CASCADE
        )""",

        # ── Concept Graph: Edges ───────────────────────────────────────────
        # Undirected — normalised so from_topic < to_topic avoids duplicates.
        """CREATE TABLE IF NOT EXISTS concept_edges (
            from_topic TEXT NOT NULL,
            to_topic   TEXT NOT NULL,
            PRIMARY KEY (from_topic, to_topic)
        )""",

        # ── Journal Entries ────────────────────────────────────────────────
        # questions / answers / gaps stored as JSON arrays for flexibility.
        """CREATE TABLE IF NOT EXISTS journal_entries (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            date      TEXT    NOT NULL,
            topic     TEXT    NOT NULL,
            questions TEXT    NOT NULL DEFAULT '[]',
            answers   TEXT    NOT NULL DEFAULT '[]',
            gaps      TEXT    NOT NULL DEFAULT '[]'
        )""",
        "CREATE INDEX IF NOT EXISTS idx_journal_topic ON journal_entries(topic)",
        "CREATE INDEX IF NOT EXISTS idx_journal_date  ON journal_entries(date)",
    ]

    with get_conn() as conn:
        for stmt in ddl_statements:
            conn.execute(stmt)

    if verbose:
        print(f"[db] hive.db initialised at {DB_PATH}")


# ══════════════════════════════════════════════════════════════════════════════
# ─── SRS FUNCTIONS ───────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════

def add_srs_cards(topic: str, cards: list) -> int:
    """
    Add cards to SRS. cards = list of {front, back}.
    Returns number of NEW cards added (skips duplicates).

    Drop-in replacement for the JSON version.
    """
    today_str = date.today().isoformat()
    added = 0
    with get_conn() as conn:
        for card in cards:
            try:
                conn.execute(
                    """
                    INSERT INTO srs_cards
                        (topic, front, back, interval, ef, reps, due, added)
                    VALUES (?, ?, ?, 1, 2.5, 0, ?, ?)
                    """,
                    (topic, card["front"][:500], card["back"], today_str, today_str)
                )
                added += 1
            except sqlite3.IntegrityError as e:
                if "UNIQUE constraint" in str(e):
                    pass  # duplicate card — skip silently, same behaviour as JSON version
                else:
                    raise  # unexpected constraint violation — don't hide it
    return added


def get_due_cards() -> list:
    """
    Return all cards due today or earlier.
    Returns a list of dicts — same shape as the JSON version.
    """
    today = date.today().isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM srs_cards WHERE due <= ?", (today,)
        ).fetchall()
    return [dict(row) for row in rows]


def update_srs_card(front: str, topic: str, quality: int):
    """
    SM-2 algorithm update. quality: 0-5.
    Drop-in replacement for the JSON version.
    """
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM srs_cards WHERE front = ? AND topic = ?",
            (front, topic)
        ).fetchone()
        if not row:
            return

        ef   = row["ef"]
        reps = row["reps"]
        interval = row["interval"]

        if quality >= 3:
            if reps == 0:
                interval = 1
            elif reps == 1:
                interval = 6
            else:
                interval = round(interval * ef)
            reps += 1
            ef = max(1.3, ef + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
            due = (date.today() + timedelta(days=interval)).isoformat()
        else:
            # SM-2: reset repetitions; schedule for TODAY so the card
            # reappears in the same review session, not tomorrow.
            interval = 1
            reps = 0
            due = date.today().isoformat()

        conn.execute(
            """
            UPDATE srs_cards
            SET interval=?, ef=?, reps=?, due=?, last_quality=?
            WHERE front=? AND topic=?
            """,
            (interval, round(ef, 2), reps, due, quality, front, topic)
        )


# ══════════════════════════════════════════════════════════════════════════════
# ─── SESSION / STREAK / PROGRESS ─────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════

def log_session(mode: str, topic: str = ""):
    """
    Log a study session and update the streak.
    Drop-in replacement for the JSON version.
    """
    today = date.today().isoformat()
    now   = datetime.now().strftime("%H:%M")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO study_sessions (date, time, mode, topic) VALUES (?,?,?,?)",
            (today, now, mode, topic)
        )
        # INSERT OR IGNORE keeps streak_days deduplicated automatically
        conn.execute(
            "INSERT OR IGNORE INTO streak_days (day) VALUES (?)", (today,)
        )


def get_streak() -> int:
    """
    Calculate current streak.
    Drop-in replacement for the JSON version.
    """
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT day FROM streak_days ORDER BY day DESC"
        ).fetchall()

    days = [row["day"] for row in rows]
    if not days:
        return 0

    today = date.today()
    last  = date.fromisoformat(days[0])
    if (today - last).days > 1:
        return 0

    streak = 1
    for i in range(len(days) - 1):
        d1 = date.fromisoformat(days[i])
        d2 = date.fromisoformat(days[i + 1])
        if (d1 - d2).days == 1:
            streak += 1
        else:
            break
    return streak


def log_quiz_score(topic: str, score: int, total: int):
    """
    Log a quiz result.
    Drop-in replacement for the JSON version.
    """
    pct = round(score / total * 100) if total else 0
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO quiz_scores (date, topic, score, total, pct) VALUES (?,?,?,?,?)",
            (date.today().isoformat(), topic, score, total, pct)
        )


# ══════════════════════════════════════════════════════════════════════════════
# ─── CONCEPT GRAPH ───────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════

def add_concept(topic: str, subtopics: list = None, links: list = None):
    """
    Add/update a concept node with subtopics and edges.
    Drop-in replacement for the JSON version.
    """
    today = date.today().isoformat()
    with get_conn() as conn:
        # Upsert the node
        existing = conn.execute(
            "SELECT id FROM concept_nodes WHERE topic = ?", (topic,)
        ).fetchone()

        if existing:
            conn.execute(
                "UPDATE concept_nodes SET times_studied = times_studied + 1, last_studied = ? WHERE topic = ?",
                (today, topic)
            )
        else:
            conn.execute(
                "INSERT INTO concept_nodes (topic, first_seen, last_studied, times_studied) VALUES (?,?,?,1)",
                (topic, today, today)
            )

        # Subtopics
        if subtopics:
            for s in subtopics:
                conn.execute(
                    "INSERT OR IGNORE INTO concept_subtopics (topic, subtopic) VALUES (?,?)",
                    (topic, s)
                )

        # Edges — normalised so smaller string is always from_topic.
        # This means (A→B) and (B→A) both resolve to the same row, preventing duplicates.
        if links:
            for linked in links:
                if linked == topic:
                    continue   # skip self-links
                a, b = (topic, linked) if topic < linked else (linked, topic)
                conn.execute(
                    "INSERT OR IGNORE INTO concept_edges (from_topic, to_topic) VALUES (?,?)",
                    (a, b)
                )


def load_concepts() -> dict:
    """
    Return concept graph as a dict matching the JSON structure:
    {"nodes": {...}, "edges": [...]}
    Useful for display functions that already rely on this shape.
    """
    with get_conn() as conn:
        node_rows = conn.execute("SELECT * FROM concept_nodes").fetchall()
        sub_rows  = conn.execute("SELECT * FROM concept_subtopics").fetchall()
        edge_rows = conn.execute("SELECT * FROM concept_edges").fetchall()

    subtopics_map: dict = {}
    for row in sub_rows:
        subtopics_map.setdefault(row["topic"], []).append(row["subtopic"])

    nodes = {}
    for row in node_rows:
        nodes[row["topic"]] = {
            "first_seen":    row["first_seen"],
            "last_studied":  row["last_studied"],
            "times_studied": row["times_studied"],
            "subtopics":     subtopics_map.get(row["topic"], []),
        }

    edges = [{"from": row["from_topic"], "to": row["to_topic"]} for row in edge_rows]
    return {"nodes": nodes, "edges": edges}


# ══════════════════════════════════════════════════════════════════════════════
# ─── JOURNAL ─────────────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════

def save_journal_entry(topic: str, recall_questions: list, answers: list, gaps: list):
    """
    Save an active-recall journal entry.
    This is the canonical db name; also aliased as add_journal_entry below.
    """
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO journal_entries (date, topic, questions, answers, gaps)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                datetime.now().isoformat(),
                topic,
                json.dumps(recall_questions),
                json.dumps(answers),
                json.dumps(gaps),
            )
        )


# Alias so it matches hive.py's existing call: add_journal_entry(...)
def add_journal_entry(topic: str, recall_questions: list, answers: list, gaps: list):
    save_journal_entry(topic, recall_questions, answers, gaps)


def load_journal() -> list:
    """
    Return all journal entries as a list of dicts — same shape as JSON version.
    """
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM journal_entries ORDER BY date ASC"
        ).fetchall()

    entries = []
    for row in rows:
        entries.append({
            "date":      row["date"],
            "topic":     row["topic"],
            "questions": json.loads(row["questions"]),
            "answers":   json.loads(row["answers"]),
            "gaps":      json.loads(row["gaps"]),
        })
    return entries


# ══════════════════════════════════════════════════════════════════════════════
# ─── UTILITY / ANALYTICS ─────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════

def get_progress_summary() -> dict:
    """
    Return a summary dict compatible with the JSON progress structure.
    Used by show_progress() if you want to route it through the DB.
    """
    with get_conn() as conn:
        sessions   = [dict(r) for r in conn.execute("SELECT * FROM study_sessions ORDER BY date, time").fetchall()]
        quiz_scores = [dict(r) for r in conn.execute("SELECT * FROM quiz_scores ORDER BY date").fetchall()]
        streak_days = [r["day"] for r in conn.execute("SELECT day FROM streak_days ORDER BY day").fetchall()]

    # Rebuild topics dict (mode -> list of topics) to match JSON shape
    topics: dict = {}
    for s in sessions:
        topics.setdefault(s["mode"], [])
        if s["topic"]:
            topics[s["mode"]].append(s["topic"])

    return {
        "sessions":    sessions,
        "topics":      topics,
        "quiz_scores": quiz_scores,
        "streak_days": streak_days,
    }


def db_stats() -> str:
    """Quick diagnostic — prints row counts for all tables."""
    tables = ["srs_cards", "study_sessions", "streak_days",
              "quiz_scores", "concept_nodes", "concept_edges", "journal_entries"]
    lines = ["[db] Table stats:"]
    with get_conn() as conn:
        for t in tables:
            n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            lines.append(f"  {t:<22} {n:>6} rows")
    return "\n".join(lines)


# ── Auto-initialise on import ─────────────────────────────────────────────────
# Pass verbose=True to see the path printed. Tests set HIVE_DB env var
# before importing so this always hits the right file without any patching.
init_db(verbose=False)
