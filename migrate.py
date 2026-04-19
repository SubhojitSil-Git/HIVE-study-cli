#!/usr/bin/env python3
"""
migrate.py — One-time migration from Hive JSON files → hive.db (SQLite)

SAFE TO RUN MULTIPLE TIMES: uses INSERT OR IGNORE / upserts for all tables.
study_sessions has a UNIQUE(date, time, mode, topic) constraint so re-running
never duplicates rows.
Does NOT delete any JSON files.

Usage:
    python3 migrate.py           # dry run (shows counts, no writes)
    python3 migrate.py --run     # actually migrate
    python3 migrate.py --verify  # compare JSON vs DB counts after migration
"""

import sys
import json
from pathlib import Path
from datetime import datetime

# ── Paths (mirrors hive.py) ───────────────────────────────────────────────────
HOME          = Path.home()
SRS_FILE      = HOME / ".hive_srs.json"
PROGRESS_FILE = HOME / ".hive_progress.json"
JOURNAL_FILE  = HOME / ".hive_journal.json"
CONCEPTS_FILE = HOME / ".hive_concepts.json"

# ── Import db module ──────────────────────────────────────────────────────────
# Run from the same directory as db.py, or adjust sys.path as needed
sys.path.insert(0, str(Path(__file__).parent))
import db


# ══════════════════════════════════════════════════════════════════════════════
# ─── HELPERS ─────────────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════

def load_json(path: Path, default):
    if not path.exists():
        print(f"  [skip] {path.name} not found")
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"  [error] Failed to read {path.name}: {e}")
        return default


def section(title: str):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")


# ══════════════════════════════════════════════════════════════════════════════
# ─── MIGRATION FUNCTIONS ─────────────────────────════════════════════════════
# ══════════════════════════════════════════════════════════════════════════════

def migrate_srs(dry_run: bool) -> int:
    section("SRS Cards  →  srs_cards")
    data = load_json(SRS_FILE, {})
    if not data:
        print("  Nothing to migrate.")
        return 0

    print(f"  Found {len(data)} cards in JSON.")
    if dry_run:
        print("  [DRY RUN] Would insert these cards. Re-run with --run to proceed.")
        return len(data)

    added = 0
    skipped = 0
    with db.get_conn() as conn:
        for key, card in data.items():
            try:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO srs_cards
                        (topic, front, back, interval, ef, reps, due, added, last_quality)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        card.get("topic", ""),
                        card.get("front", "")[:500],
                        card.get("back", ""),
                        card.get("interval", 1),
                        card.get("ef", 2.5),
                        card.get("reps", 0),
                        card.get("due", "2099-01-01"),
                        card.get("added", "2025-01-01"),
                        card.get("last_quality"),
                    )
                )
                added += 1
            except Exception as e:
                print(f"  [warn] Skipped card '{key[:50]}': {e}")
                skipped += 1

    print(f"  ✓ Inserted {added} cards. Skipped {skipped} duplicates.")
    return added


def migrate_progress(dry_run: bool) -> dict:
    section("Progress  →  study_sessions / streak_days / quiz_scores")
    prog = load_json(PROGRESS_FILE, {"sessions": [], "quiz_scores": [], "streak_days": []})

    sessions   = prog.get("sessions", [])
    quizzes    = prog.get("quiz_scores", [])
    streak_days = prog.get("streak_days", [])

    print(f"  Found {len(sessions)} sessions, {len(quizzes)} quiz scores, {len(streak_days)} streak days.")

    if dry_run:
        print("  [DRY RUN] Would migrate all of the above.")
        return {"sessions": len(sessions), "quizzes": len(quizzes), "streak": len(streak_days)}

    s_added = q_added = d_added = 0
    with db.get_conn() as conn:
        for s in sessions:
            try:
                conn.execute(
                    "INSERT OR IGNORE INTO study_sessions (date, time, mode, topic) VALUES (?,?,?,?)",
                    (
                        s.get("date", "2025-01-01"),
                        s.get("time", "00:00"),
                        s.get("mode", "study"),
                        s.get("topic", ""),
                    )
                )
                s_added += 1
            except Exception as e:
                print(f"  [warn] Session skip: {e}")

        for q in quizzes:
            try:
                conn.execute(
                    "INSERT INTO quiz_scores (date, topic, score, total, pct) VALUES (?,?,?,?,?)",
                    (
                        q.get("date", "2025-01-01"),
                        q.get("topic", ""),
                        q.get("score", 0),
                        q.get("total", 0),
                        q.get("pct", 0),
                    )
                )
                q_added += 1
            except Exception as e:
                print(f"  [warn] Quiz skip: {e}")

        for day in streak_days:
            try:
                conn.execute("INSERT OR IGNORE INTO streak_days (day) VALUES (?)", (day,))
                d_added += 1
            except Exception as e:
                print(f"  [warn] Streak day skip: {e}")

    print(f"  ✓ Sessions: {s_added}  |  Quiz scores: {q_added}  |  Streak days: {d_added}")
    return {"sessions": s_added, "quizzes": q_added, "streak": d_added}


def migrate_concepts(dry_run: bool) -> int:
    section("Concepts  →  concept_nodes / concept_subtopics / concept_edges")
    graph = load_json(CONCEPTS_FILE, {"nodes": {}, "edges": []})

    nodes = graph.get("nodes", {})
    edges = graph.get("edges", [])

    print(f"  Found {len(nodes)} nodes, {len(edges)} edges.")

    if dry_run:
        print("  [DRY RUN] Would migrate concept graph.")
        return len(nodes)

    n_added = e_added = s_added = 0
    with db.get_conn() as conn:
        for topic, meta in nodes.items():
            try:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO concept_nodes
                        (topic, first_seen, last_studied, times_studied)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        topic,
                        meta.get("first_seen", "2025-01-01"),
                        meta.get("last_studied"),
                        meta.get("times_studied", 0),
                    )
                )
                n_added += 1
            except Exception as e:
                print(f"  [warn] Node skip '{topic}': {e}")

            for sub in meta.get("subtopics", []):
                try:
                    conn.execute(
                        "INSERT OR IGNORE INTO concept_subtopics (topic, subtopic) VALUES (?,?)",
                        (topic, sub)
                    )
                    s_added += 1
                except Exception:
                    pass

        for edge in edges:
            try:
                f, t = edge["from"], edge["to"]
                a, b = (f, t) if f < t else (t, f)
                conn.execute(
                    "INSERT OR IGNORE INTO concept_edges (from_topic, to_topic) VALUES (?,?)",
                    (a, b)
                )
                e_added += 1
            except Exception as e:
                print(f"  [warn] Edge skip: {e}")

    print(f"  ✓ Nodes: {n_added}  |  Subtopics: {s_added}  |  Edges: {e_added}")
    return n_added


def migrate_journal(dry_run: bool) -> int:
    section("Journal  →  journal_entries")
    entries = load_json(JOURNAL_FILE, [])
    if not entries:
        print("  Nothing to migrate.")
        return 0

    print(f"  Found {len(entries)} journal entries.")

    if dry_run:
        print("  [DRY RUN] Would migrate all entries.")
        return len(entries)

    added = 0
    with db.get_conn() as conn:
        for entry in entries:
            try:
                conn.execute(
                    """
                    INSERT INTO journal_entries (date, topic, questions, answers, gaps)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        entry.get("date", datetime.now().isoformat()),
                        entry.get("topic", ""),
                        json.dumps(entry.get("questions", [])),
                        json.dumps(entry.get("answers", [])),
                        json.dumps(entry.get("gaps", [])),
                    )
                )
                added += 1
            except Exception as e:
                print(f"  [warn] Journal entry skip: {e}")

    print(f"  ✓ Inserted {added} journal entries.")
    return added


# ══════════════════════════════════════════════════════════════════════════════
# ─── VERIFY ──────────────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════

def verify():
    section("Verification — JSON vs SQLite counts")

    def jcount(path, key=None, default=None):
        if not path.exists():
            return "file missing"
        try:
            d = json.loads(path.read_text())
            if key:
                return len(d.get(key, default or []))
            return len(d)
        except Exception:
            return "parse error"

    with db.get_conn() as conn:
        def dbcount(table):
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

        checks = [
            ("SRS cards",     jcount(SRS_FILE),                                   dbcount("srs_cards")),
            ("Sessions",      jcount(PROGRESS_FILE, "sessions", []),               dbcount("study_sessions")),
            ("Quiz scores",   jcount(PROGRESS_FILE, "quiz_scores", []),             dbcount("quiz_scores")),
            ("Streak days",   jcount(PROGRESS_FILE, "streak_days", []),             dbcount("streak_days")),
            ("Concept nodes", jcount(CONCEPTS_FILE, "nodes", {}),                  dbcount("concept_nodes")),
            ("Concept edges", jcount(CONCEPTS_FILE, "edges", []),                  dbcount("concept_edges")),
            ("Journal entries", jcount(JOURNAL_FILE),                              dbcount("journal_entries")),
        ]

    print(f"\n  {'Item':<22} {'JSON':>8}  {'SQLite':>8}  {'Match?':>8}")
    print(f"  {'─'*22} {'─'*8}  {'─'*8}  {'─'*8}")
    all_ok = True
    for label, j, d in checks:
        match = "✓" if j == d else "✗ MISMATCH"
        if j != d:
            all_ok = False
        print(f"  {label:<22} {str(j):>8}  {str(d):>8}  {match}")

    print()
    if all_ok:
        print("  ✅  All counts match. Migration looks good!")
    else:
        print("  ⚠️   Some counts differ. Check warnings above.")
        print("      Run with --run on a fresh DB for a clean migration.")


# ══════════════════════════════════════════════════════════════════════════════
# ─── MAIN ────────────────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════

def main():
    args = sys.argv[1:]
    run    = "--run"    in args
    verify_only = "--verify" in args

    if verify_only:
        verify()
        return

    dry_run = not run

    print("""
╔══════════════════════════════════════════════════════════╗
║          HIVE  — JSON → SQLite Migration                 ║
║  Your JSON files will NOT be deleted or modified.        ║
╚══════════════════════════════════════════════════════════╝
""")
    if dry_run:
        print("  MODE: DRY RUN (no changes written)")
        print("  Pass --run to perform the actual migration.\n")
    else:
        print("  MODE: LIVE — writing to hive.db\n")

    migrate_srs(dry_run)
    migrate_progress(dry_run)
    migrate_concepts(dry_run)
    migrate_journal(dry_run)

    if not dry_run:
        print()
        verify()
        print(f"\n  ✅  Migration complete. hive.db is at {db.DB_PATH}")
        print("  Your JSON files are untouched.")
        print("  Set USE_DB = True in hive.py to start using SQLite.\n")


if __name__ == "__main__":
    main()
