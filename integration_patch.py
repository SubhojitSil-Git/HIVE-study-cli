"""
integration_patch.py
════════════════════
This file is NOT meant to be imported.
It shows you EXACTLY which lines to add/change in hive.py.

Each section is labelled with the location in hive.py.
Copy-paste the relevant blocks into your file.
"""


# ══════════════════════════════════════════════════════════════════════════════
# CHANGE 1 — Add near the top of hive.py, after the existing imports
# ══════════════════════════════════════════════════════════════════════════════

import db  # noqa: F401  (add db.py to the same directory as hive.py)

# ── Toggle this flag to switch storage backends ────────────────────────────
USE_DB = False   # ← set True once you've run: python3 migrate.py --run


# ══════════════════════════════════════════════════════════════════════════════
# CHANGE 2 — Replace add_srs_cards()
# Location: around line 101 in hive.py
# Keep the original function but rename it _json_add_srs_cards, then wrap it.
# ══════════════════════════════════════════════════════════════════════════════

def _json_add_srs_cards(topic, cards):           # ← RENAME original to this
    """ORIGINAL JSON implementation — do not touch."""
    data = _load_srs()
    today_str = __import__('datetime').date.today().isoformat()
    added = 0
    for card in cards:
        key = f"{topic}::{card['front'][:60]}"
        if key not in data:
            data[key] = {
                "topic": topic, "front": card["front"], "back": card["back"],
                "interval": 1, "ef": 2.5, "reps": 0,
                "due": today_str, "added": today_str,
            }
            added += 1
    _save_srs(data)
    return added


def add_srs_cards(topic, cards):                  # ← NEW wrapper (same name)
    if USE_DB:
        return db.add_srs_cards(topic, cards)
    return _json_add_srs_cards(topic, cards)


# ══════════════════════════════════════════════════════════════════════════════
# CHANGE 3 — Replace get_due_cards()
# Location: around line 123 in hive.py
# ══════════════════════════════════════════════════════════════════════════════

def _json_get_due_cards():                        # ← RENAME original to this
    data = _load_srs()
    today = __import__('datetime').date.today().isoformat()
    return [v for v in data.values() if v.get("due", "9999") <= today]


def get_due_cards():                              # ← NEW wrapper
    if USE_DB:
        return db.get_due_cards()
    return _json_get_due_cards()


# ══════════════════════════════════════════════════════════════════════════════
# CHANGE 4 — Replace update_srs_card()
# Location: around line 128 in hive.py
# ══════════════════════════════════════════════════════════════════════════════

def _json_update_srs_card(front, topic, quality):  # ← RENAME original
    """SM-2 — original JSON implementation."""
    data = _load_srs()
    key = next((k for k in data if data[k]["front"] == front
                and data[k]["topic"] == topic), None)
    if not key:
        return
    card = data[key]
    ef   = card["ef"]
    reps = card["reps"]

    if quality >= 3:
        if reps == 0:
            interval = 1
        elif reps == 1:
            interval = 6
        else:
            interval = round(card["interval"] * ef)
        reps += 1
        ef = max(1.3, ef + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
        card["due"] = (__import__('datetime').date.today()
                       + __import__('datetime').timedelta(days=interval)).isoformat()
    else:
        # SM-2: reset; due today so card reappears in the same session.
        interval = 1
        reps     = 0
        card["due"] = __import__('datetime').date.today().isoformat()

    card["interval"]     = interval
    card["ef"]           = round(ef, 2)
    card["reps"]         = reps
    card["last_quality"] = quality
    data[key] = card
    _save_srs(data)


def update_srs_card(front, topic, quality):        # ← NEW wrapper
    if USE_DB:
        return db.update_srs_card(front, topic, quality)
    return _json_update_srs_card(front, topic, quality)


# ══════════════════════════════════════════════════════════════════════════════
# CHANGE 5 — Replace log_session()
# Location: around line 174 in hive.py
# ══════════════════════════════════════════════════════════════════════════════

def _json_log_session(mode, topic=""):             # ← RENAME original
    prog = _load_progress()
    today = __import__('datetime').date.today().isoformat()
    now = __import__('datetime').datetime.now().strftime("%H:%M")
    prog["sessions"].append({"date": today, "mode": mode, "topic": topic, "time": now})
    if mode not in prog["topics"]:
        prog["topics"][mode] = []
    if topic:
        prog["topics"][mode].append(topic)
    if today not in prog["streak_days"]:
        prog["streak_days"].append(today)
        prog["streak_days"] = sorted(set(prog["streak_days"]))[-365:]
    _save_progress(prog)


def log_session(mode, topic=""):                   # ← NEW wrapper
    if USE_DB:
        return db.log_session(mode, topic)
    return _json_log_session(mode, topic)


# ══════════════════════════════════════════════════════════════════════════════
# CHANGE 6 — Replace get_streak()
# Location: around line 187 in hive.py
# ══════════════════════════════════════════════════════════════════════════════

def _json_get_streak():                            # ← RENAME original
    prog = _load_progress()
    days = sorted(prog.get("streak_days", []))
    if not days:
        return 0
    streak, today = 1, __import__('datetime').date.today()
    last = __import__('datetime').date.fromisoformat(days[-1])
    if (today - last).days > 1:
        return 0
    for i in range(len(days) - 2, -1, -1):
        d1 = __import__('datetime').date.fromisoformat(days[i + 1])
        d2 = __import__('datetime').date.fromisoformat(days[i])
        if (d1 - d2).days == 1:
            streak += 1
        else:
            break
    return streak


def get_streak():                                  # ← NEW wrapper
    if USE_DB:
        return db.get_streak()
    return _json_get_streak()


# ══════════════════════════════════════════════════════════════════════════════
# CHANGE 7 — Replace log_quiz_score()
# Location: around line 205 in hive.py
# ══════════════════════════════════════════════════════════════════════════════

def _json_log_quiz_score(topic, score, total):     # ← RENAME original
    prog = _load_progress()
    prog["quiz_scores"].append({
        "date": __import__('datetime').date.today().isoformat(),
        "topic": topic, "score": score, "total": total,
        "pct": round(score / total * 100) if total else 0
    })
    _save_progress(prog)


def log_quiz_score(topic, score, total):           # ← NEW wrapper
    if USE_DB:
        return db.log_quiz_score(topic, score, total)
    return _json_log_quiz_score(topic, score, total)


# ══════════════════════════════════════════════════════════════════════════════
# CHANGE 8 — Replace add_concept()
# Location: around line 231 in hive.py
# ══════════════════════════════════════════════════════════════════════════════

def _json_add_concept(topic, subtopics=None, links=None):  # ← RENAME original
    graph = _load_concepts()
    today = __import__('datetime').date.today().isoformat()
    if topic not in graph["nodes"]:
        graph["nodes"][topic] = {"first_seen": today, "times_studied": 0, "subtopics": []}
    graph["nodes"][topic]["times_studied"] += 1
    graph["nodes"][topic]["last_studied"]   = today
    if subtopics:
        for s in subtopics:
            if s not in graph["nodes"][topic]["subtopics"]:
                graph["nodes"][topic]["subtopics"].append(s)
    if links:
        for linked in links:
            edge = {"from": topic,  "to": linked}
            rev  = {"from": linked, "to": topic}
            if edge not in graph["edges"] and rev not in graph["edges"]:
                graph["edges"].append(edge)
    _save_concepts(graph)


def add_concept(topic, subtopics=None, links=None):        # ← NEW wrapper
    if USE_DB:
        return db.add_concept(topic, subtopics, links)
    return _json_add_concept(topic, subtopics, links)


# ══════════════════════════════════════════════════════════════════════════════
# CHANGE 9 — Replace add_journal_entry()
# Location: around line 289 in hive.py
# ══════════════════════════════════════════════════════════════════════════════

def _json_add_journal_entry(topic, recall_questions, answers, gaps):  # ← RENAME
    journal = _load_journal()
    journal.append({
        "date": __import__('datetime').datetime.now().isoformat(),
        "topic": topic, "questions": recall_questions,
        "answers": answers, "gaps": gaps,
    })
    _save_journal(journal)


def add_journal_entry(topic, recall_questions, answers, gaps):        # ← NEW wrapper
    if USE_DB:
        return db.save_journal_entry(topic, recall_questions, answers, gaps)
    return _json_add_journal_entry(topic, recall_questions, answers, gaps)


# ══════════════════════════════════════════════════════════════════════════════
# CHANGE 10 (OPTIONAL) — dual-write mode
# If you want BOTH JSON and SQLite to stay in sync during the transition,
# use this pattern instead of the if/else pattern above:
# ══════════════════════════════════════════════════════════════════════════════

def log_session_DUAL(mode, topic=""):
    """Writes to BOTH backends simultaneously. Good for transition period."""
    _json_log_session(mode, topic)    # always keep JSON up to date
    if USE_DB:
        db.log_session(mode, topic)   # also write to SQLite

# Apply the same DUAL pattern to any function you want during transition.


# ══════════════════════════════════════════════════════════════════════════════
# RENAME GUIDE — internal helpers
# ══════════════════════════════════════════════════════════════════════════════
#
# Also rename these purely internal helpers so they don't clash with wrappers:
#
#   load_srs()      → _load_srs()
#   save_srs()      → _save_srs()
#   load_progress() → _load_progress()
#   save_progress() → _save_progress()
#   load_concepts() → _load_concepts()
#   save_concepts() → _save_concepts()
#   load_journal()  → _load_journal()
#   save_journal()  → _save_journal()
#
# These are only ever called inside their own section, so the rename is safe.
# show_concept_graph() and show_journal() call load_concepts()/load_journal()
# — update those two calls to use the renamed versions.
