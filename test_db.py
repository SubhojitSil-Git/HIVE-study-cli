#!/usr/bin/env python3
"""
test_db.py — Automated test suite for db.py
Run with: python3 test_db.py

Tests every function in isolation using a TEMP database (never touches hive.db).
Safe to run at any time on your live system.
"""

import sys
import os
import tempfile
import json
from pathlib import Path
from datetime import date, timedelta

# ── Redirect db to a temp file BEFORE importing db ───────────────────────────
# db.py reads HIVE_DB at import time, so setting it here guarantees the real
# hive.db is never opened, even during the auto-init call inside db.py.
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["HIVE_DB"] = _tmp.name

import db
db.init_db()  # ensure schema exists in the temp file

# ─────────────────────────────────────────────────────────────────────────────
PASS = 0
FAIL = 0

def check(label: str, condition: bool, detail: str = ""):
    global PASS, FAIL
    if condition:
        print(f"  ✓  {label}")
        PASS += 1
    else:
        print(f"  ✗  {label}  {detail}")
        FAIL += 1

def section(title: str):
    print(f"\n{'═'*60}")
    print(f"  {title}")
    print(f"{'═'*60}")


# ══════════════════════════════════════════════════════════════════════════════
# ─── SRS TESTS ───────────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
section("SRS Cards")

cards = [
    {"front": "What is Big-O?",  "back": "Asymptotic complexity"},
    {"front": "What is a heap?", "back": "Complete binary tree with heap property"},
]
added = db.add_srs_cards("DSA", cards)
check("add_srs_cards() returns correct count", added == 2, f"got {added}")

# Duplicate insert — should be skipped
added2 = db.add_srs_cards("DSA", cards)
check("add_srs_cards() skips duplicates", added2 == 0, f"got {added2}")

due = db.get_due_cards()
check("get_due_cards() returns cards due today", len(due) == 2, f"got {len(due)}")
check("get_due_cards() returns dicts with 'front' key", "front" in due[0])

# Update one card with quality 5 (perfect) — should push due date forward
db.update_srs_card("What is Big-O?", "DSA", 5)
due_after = db.get_due_cards()
check("update_srs_card() reduces due count after perfect review",
      len(due_after) < 2, f"still {len(due_after)} due")

# Update with quality 0 (blackout) — SM-2 resets interval to 1 (due tomorrow)
db.update_srs_card("What is a heap?", "DSA", 0)
with db.get_conn() as conn:
    card = conn.execute(
        "SELECT interval, reps FROM srs_cards WHERE front='What is a heap?'"
    ).fetchone()
check("update_srs_card() resets interval to 1 after quality=0",
      card["interval"] == 1, f"interval={card['interval']}")
check("update_srs_card() resets reps to 0 after quality=0",
      card["reps"] == 0, f"reps={card['reps']}")

# Non-existent card update — should not crash
try:
    db.update_srs_card("DOES NOT EXIST", "DSA", 3)
    check("update_srs_card() handles missing card gracefully", True)
except Exception as e:
    check("update_srs_card() handles missing card gracefully", False, str(e))


# ══════════════════════════════════════════════════════════════════════════════
# ─── SESSION & STREAK TESTS ──────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
section("Sessions & Streak")

db.log_session("study", "Binary Search Trees")
db.log_session("quiz",  "Sorting Algorithms")

with db.get_conn() as conn:
    n = conn.execute("SELECT COUNT(*) FROM study_sessions").fetchone()[0]
check("log_session() inserts rows", n == 2, f"got {n}")

streak = db.get_streak()
check("get_streak() returns >= 1 after logging sessions", streak >= 1, f"got {streak}")

# Log same session again — streak days should NOT duplicate
db.log_session("study", "Graphs")
streak2 = db.get_streak()
check("get_streak() deduplicates today's streak day", streak2 == streak, f"{streak} → {streak2}")


# ══════════════════════════════════════════════════════════════════════════════
# ─── QUIZ SCORE TESTS ────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
section("Quiz Scores")

db.log_quiz_score("Sorting", 8, 10)
db.log_quiz_score("Graphs",  5, 5)

with db.get_conn() as conn:
    rows = conn.execute("SELECT * FROM quiz_scores").fetchall()
check("log_quiz_score() inserts 2 rows", len(rows) == 2, f"got {len(rows)}")
check("log_quiz_score() calculates pct correctly",
      rows[0]["pct"] == 80, f"got {rows[0]['pct']}")
check("log_quiz_score() handles 100% score",
      rows[1]["pct"] == 100, f"got {rows[1]['pct']}")


# ══════════════════════════════════════════════════════════════════════════════
# ─── CONCEPT GRAPH TESTS ─────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
section("Concept Graph")

db.add_concept("Recursion", subtopics=["base case", "call stack"],
               links=["Dynamic Programming", "Tree Traversal"])
db.add_concept("Dynamic Programming", subtopics=["memoization", "tabulation"],
               links=["Recursion"])

graph = db.load_concepts()
check("add_concept() creates nodes",
      "Recursion" in graph["nodes"] and "Dynamic Programming" in graph["nodes"])
check("add_concept() records subtopics",
      "base case" in graph["nodes"]["Recursion"]["subtopics"])
check("add_concept() records edges (no duplicates)",
      len(graph["edges"]) == 2, f"got {len(graph['edges'])} edges (expected 2: DP↔Recursion, Recursion↔TreeTraversal)")

# Revisit a concept — times_studied should increment
db.add_concept("Recursion")
graph2 = db.load_concepts()
check("add_concept() increments times_studied",
      graph2["nodes"]["Recursion"]["times_studied"] == 2,
      f"got {graph2['nodes']['Recursion']['times_studied']}")


# ══════════════════════════════════════════════════════════════════════════════
# ─── JOURNAL TESTS ───────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
section("Journal")

db.save_journal_entry(
    topic="Binary Trees",
    recall_questions=["What is height?", "What is a leaf node?"],
    answers=["Max depth from root", "Node with no children"],
    gaps=["AVL rotations", "Red-black tree properties"]
)
db.add_journal_entry(  # test alias
    topic="Graphs",
    recall_questions=["DFS vs BFS?"],
    answers=["Stack vs Queue"],
    gaps=[]
)

journal = db.load_journal()
check("save_journal_entry() stores entry", len(journal) == 2, f"got {len(journal)}")
check("journal entry has correct topic", journal[0]["topic"] == "Binary Trees")
check("journal entry deserializes gaps as list", isinstance(journal[0]["gaps"], list))
check("journal entry gaps correct", "AVL rotations" in journal[0]["gaps"])
check("add_journal_entry() alias works", journal[1]["topic"] == "Graphs")
check("journal entry with empty gaps stores []", journal[1]["gaps"] == [])


# ══════════════════════════════════════════════════════════════════════════════
# ─── UTILITY TESTS ───────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
section("Utility Functions")

summary = db.get_progress_summary()
check("get_progress_summary() returns sessions list", isinstance(summary["sessions"], list))
check("get_progress_summary() returns quiz_scores list", isinstance(summary["quiz_scores"], list))
check("get_progress_summary() returns streak_days list", isinstance(summary["streak_days"], list))
check("get_progress_summary() returns topics dict", isinstance(summary["topics"], dict))

stats = db.db_stats()
check("db_stats() returns non-empty string", len(stats) > 10)


# ══════════════════════════════════════════════════════════════════════════════
# ─── RESULTS ─────────────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
print(f"\n{'═'*60}")
total = PASS + FAIL
print(f"  Results: {PASS}/{total} passed", end="")
if FAIL == 0:
    print("  ✅  All tests passed — db.py is ready to use!")
else:
    print(f"\n  ❌  {FAIL} test(s) failed. Check output above.")
print(f"{'═'*60}\n")

# Clean up temp file
Path(_tmp.name).unlink(missing_ok=True)

sys.exit(0 if FAIL == 0 else 1)
