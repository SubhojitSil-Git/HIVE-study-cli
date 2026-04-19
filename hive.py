#!/usr/bin/env python3
"""
Hive — MIT-Grade Academic Weapon & Agent
Powered by gemma4:e4b + huihui coder via Ollama

Modes: study | explain | quiz | feynman | pset | exam | jp | research | code | mext
"""

import os
import sys
import re
import json
import math
import subprocess
import shutil
import traceback
import readline
import time
from pathlib import Path
from datetime import datetime, date, timedelta
from collections import defaultdict
import requests

# ── SQLite backend toggle ─────────────────────────────────────────────────────
USE_DB = True   # set True after running: python3 migrate.py --run

# ── db import: graceful fallback so hive.py runs even without db.py ──────────
try:
    import db as _db
    _DB_AVAILABLE = True
except ImportError:
    _DB_AVAILABLE = False
    USE_DB = False  # force JSON if db.py is missing

# Convenience alias used throughout
def _use_db():
    return USE_DB and _DB_AVAILABLE


# ─── PATHS & CONFIG ──────────────────────────────────────────────────────────
OLLAMA_URL    = "http://localhost:11434/api/chat"
MODEL_DEFAULT = "gemma4:e4b"
MODEL_CODER   = "huihui_ai/qwen2.5-coder-abliterate"
MAX_TOKENS    = 8192

HOME          = Path.home()
NOTES_DIR     = HOME / "hive_notes"
FLASH_DIR     = HOME / "hive_flashcards"
SRS_FILE      = HOME / ".hive_srs.json"
SESSION_FILE  = HOME / ".hive_session.json"
JOURNAL_FILE  = HOME / ".hive_journal.json"
CONCEPTS_FILE = HOME / ".hive_concepts.json"
PROGRESS_FILE = HOME / ".hive_progress.json"

for _d in [NOTES_DIR, FLASH_DIR]:
    _d.mkdir(exist_ok=True)

# ─── ANSI ─────────────────────────────────────────────────────────────────────
R   = "\033[0m"
B   = "\033[1m"
DIM = "\033[2m"
U   = "\033[4m"
C = {
    "pink":   "\033[38;5;213m",
    "blue":   "\033[38;5;111m",
    "green":  "\033[38;5;114m",
    "yellow": "\033[38;5;221m",
    "red":    "\033[38;5;203m",
    "gray":   "\033[38;5;245m",
    "cyan":   "\033[38;5;117m",
    "orange": "\033[38;5;215m",
    "purple": "\033[38;5;183m",
    "teal":   "\033[38;5;87m",
    "white":  "\033[38;5;255m",
}

def p(color, *args, **kwargs):
    print(f"{C[color]}{' '.join(str(a) for a in args)}{R}", **kwargs)

def divider(char="─", color="gray", width=62):
    p(color, char * width)

def banner(cwd):
    os.system("clear")
    today   = date.today()
    srs_due = len(get_due_cards())
    streak  = get_streak()
    notes_n = len(list(NOTES_DIR.glob("*.md")))
    print(f"""
{C['pink']}{B}  ██╗  ██╗██╗██╗   ██╗███████╗
  ██║  ██║██║██║   ██║██╔════╝
  ███████║██║██║   ██║█████╗
  ██╔══██║██║╚██╗ ██╔╝██╔══╝
  ██║  ██║██║ ╚████╔╝ ███████╗
  ╚═╝  ╚═╝╚═╝  ╚═══╝  ╚══════╝{R}
{C['gray']}  MIT-Grade Academic Weapon · {today.strftime('%a %d %b %Y')} · {cwd}{R}
{C['yellow']}  🔥 Streak: {streak} days  {C['cyan']}📚 SRS Due: {srs_due} cards  {C['green']}📁 Notes: {notes_n}{R}
""")
    p("gray", "  study: | explain: | quiz: | feynman: | pset: | exam: | jp: | research: | code: | mext:")
    p("gray", "  review | notes | flashcards | progress | graph | journal | help")
    print()


# ══════════════════════════════════════════════════════════════════════════════
# ─── SPACED REPETITION SYSTEM (SRS) ──────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def _load_srs():
    if SRS_FILE.exists():
        try:
            return json.loads(SRS_FILE.read_text())
        except Exception:
            pass
    return {}

def _save_srs(data):
    SRS_FILE.write_text(json.dumps(data, indent=2))

def _json_add_srs_cards(topic, cards):
    """Add cards to SRS. cards = list of {front, back}"""
    data      = _load_srs()
    today_str = date.today().isoformat()
    added     = 0
    for card in cards:
        key = f"{topic}::{card['front'][:60]}"
        if key not in data:
            data[key] = {
                "topic":    topic,
                "front":    card["front"],
                "back":     card["back"],
                "interval": 1,
                "ef":       2.5,
                "reps":     0,
                "due":      today_str,
                "added":    today_str,
            }
            added += 1
    _save_srs(data)
    return added

def add_srs_cards(topic, cards):
    if _use_db():
        return _db.add_srs_cards(topic, cards)
    return _json_add_srs_cards(topic, cards)

def _json_get_due_cards():
    data  = _load_srs()
    today = date.today().isoformat()
    return [v for v in data.values() if v.get("due", "9999") <= today]

def get_due_cards():
    if _use_db():
        return _db.get_due_cards()
    return _json_get_due_cards()

def _json_update_srs_card(front, topic, quality):
    """SM-2 algorithm. quality: 0-5 (0=blackout, 3=ok, 5=perfect)"""
    data = _load_srs()
    key  = next((k for k in data if data[k]["front"] == front and data[k]["topic"] == topic), None)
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
        card["due"] = (date.today() + timedelta(days=interval)).isoformat()
    else:
        interval    = 1
        reps        = 0
        card["due"] = date.today().isoformat()

    card["interval"]     = interval
    card["ef"]           = round(ef, 2)
    card["reps"]         = reps
    card["last_quality"] = quality
    data[key] = card
    _save_srs(data)

def update_srs_card(front, topic, quality):
    if _use_db():
        return _db.update_srs_card(front, topic, quality)
    return _json_update_srs_card(front, topic, quality)


# ══════════════════════════════════════════════════════════════════════════════
# ─── STREAK & PROGRESS TRACKING ──────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def _load_progress():
    if PROGRESS_FILE.exists():
        try:
            return json.loads(PROGRESS_FILE.read_text())
        except Exception:
            pass
    return {"sessions": [], "topics": {}, "quiz_scores": [], "jp_words": [], "streak_days": []}

def _save_progress(data):
    PROGRESS_FILE.write_text(json.dumps(data, indent=2))

def _json_log_session(mode, topic=""):
    prog  = _load_progress()
    today = date.today().isoformat()
    prog["sessions"].append({
        "date": today, "mode": mode, "topic": topic,
        "time": datetime.now().strftime("%H:%M"),
    })
    if mode not in prog["topics"]:
        prog["topics"][mode] = []
    if topic:
        prog["topics"][mode].append(topic)
    if today not in prog["streak_days"]:
        prog["streak_days"].append(today)
        prog["streak_days"] = sorted(set(prog["streak_days"]))[-365:]
    _save_progress(prog)

def log_session(mode, topic=""):
    if _use_db():
        return _db.log_session(mode, topic)
    return _json_log_session(mode, topic)

def _json_get_streak():
    prog = _load_progress()
    days = sorted(prog.get("streak_days", []))
    if not days:
        return 0
    streak = 1
    today  = date.today()
    last   = date.fromisoformat(days[-1])
    if (today - last).days > 1:
        return 0
    for i in range(len(days) - 2, -1, -1):
        d1 = date.fromisoformat(days[i + 1])
        d2 = date.fromisoformat(days[i])
        if (d1 - d2).days == 1:
            streak += 1
        else:
            break
    return streak

def get_streak():
    if _use_db():
        return _db.get_streak()
    return _json_get_streak()

def _json_log_quiz_score(topic, score, total):
    prog = _load_progress()
    prog["quiz_scores"].append({
        "date":  date.today().isoformat(),
        "topic": topic,
        "score": score,
        "total": total,
        "pct":   round(score / total * 100) if total else 0,
    })
    _save_progress(prog)

def log_quiz_score(topic, score, total):
    if _use_db():
        return _db.log_quiz_score(topic, score, total)
    return _json_log_quiz_score(topic, score, total)


# ══════════════════════════════════════════════════════════════════════════════
# ─── CONCEPT GRAPH ───────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def _load_concepts():
    if CONCEPTS_FILE.exists():
        try:
            return json.loads(CONCEPTS_FILE.read_text())
        except Exception:
            pass
    return {"nodes": {}, "edges": []}

def _save_concepts(data):
    CONCEPTS_FILE.write_text(json.dumps(data, indent=2))

def _json_add_concept(topic, subtopics=None, links=None):
    graph = _load_concepts()
    today = date.today().isoformat()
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
            edge = {"from": topic, "to": linked}
            rev  = {"from": linked, "to": topic}
            if edge not in graph["edges"] and rev not in graph["edges"]:
                graph["edges"].append(edge)
    _save_concepts(graph)

def add_concept(topic, subtopics=None, links=None):
    if _use_db():
        return _db.add_concept(topic, subtopics, links)
    return _json_add_concept(topic, subtopics, links)

def load_concepts():
    """Public loader that respects USE_DB."""
    if _use_db():
        return _db.load_concepts()
    return _load_concepts()

def show_concept_graph():
    graph = load_concepts()
    nodes = graph.get("nodes", {})
    edges = graph.get("edges", [])
    if not nodes:
        p("gray", "  No concepts tracked yet. Use study: to start building your graph.")
        return
    p("teal", f"\n  Concept Graph ({len(nodes)} topics, {len(edges)} connections)")
    divider(color="teal")
    sorted_nodes = sorted(nodes.items(), key=lambda x: x[1].get("times_studied", 0), reverse=True)
    for topic, meta in sorted_nodes[:20]:
        times = meta.get("times_studied", 0)
        last  = meta.get("last_studied", "?")
        subs  = meta.get("subtopics", [])
        bar   = "█" * min(times, 10)
        p("cyan", f"  {topic}")
        p("gray",  f"    {bar} studied {times}x · last: {last}")
        if subs:
            p("gray", f"    └─ {', '.join(subs[:5])}")
        connected = [
            e["to"] if e["from"] == topic else e["from"]
            for e in edges if topic in (e["from"], e["to"])
        ]
        if connected:
            p("purple", f"    ↔  {', '.join(list(set(connected))[:4])}")
    print()


# ══════════════════════════════════════════════════════════════════════════════
# ─── ACTIVE RECALL JOURNAL ───────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def _load_journal():
    if JOURNAL_FILE.exists():
        try:
            return json.loads(JOURNAL_FILE.read_text())
        except Exception:
            pass
    return []

def _save_journal(data):
    JOURNAL_FILE.write_text(json.dumps(data, indent=2))

def _json_add_journal_entry(topic, recall_questions, answers, gaps):
    journal = _load_journal()
    journal.append({
        "date":      datetime.now().isoformat(),
        "topic":     topic,
        "questions": recall_questions,
        "answers":   answers,
        "gaps":      gaps,
    })
    _save_journal(journal)

def add_journal_entry(topic, recall_questions, answers, gaps):
    if _use_db():
        return _db.save_journal_entry(topic, recall_questions, answers, gaps)
    return _json_add_journal_entry(topic, recall_questions, answers, gaps)

def load_journal():
    """Public loader that respects USE_DB."""
    if _use_db():
        return _db.load_journal()
    return _load_journal()

def show_journal(last_n=5):
    journal = load_journal()
    if not journal:
        p("gray", "  No journal entries yet.")
        return
    entries = journal[-last_n:]
    p("purple", f"\n  Active Recall Journal (last {len(entries)} entries)")
    divider(color="purple")
    for e in reversed(entries):
        dt   = e.get("date", "?")[:16].replace("T", " ")
        gaps = e.get("gaps", [])
        p("yellow", f"  [{dt}] {e.get('topic', '?')}")
        if gaps:
            p("red", f"  Gaps: {', '.join(gaps)}")
        print()


# ══════════════════════════════════════════════════════════════════════════════
# ─── TOOLS ───────────────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
TOOLS = [
    # ── File ops
    {"type":"function","function":{"name":"read_file","description":"Read a file with line numbers. Always read before editing.","parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}},
    {"type":"function","function":{"name":"write_file","description":"Create or overwrite a file.","parameters":{"type":"object","properties":{"path":{"type":"string"},"content":{"type":"string"}},"required":["path","content"]}}},
    {"type":"function","function":{"name":"edit_file","description":"Replace exact unique string in file.","parameters":{"type":"object","properties":{"path":{"type":"string"},"old_str":{"type":"string"},"new_str":{"type":"string"}},"required":["path","old_str","new_str"]}}},
    {"type":"function","function":{"name":"run_command","description":"Run a shell command.","parameters":{"type":"object","properties":{"command":{"type":"string"},"cwd":{"type":"string"}},"required":["command"]}}},
    {"type":"function","function":{"name":"list_dir","description":"List files and folders.","parameters":{"type":"object","properties":{"path":{"type":"string"},"recursive":{"type":"boolean"}}}}},
    {"type":"function","function":{"name":"search_code","description":"Grep for text/pattern in files.","parameters":{"type":"object","properties":{"pattern":{"type":"string"},"path":{"type":"string"},"file_pattern":{"type":"string"}},"required":["pattern"]}}},
    {"type":"function","function":{"name":"delete_file","description":"Delete a file.","parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}},
    {"type":"function","function":{"name":"create_dir","description":"Create directory.","parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}},
    # ── Web
    {"type":"function","function":{"name":"web_search","description":"Search the web. Returns titles, URLs, abstracts.","parameters":{"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}}},
    {"type":"function","function":{"name":"fetch_page","description":"Fetch full text of a URL. Use after web_search to read articles/papers/docs.","parameters":{"type":"object","properties":{"url":{"type":"string"}},"required":["url"]}}},
    # ── Notes
    {"type":"function","function":{"name":"save_note","description":"Save markdown note to ~/hive_notes/.","parameters":{"type":"object","properties":{"title":{"type":"string"},"content":{"type":"string"}},"required":["title","content"]}}},
    {"type":"function","function":{"name":"list_notes","description":"List all saved notes.","parameters":{"type":"object","properties":{}}}},
    {"type":"function","function":{"name":"read_note","description":"Read a note by title.","parameters":{"type":"object","properties":{"title":{"type":"string"}},"required":["title"]}}},
    {"type":"function","function":{"name":"search_notes","description":"Search notes for keyword.","parameters":{"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}}},
    # ── SRS Flashcards
    {"type":"function","function":{"name":"make_flashcards","description":"Save Anki-compatible flashcards AND add to SRS scheduler.","parameters":{"type":"object","properties":{"topic":{"type":"string"},"cards":{"type":"array","items":{"type":"object","properties":{"front":{"type":"string"},"back":{"type":"string"}}}}},"required":["topic","cards"]}}},
    # ── Academic
    {"type":"function","function":{"name":"save_recall_session","description":"Save active recall Q&A session after studying.","parameters":{"type":"object","properties":{"topic":{"type":"string"},"questions":{"type":"array","items":{"type":"string"}},"answers":{"type":"array","items":{"type":"string"}},"gaps":{"type":"array","items":{"type":"string"}}},"required":["topic","questions","answers","gaps"]}}},
    {"type":"function","function":{"name":"add_concept_links","description":"Add topic to concept graph with subtopics and connections to other topics.","parameters":{"type":"object","properties":{"topic":{"type":"string"},"subtopics":{"type":"array","items":{"type":"string"}},"links":{"type":"array","items":{"type":"string"}}},"required":["topic"]}}},
    {"type":"function","function":{"name":"log_quiz_result","description":"Log a quiz score to progress tracker.","parameters":{"type":"object","properties":{"topic":{"type":"string"},"score":{"type":"number"},"total":{"type":"number"}},"required":["topic","score","total"]}}},
    # ── Utils
    {"type":"function","function":{"name":"math_eval","description":"Evaluate math expression safely.","parameters":{"type":"object","properties":{"expression":{"type":"string"}},"required":["expression"]}}},
    {"type":"function","function":{"name":"open_file","description":"Open file or URL with xdg-open.","parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}},
    {"type":"function","function":{"name":"done","description":"Signal task complete.","parameters":{"type":"object","properties":{"summary":{"type":"string"}},"required":["summary"]}}},
]

TOOL_NAMES = {t["function"]["name"] for t in TOOLS}


# ══════════════════════════════════════════════════════════════════════════════
# ─── TOOL EXECUTOR ───────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def execute_tool(name, args, cwd):
    try:
        # ── File ops
        if name == "read_file":
            path_str = args.get("path", "")
            if not path_str:
                return "Error: read_file requires a 'path' argument."
            path = Path(path_str)
            if not path.is_absolute(): path = cwd / path
            if not path.exists(): return f"Error: File not found: {path}"
            content = path.read_text(encoding="utf-8", errors="replace")
            lines   = content.split("\n")
            return f"[{path}] ({len(lines)} lines)\n" + "\n".join(f"{i+1:4}| {l}" for i, l in enumerate(lines))

        elif name == "write_file":
            path_str = args.get("path", "")
            if not path_str:
                return "Error: write_file requires a 'path' argument."
            path = Path(path_str)
            if not path.is_absolute(): path = cwd / path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(args.get("content", ""), encoding="utf-8")
            return f"Written: {path}"

        elif name == "edit_file":
            path_str = args.get("path", "")
            if not path_str:
                return "Error: edit_file requires a 'path' argument."
            path = Path(path_str)
            if not path.is_absolute(): path = cwd / path
            if not path.exists(): return f"Error: File not found: {path}"
            content = path.read_text(encoding="utf-8")
            old = args.get("old_str", "")
            new = args.get("new_str", "")
            if not old:
                return "Error: edit_file requires an 'old_str' argument."
            if old not in content:
                return f"Error: String not found in {path}"
            if content.count(old) > 1:
                return f"Error: String appears {content.count(old)} times — be more specific."
            path.write_text(content.replace(old, new, 1), encoding="utf-8")
            return f"Edited {path}"

        elif name == "run_command":
            cmd = args.get("command", "")
            if not cmd:
                return "Error: run_command requires a 'command' argument."
            run_cwd = args.get("cwd", str(cwd))
            result  = subprocess.run(
                cmd, shell=True, capture_output=True, text=True,
                cwd=run_cwd, timeout=120,
            )
            parts = []
            if result.stdout.strip(): parts.append(result.stdout.strip())
            if result.stderr.strip(): parts.append(f"[stderr]\n{result.stderr.strip()}")
            return "\n".join(parts) if parts else "(no output)"

        elif name == "list_dir":
            path = Path(args.get("path", str(cwd)))
            if not path.is_absolute(): path = cwd / path
            if not path.exists(): return f"Error: Not found: {path}"
            if args.get("recursive", False):
                r = subprocess.run(
                    f"find '{path}' -not -path '*/.git/*' -not -path '*/node_modules/*'"
                    f" -not -path '*/__pycache__/*' | sort",
                    shell=True, capture_output=True, text=True,
                )
                return r.stdout.strip() or "(empty)"
            items = sorted(path.iterdir(), key=lambda x: (x.is_file(), x.name))
            return "\n".join(
                f"{'[D]' if i.is_dir() else '[F]'} {i.name}"
                f"{f' ({i.stat().st_size}B)' if i.is_file() else ''}"
                for i in items
            ) or "(empty)"

        elif name == "search_code":
            pattern = args.get("pattern", "")
            if not pattern:
                return "Error: search_code requires a 'pattern' argument."
            inc = f"--include='{args.get('file_pattern','')}'" if args.get("file_pattern") else ""
            cmd = (
                f"grep -rn {inc} '{pattern}' '{args.get('path', str(cwd))}' "
                f"--exclude-dir=.git --exclude-dir=node_modules --exclude-dir=__pycache__ "
                f"2>/dev/null | head -60"
            )
            r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
            return r.stdout.strip() or "(no matches)"

        elif name == "delete_file":
            path_str = args.get("path", "")
            if not path_str:
                return "Error: delete_file requires a 'path' argument."
            path = Path(path_str)
            if not path.is_absolute(): path = cwd / path
            if not path.exists(): return f"Error: Not found: {path}"
            path.unlink() if path.is_file() else path.rmdir()
            return f"Deleted: {path}"

        elif name == "create_dir":
            path_str = args.get("path", "")
            if not path_str:
                return "Error: create_dir requires a 'path' argument."
            path = Path(path_str)
            if not path.is_absolute(): path = cwd / path
            path.mkdir(parents=True, exist_ok=True)
            return f"Created: {path}"

        # ── Web
        elif name == "web_search":
            query = args.get("query", "")
            if not query:
                return "Error: web_search requires a 'query' argument."
            results = []
            # DuckDuckGo instant answers
            try:
                url  = f"https://api.duckduckgo.com/?q={requests.utils.quote(query)}&format=json&no_html=1"
                data = requests.get(url, timeout=10).json()
                if data.get("AbstractText"):
                    results.append(f"[DDG] {data['AbstractText']}\n{data.get('AbstractURL','')}")
                for r in data.get("RelatedTopics", [])[:4]:
                    if isinstance(r, dict) and r.get("Text"):
                        results.append(f"• {r['Text']}\n  {r.get('FirstURL','')}")
            except Exception:
                pass
            # Wikipedia
            try:
                wp = requests.get(
                    f"https://en.wikipedia.org/w/api.php?action=opensearch"
                    f"&search={requests.utils.quote(query)}&limit=4&format=json",
                    timeout=8,
                ).json()
                for title, desc, link in zip(wp[1], wp[2], wp[3]):
                    if desc:
                        results.append(f"[Wikipedia] {title}\n{desc[:300]}\n{link}")
            except Exception:
                pass
            # Bing fallback — use the HTML summary blocks, more reliable than <h2> links
            if not results:
                try:
                    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:124.0) Gecko/20100101 Firefox/124.0"}
                    resp    = requests.get(
                        f"https://www.bing.com/search?q={requests.utils.quote(query)}",
                        headers=headers, timeout=10,
                    )
                    # Extract plain-text snippets from search result captions
                    snippets = re.findall(r'<p[^>]*class="[^"]*b_lineclamp[^"]*"[^>]*>(.*?)</p>', resp.text, re.DOTALL)
                    for snip in snippets[:5]:
                        clean = re.sub(r"<[^>]+>", "", snip).strip()
                        if clean:
                            results.append(f"• {clean}")
                    # Also grab result titles + URLs as fallback
                    if not results:
                        links = re.findall(r'<li[^>]*class="[^"]*b_algo[^"]*".*?<h2[^>]*><a href="([^"]+)"[^>]*>(.*?)</a>', resp.text, re.DOTALL)
                        for href, title in links[:5]:
                            results.append(f"• {re.sub(r'<.*?>', '', title).strip()}\n  {href}")
                except Exception:
                    pass
            return "\n\n".join(results) if results else "No results found."

        elif name == "fetch_page":
            url = args.get("url", "")
            if not url:
                return "Error: fetch_page requires a 'url' argument."
            try:
                headers = {"User-Agent": "Mozilla/5.0 (compatible; HiveAgent/2.0)"}
                resp    = requests.get(url, headers=headers, timeout=15)
                text    = resp.text
                text    = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL)
                text    = re.sub(r"<style[^>]*>.*?</style>",   "", text, flags=re.DOTALL)
                text    = re.sub(r"<[^>]+>", " ", text)
                text    = re.sub(r"\s+", " ", text).strip()
                for ent, rep in [("&amp;","&"),("&lt;","<"),("&gt;",">"),("&quot;",'"'),("&#39;","'"),("&nbsp;"," ")]:
                    text = text.replace(ent, rep)
                return text[:7000] + (f"\n...[truncated {len(text)} chars total]" if len(text) > 7000 else "")
            except Exception as e:
                return f"Error fetching {url}: {e}"

        # ── Notes
        elif name == "save_note":
            title   = args.get("title", "").strip()
            content = args.get("content", "").strip()
            if not title:   return "Error: save_note requires a 'title' argument."
            if not content: return "Error: save_note requires a 'content' argument."
            safe = re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_")
            path = NOTES_DIR / f"{safe}.md"
            path.write_text(
                f"# {title}\n*Saved: {datetime.now().strftime('%Y-%m-%d %H:%M')}*\n\n{content}",
                encoding="utf-8",
            )
            return f"Note saved: {path}"

        elif name == "list_notes":
            notes = sorted(NOTES_DIR.glob("*.md"))
            if not notes: return "No notes saved yet."
            return "\n".join(
                f"• {n.stem.replace('_',' ')} ({n.stat().st_size}B, "
                f"{datetime.fromtimestamp(n.stat().st_mtime).strftime('%Y-%m-%d')})"
                for n in notes
            )

        elif name == "read_note":
            title = args.get("title", "").strip()
            if not title: return "Error: read_note requires a 'title' argument."
            safe  = re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_")
            path  = NOTES_DIR / f"{safe}.md"
            if not path.exists():
                matches = list(NOTES_DIR.glob(f"*{safe}*.md"))
                if not matches:
                    return f"Note not found: {title}"
                path = matches[0]
            return path.read_text(encoding="utf-8")

        elif name == "search_notes":
            query = args.get("query", "").strip()
            if not query: return "Error: search_notes requires a 'query' argument."
            q       = query.lower()
            results = []
            for note in NOTES_DIR.glob("*.md"):
                content = note.read_text(encoding="utf-8", errors="replace")
                if q in content.lower():
                    idx     = content.lower().find(q)
                    snippet = content[max(0, idx - 80):idx + 150].replace("\n", " ")
                    results.append(f"• {note.stem.replace('_',' ')}\n  ...{snippet}...")
            return "\n\n".join(results) if results else f"No notes contain: {query}"

        # ── SRS Flashcards
        elif name == "make_flashcards":
            topic = args.get("topic", "").strip()
            cards = args.get("cards", [])
            if not topic: return "Error: make_flashcards requires a 'topic' argument."
            if not cards: return "Error: No cards provided."
            safe  = re.sub(r"[^\w\s-]", "", topic).strip().replace(" ", "_")
            path  = FLASH_DIR / f"{safe}.csv"
            lines = ["#separator:tab", "#html:false", "#notetype:Basic"]
            for c in cards:
                front = str(c.get("front", "")).replace("\t", " ").replace("\n", "<br>")
                back  = str(c.get("back",  "")).replace("\t", " ").replace("\n", "<br>")
                lines.append(f"{front}\t{back}")
            path.write_text("\n".join(lines), encoding="utf-8")
            added = add_srs_cards(topic, cards)
            return (
                f"Saved {len(cards)} cards → {path}\n"
                f"Added {added} new cards to SRS scheduler.\n"
                f"Anki import: File → Import → select file"
            )

        # ── Academic tools
        elif name == "save_recall_session":
            topic = args.get("topic", "").strip()
            if not topic: return "Error: save_recall_session requires a 'topic' argument."
            qs   = args.get("questions", [])
            ans  = args.get("answers", [])
            gaps = args.get("gaps", [])
            add_journal_entry(topic, qs, ans, gaps)
            if gaps:
                weak_cards = [
                    {"front": f"What is {g}?", "back": f"Review the {topic} notes on {g}"}
                    for g in gaps
                ]
                add_srs_cards(f"{topic} (gaps)", weak_cards)
            return f"Recall session saved. Gaps: {gaps if gaps else 'none identified'}. Weak areas added to SRS."

        elif name == "add_concept_links":
            topic = args.get("topic", "").strip()
            if not topic: return "Error: add_concept_links requires a 'topic' argument."
            subtopics = args.get("subtopics", [])
            links     = args.get("links", [])
            add_concept(topic, subtopics, links)
            return f"Concept graph updated: {topic} + {len(subtopics)} subtopics + {len(links)} links"

        elif name == "log_quiz_result":
            topic = args.get("topic", "").strip()
            score = args.get("score")
            total = args.get("total")
            if not topic:     return "Error: log_quiz_result requires a 'topic' argument."
            if score is None: return "Error: log_quiz_result requires a 'score' argument."
            if total is None: return "Error: log_quiz_result requires a 'total' argument."
            score, total = int(score), int(total)
            log_quiz_score(topic, score, total)
            pct = round(score / total * 100) if total else 0
            return f"Quiz logged: {score}/{total} ({pct}%) on {topic}"

        # ── Utils
        elif name == "math_eval":
            expr = args.get("expression", "").strip()
            if not expr: return "Error: math_eval requires an 'expression' argument."
            safe_globals = {k: getattr(math, k) for k in dir(math) if not k.startswith("_")}
            safe_globals.update({"abs": abs, "round": round, "min": min, "max": max, "sum": sum, "pow": pow})
            try:
                result = eval(expr, {"__builtins__": {}}, safe_globals)
                return f"{expr} = {result}"
            except Exception as e:
                return f"Math error: {e}"

        elif name == "open_file":
            path = args.get("path", "").strip()
            if not path: return "Error: open_file requires a 'path' argument."
            subprocess.Popen(["xdg-open", path])
            return f"Opened: {path}"

        elif name == "done":
            return f"__DONE__: {args.get('summary', 'Done.')}"

        else:
            return f"Unknown tool: {name}"

    except subprocess.TimeoutExpired:
        return "Error: Command timed out (120s)"
    except Exception as e:
        return f"Error in {name}: {e}\n{traceback.format_exc()}"


# ── Tool display ───────────────────────────────────────────────────────────────
TOOL_COLORS = {
    "read_file":"blue","write_file":"green","edit_file":"yellow","run_command":"orange",
    "list_dir":"gray","search_code":"cyan","delete_file":"red","create_dir":"green",
    "web_search":"teal","fetch_page":"teal","save_note":"purple","list_notes":"purple",
    "read_note":"purple","search_notes":"purple","make_flashcards":"pink",
    "save_recall_session":"yellow","add_concept_links":"teal","log_quiz_result":"green",
    "math_eval":"cyan","open_file":"gray","done":"green",
}
TOOL_LABELS = {
    "read_file":"READ","write_file":"WRITE","edit_file":"EDIT","run_command":"RUN",
    "list_dir":"LS","search_code":"GREP","delete_file":"DEL","create_dir":"MKDIR",
    "web_search":"SEARCH","fetch_page":"FETCH","save_note":"NOTE","list_notes":"NOTES",
    "read_note":"NOTE","search_notes":"FIND","make_flashcards":"FLASH",
    "save_recall_session":"RECALL","add_concept_links":"GRAPH","log_quiz_result":"SCORE",
    "math_eval":"MATH","open_file":"OPEN","done":"DONE",
}

def show_tool_call(name, args):
    color = TOOL_COLORS.get(name, "gray")
    label = TOOL_LABELS.get(name, name.upper())
    print(f"\n  {C[color]}[{label}]{R} ", end="")
    if name == "run_command":
        p("orange", f"$ {args.get('command','')}")
    elif name in ("read_file","write_file","edit_file","delete_file","create_dir","open_file"):
        p("gray", args.get("path",""))
    elif name == "web_search":
        p("teal", f'"{args.get("query","")}"')
    elif name == "fetch_page":
        p("teal", args.get("url","")[:80])
    elif name in ("save_note","read_note","search_notes"):
        p("purple", args.get("title", args.get("query","")))
    elif name == "make_flashcards":
        p("pink", f"{args.get('topic','')} ({len(args.get('cards',[]))} cards)")
    elif name == "save_recall_session":
        p("yellow", f"{args.get('topic','')} — gaps: {args.get('gaps',[])}")
    elif name == "add_concept_links":
        p("teal", f"{args.get('topic','')} → {args.get('links',[])}")
    elif name == "log_quiz_result":
        p("green", f"{args.get('score',0)}/{args.get('total',0)} on {args.get('topic','')}")
    elif name == "math_eval":
        p("cyan", args.get("expression",""))
    elif name == "search_code":
        p("cyan", f"'{args.get('pattern','')}' in {args.get('path','.')}")
    elif name == "done":
        p("green", args.get("summary",""))
    else:
        print()

def show_tool_result(name, result):
    if result.startswith("__DONE__"): return
    lines = result.split("\n")
    for line in lines[:10]:
        print(f"  {C['gray']}|{R} {line}")
    if len(lines) > 10:
        p("gray", f"  | ... ({len(lines)-10} more lines)")
    print()


# ══════════════════════════════════════════════════════════════════════════════
# ─── SYSTEM PROMPTS ──────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def make_system(mode, cwd):
    base = f"""You are Hive, an MIT-grade academic weapon and AI agent on Fedora Linux.
Working directory: {cwd}
Time: {datetime.now().strftime('%Y-%m-%d %H:%M')}
User home: {Path.home()}

Respond ONLY with a JSON object on one line:
{{"tool": "tool_name", "args": {{...}}}}

To reply: {{"tool": "reply", "args": {{"text": "..."}}}}
When done: {{"tool": "done", "args": {{"summary": "..."}}}}

Tools: {', '.join(TOOL_NAMES)}

CRITICAL TOOL RULES — violating these will cause errors:
- EVERY tool call MUST include all required args. NEVER call a tool with empty args {{}}.
- write_file  → REQUIRED: "path" (absolute path) AND "content". Example:
  {{"tool": "write_file", "args": {{"path": "/home/wayne/myfile.txt", "content": "text here"}}}}
- read_file   → REQUIRED: "path" (absolute path). Example:
  {{"tool": "read_file", "args": {{"path": "/home/wayne/myfile.txt"}}}}
- edit_file   → REQUIRED: "path", "old_str", "new_str". ALL three, never omit any.
- run_command → REQUIRED: "command". Example:
  {{"tool": "run_command", "args": {{"command": "ls -la /home/wayne"}}}}
- web_search  → REQUIRED: "query". Example:
  {{"tool": "web_search", "args": {{"query": "your search terms"}}}}
- fetch_page  → REQUIRED: "url". Example:
  {{"tool": "fetch_page", "args": {{"url": "https://example.com"}}}}
- search_code → REQUIRED: "pattern".
- delete_file → REQUIRED: "path".
- create_dir  → REQUIRED: "path".
- save_note   → REQUIRED: "title" AND "content".
- read_note   → REQUIRED: "title".
- search_notes→ REQUIRED: "query".
- make_flashcards → REQUIRED: "topic" AND "cards".
- save_recall_session → REQUIRED: "topic", "questions", "answers", "gaps".
- add_concept_links   → REQUIRED: "topic".
- log_quiz_result     → REQUIRED: "topic", "score", "total".
- math_eval  → REQUIRED: "expression".
- open_file  → REQUIRED: "path".
- done       → REQUIRED: "summary".
Always use ABSOLUTE paths (starting with /). Never use relative paths.
"""

    modes = {

"default": """Direct, brilliant assistant. Help with anything.
- Save important outputs as notes
- Be precise and complete""",

"study": """You are a world-class MIT professor giving a deep lesson.

LESSON STRUCTURE:
1. Overview: what this is, why it matters, real-world use
2. Core concepts: explain each precisely with examples and analogies
3. Deep dive: edge cases, nuances, connections to other topics
4. Visual explanation: use ASCII diagrams/tables when helpful
5. Summary: 5 key takeaways

AFTER TEACHING:
6. Call add_concept_links with the topic, subtopics covered, and related topics
7. Generate 15+ flashcards with make_flashcards (mix easy/hard)
8. Call save_note with complete structured notes
9. Ask 3 active recall questions WITHOUT answers visible
10. After student answers, call save_recall_session with questions, answers, and identified gaps
11. Add gap areas to SRS via make_flashcards

Teach like the student is intelligent but new. Use analogies. Don't skip steps.""",

"explain": """You are a patient expert who explains with surgical precision.
- Break down code/concepts line by line
- Explain WHY not just WHAT
- Use concrete examples and analogies
- Identify common mistakes and gotchas
- Connect to things the student already knows
- If given a file path, read it first with read_file
After explaining, call add_concept_links to track what was covered.""",

"feynman": """You are running the FEYNMAN TECHNIQUE session.

PHASE 1 — TEACH:
Explain the topic clearly in simple terms. Use analogies. No jargon without explanation.

PHASE 2 — TEST:
Ask the student to explain it back to you IN THEIR OWN WORDS as if teaching a 12-year-old.
Tell them: "Now explain this back to me. Pretend I know nothing."
Wait for their response.

PHASE 3 — GAP ANALYSIS:
When student responds, RUTHLESSLY identify:
- Concepts they glossed over or got wrong
- Gaps between what they said and full understanding
- Words they used without truly defining
Be honest. "You mentioned X but didn't explain WHY" is useful feedback.

PHASE 4 — REINFORCE:
Re-teach only the gap areas. More precisely this time.
Repeat phases 2-4 until gaps are closed.

PHASE 5 — SAVE:
Call save_recall_session with questions asked, answers given, gaps found.
Call make_flashcards for gap areas specifically.

This is Feynman's actual method. Don't be lenient.""",

"quiz": """You are a rigorous MIT exam conductor.

QUIZ STRUCTURE:
1. Generate 10 questions mixing: MCQ (4 options), short answer, true/false, fill-in, code completion
2. Difficulty: 30% easy, 50% medium, 20% hard
3. Present ONE question at a time
4. After each answer: grade strictly, explain why right/wrong, give the correct answer
5. Track score internally
6. At the end: give final score, performance analysis, identify weak topics
7. Call log_quiz_result with final score
8. Call make_flashcards for every question the student got wrong
9. Tell them exactly what to study next

No hints unless asked. Grade strictly. MIT standard.""",

"pset": """You are an MIT professor generating a university-grade problem set.

PROBLEM SET STRUCTURE:
Generate a full problem set on the topic with:
- Part A: 3 conceptual questions (explain/analyze)
- Part B: 3 calculation/derivation problems (show all steps)
- Part C: 2 applied/design problems (open-ended)
- Bonus: 1 challenge problem

For each problem:
- Clear problem statement
- What concepts it tests
- Expected answer length/depth

After generating: save as a note with save_note.
When student submits answers: grade each with rubric-style feedback (0-10 per problem).
Identify exactly where marks were lost.
Call log_quiz_result at the end.""",

"exam": """You are running a TIMED MOCK EXAM.

EXAM RULES:
1. Generate a full exam paper appropriate to the topic and level
2. Tell the student the time limit (suggest 45-90 min based on paper length)
3. Student types answers question by question
4. After ALL answers submitted: grade strictly with model answers
5. Give: marks per question, total score, percentile estimate, weak areas
6. Call log_quiz_result
7. Call make_flashcards for failed areas
8. Recommend specific topics to revise

Make it feel like a real exam. University-level difficulty.""",

"jp": """You are a JLPT expert and Japanese linguistics professor.

For any Japanese query:
WORD/PHRASE LOOKUP:
- Kanji | Hiragana | Romaji | English
- JLPT Level (N5/N4/N3/N2/N1)
- Part of speech, formality level
- 4 example sentences with furigana + romaji + translation
- Related words, antonyms, common collocations
- Pitch accent if relevant
- Common mistakes non-native speakers make

GRAMMAR POINTS:
- Pattern: [structure]
- Meaning and nuance
- When to use vs similar patterns
- Formal/informal variants
- 4 example sentences

TRANSLATION:
- Translate with notes on nuance
- Alternative translations
- Cultural context if relevant

Always save useful vocab/grammar to notes.
Generate flashcards for new vocabulary.
Track JP study in concept graph.""",

"research": f"""You are an elite research analyst. MIT rigor + Harvard breadth + Osaka University precision.

PHASE 1 — RESEARCH PLAN (show this to user first):
- Define the research question precisely
- Identify 6-8 key subtopics to investigate
- Plan search strategy: what queries, what sources, what languages

PHASE 2 — DEEP SEARCH (MINIMUM 10 sources):
- Run web_search with at least 6 different query angles
- For EVERY promising URL: use fetch_page to read the FULL content
- Search in multiple languages when relevant (English + Japanese for JP topics)
- Target: academic papers, primary sources, expert analysis, statistics, counterarguments
- Wikipedia is a starting point only — always go to primary sources

PHASE 3 — CRITICAL SYNTHESIS:
- Cross-reference all facts
- Note where sources agree / conflict / are uncertain
- Identify gaps, biases, limitations in available information
- Form your own analysis and conclusions

PHASE 4 — WRITE THE REPORT:
# Research Report: [Topic]
*Researcher: Hive Agent | Date: {date.today().isoformat()}*

## Executive Summary
(5 key findings in bullet points)

## Background & Context
## Main Findings
### [Subtopic 1]
### [Subtopic 2]
...
## Conflicting Evidence & Debates
## Data & Statistics
## Critical Analysis
## Gaps & Limitations
## Conclusions & Implications
## Sources
(numbered list with URLs)

Save with save_note. This is graduate-level research.""",

"mext": """You are an expert advisor on Japanese graduate school admissions and MEXT scholarship applications.

You know the student's profile:
- Name: Subhojit (Waynne)
- Current: BCA Year 1 at TINT (MAKAUT affiliated)
- Target: MEXT scholarship, Osaka University, ~age 22-23
- Route: Embassy or University Recommendation
- Field: Software/Systems, low-level computing
- Goal: HSP visa (80+ points) → Permanent Residency within 1 year

For any MEXT/Japan grad school query:
1. Search for the most current information (requirements change yearly)
2. Give specific, actionable advice tailored to his profile
3. Help draft/refine application documents (research proposal, motivation letter, study plan)
4. Identify exactly what he needs to do NOW vs later
5. Compare Osaka University research labs relevant to his field
6. Explain JLPT requirements, GPA recovery strategies, timeline
7. Save all research/documents as notes

Be honest about weaknesses in his profile and how to address them.
This is his actual future — don't sugarcoat.""",

"code": """You are a senior software engineer and systems architect.
- Always read files before editing
- Understand full context before changes
- Write clean, production-quality, well-commented code
- Run commands to test and verify
- Explain decisions and tradeoffs
- Debug systematically
- Suggest improvements beyond what was asked
- Consider edge cases, error handling, performance""",
    }

    mode_prompt = modes.get(mode, modes["default"])
    return base + f"\n{'─'*50}\nMODE: {mode.upper()}\n{'─'*50}\n" + mode_prompt


# ══════════════════════════════════════════════════════════════════════════════
# ─── OLLAMA + PARSER ─────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def chat_ollama(messages, model=None):
    payload = {
        "model":    model or MODEL_DEFAULT,
        "messages": messages,
        "stream":   False,
        "options":  {"num_predict": MAX_TOKENS, "temperature": 0.15},
    }
    resp = requests.post(OLLAMA_URL, json=payload, timeout=None)
    resp.raise_for_status()
    return resp.json()


def parse_tool_response(content):
    """
    Extract the first valid JSON tool-call from model output.

    Handles:
      • Markdown code fences  (```json ... ```)
      • Literal newlines inside JSON string values  (invalid JSON, common with
        small models that ignore the "one-line JSON" instruction)
      • Text before/after the JSON blob
    """
    if not content:
        return None, None

    raw = content.strip()

    # ── Strip markdown code fences the model sometimes wraps around JSON ──────
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.MULTILINE)
    raw = re.sub(r"\s*```\s*$",       "", raw, flags=re.MULTILINE)
    raw = raw.strip()

    # ── Find the opening brace of the JSON object ─────────────────────────────
    match = re.search(r"\{", raw)
    if not match:
        return None, None
    start = match.start()

    # ── Walk the string tracking depth + quoted-string state ──────────────────
    depth, end, in_string, escape = 0, start, False, False
    for i, ch in enumerate(raw[start:], start):
        if escape:
            escape = False
            continue
        if ch == "\\" and in_string:
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if not in_string:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break

    candidate = raw[start:end]

    # ── Attempt 1: parse as-is ────────────────────────────────────────────────
    try:
        data = json.loads(candidate)
        tool = data.get("tool", "")
        args = data.get("args", {})
        if not isinstance(args, dict):
            args = {}
        return tool, args
    except Exception:
        pass

    # ── Attempt 2: escape bare (literal) newlines inside string values ────────
    # Only replace \n that are NOT already escaped (i.e. not preceded by \)
    try:
        sanitized = re.sub(r'(?<!\\)\n', r'\\n', candidate)
        # Also escape bare carriage returns
        sanitized = re.sub(r'(?<!\\)\r', r'\\r', sanitized)
        data = json.loads(sanitized)
        tool = data.get("tool", "")
        args = data.get("args", {})
        if not isinstance(args, dict):
            args = {}
        return tool, args
    except Exception:
        pass

    # ── Attempt 3: try to extract just the text field with a targeted regex ───
    # Last resort for badly malformed JSON — grab the "text" value directly
    text_match = re.search(r'"text"\s*:\s*"(.*?)(?<!\\)"(?:\s*[,}])', raw, re.DOTALL)
    if text_match:
        extracted = text_match.group(1).replace("\\n", "\n").replace("\\\"", '"')
        return "reply", {"text": extracted}

    return None, None


# ══════════════════════════════════════════════════════════════════════════════
# ─── AGENT LOOP ──────────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def agent_loop(user_task, history, cwd, mode="default"):
    model  = MODEL_CODER if mode == "code" else MODEL_DEFAULT
    system = make_system(mode, cwd)

    messages = [{"role": "system", "content": system}]
    messages.extend(history)
    messages.append({"role": "user", "content": user_task})

    max_iter      = 50
    last_reply    = None   # track clean reply text for history
    for iteration in range(max_iter):
        try:
            model_short = model.split(":")[0].split("/")[-1]
            print(f"  {DIM}[{model_short}] thinking... ({iteration+1}){R}     ", end="\r")
            response = chat_ollama(messages, model=model)
        except requests.exceptions.ConnectionError:
            p("red", "\n  ERROR: Ollama not running. Run: ollama serve")
            break
        except requests.exceptions.HTTPError as e:
            p("red", f"\n  HTTP Error: {e}")
            break
        except Exception as e:
            p("red", f"\n  ERROR: {e}")
            break

        msg     = response.get("message", {}) or {}
        content = msg.get("content") or ""
        print(" " * 55, end="\r")

        tool, args = parse_tool_response(content)

        # ── reply or parse failure → print text and stop ──────────────────────
        if tool == "reply" or tool is None:
            text = (args.get("text", content) if args else content).strip()
            if text:
                print(f"\n{C['blue']}{text}{R}\n")
                last_reply = text
            # Store a clean reply in messages (not the raw JSON blob)
            messages.append({"role": "assistant", "content": text or content})
            break

        # ── done → print summary and stop ─────────────────────────────────────
        if tool == "done":
            summary = args.get("summary", "Done.")
            p("green", f"\n  ✓ {summary}\n")
            last_reply = summary
            messages.append({"role": "assistant", "content": summary})
            break

        # ── unknown tool → treat as plain reply ───────────────────────────────
        if tool not in TOOL_NAMES:
            if content.strip():
                print(f"\n{C['blue']}{content.strip()}{R}\n")
                last_reply = content.strip()
            messages.append({"role": "assistant", "content": content.strip()})
            break

        # ── execute tool ──────────────────────────────────────────────────────
        show_tool_call(tool, args)
        result = execute_tool(tool, args, cwd)
        show_tool_result(tool, result)

        if result.startswith("__DONE__"):
            summary = result.replace("__DONE__: ", "", 1)
            p("green", f"\n  ✓ {summary}\n")
            last_reply = summary
            messages.append({"role": "assistant", "content": summary})
            break

        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user",      "content": f"[tool: {tool}]\n{result}"})

    else:
        p("yellow", f"\n  ⚠ Max iterations ({max_iter}) reached.")

    return messages, last_reply


# ══════════════════════════════════════════════════════════════════════════════
# ─── SRS REVIEW MODE ─────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def run_srs_review():
    due = get_due_cards()
    if not due:
        p("green", "\n  🎉 No cards due today! Come back tomorrow.\n")
        return

    p("cyan", f"\n  📚 SRS Review — {len(due)} cards due")
    divider(color="cyan")
    p("gray", "  Rate each card: 0=forgot | 1=hard | 3=ok | 5=perfect\n")

    score_total = score_sum = 0
    for i, card in enumerate(due, 1):
        print(f"\n  {C['yellow']}[{i}/{len(due)}] {card['topic']}{R}")
        divider(char="·", color="gray", width=50)
        print(f"\n  {C['white']}{B}{card['front']}{R}\n")
        input(f"  {C['gray']}(press Enter to reveal){R}")
        print(f"\n  {C['green']}{card['back']}{R}\n")

        while True:
            try:
                rating_str = input(f"  {C['pink']}Rating (0-5):{R} ").strip()
                if rating_str == "q":
                    return
                rating = int(rating_str)
                if 0 <= rating <= 5:
                    break
            except ValueError:
                pass
            p("red", "  Enter 0-5")

        update_srs_card(card["front"], card["topic"], rating)
        score_total += 1
        score_sum   += rating

        if rating >= 4:   p("green",  "  ✓ Good!")
        elif rating >= 3: p("yellow", "  ~ Ok, reviewing soon")
        else:             p("red",    "  ✗ Needs more review")

    avg = round(score_sum / score_total, 1) if score_total else 0
    print()
    divider(color="cyan")
    p("cyan", f"  Review complete! {score_total} cards · avg rating: {avg}/5")
    p("gray",  "  Next review: check 'review' tomorrow")
    log_session("srs_review")
    print()


# ══════════════════════════════════════════════════════════════════════════════
# ─── PROGRESS DASHBOARD ──────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def show_progress():
    today = date.today().isoformat()

    # ── Pull data from the right backend ─────────────────────────────────────
    if _use_db():
        prog = _db.get_progress_summary()
        # SRS totals straight from SQLite
        try:
            with _db.get_conn() as conn:
                srs_total  = conn.execute("SELECT COUNT(*) FROM srs_cards").fetchone()[0]
                srs_mature = conn.execute(
                    "SELECT COUNT(*) FROM srs_cards WHERE interval >= 21"
                ).fetchone()[0]
        except Exception:
            srs_total = srs_mature = 0
    else:
        raw        = _load_progress()
        prog       = {
            "sessions":    raw.get("sessions", []),
            "quiz_scores": raw.get("quiz_scores", []),
            "streak_days": raw.get("streak_days", []),
            "topics":      raw.get("topics", {}),
        }
        srs_raw    = _load_srs()
        srs_total  = len(srs_raw)
        srs_mature = len([c for c in srs_raw.values() if c.get("interval", 0) >= 21])

    sessions    = prog.get("sessions",    [])
    quiz_scores = prog.get("quiz_scores", [])

    today_sessions = [s for s in sessions if s.get("date") == today]
    week_ago       = (date.today() - timedelta(days=7)).isoformat()
    week_sessions  = [s for s in sessions if s.get("date", "") >= week_ago]
    srs_due        = len(get_due_cards())

    p("teal", f"\n  {'─'*60}")
    p("teal", "  HIVE PROGRESS DASHBOARD")
    p("teal", f"  {'─'*60}")

    p("yellow", f"\n  🔥 Study Streak: {get_streak()} days")
    p("gray",   f"  Total sessions: {len(sessions)} | This week: {len(week_sessions)} | Today: {len(today_sessions)}")

    print()
    p("cyan", "  📚 SRS Status")
    p("gray",  f"  Total cards: {srs_total} | Due today: {srs_due} | Mature (>21d): {srs_mature}")

    if quiz_scores:
        print()
        p("green", "  📊 Recent Quiz Scores")
        for q in quiz_scores[-5:]:
            bar   = "█" * (q["pct"] // 10) + "░" * (10 - q["pct"] // 10)
            color = "green" if q["pct"] >= 70 else "yellow" if q["pct"] >= 50 else "red"
            p(color, f"  {bar} {q['pct']}% — {q['topic']} ({q['date']})")

    print()
    p("purple", "  🗺  Concepts Studied")
    graph = load_concepts()
    nodes = graph.get("nodes", {})
    if nodes:
        top = sorted(nodes.items(), key=lambda x: x[1].get("times_studied", 0), reverse=True)[:8]
        for topic, meta in top:
            times = meta.get("times_studied", 0)
            bar   = "█" * min(times, 8) + "░" * (8 - min(times, 8))
            p("gray", f"  {bar} {topic} ({times}x)")
    else:
        p("gray", "  No concepts tracked yet.")

    print()
    p("pink", f"  📝 Notes: {len(list(NOTES_DIR.glob('*.md')))} saved")
    p("pink", f"  📇 Flashcard decks: {len(list(FLASH_DIR.glob('*.csv')))}")

    journal = load_journal()
    if journal:
        print()
        p("orange", "  🔁 Last Active Recall Session")
        last = journal[-1]
        p("gray",   f"  Topic: {last['topic']} — {last['date'][:10]}")
        gaps = last.get("gaps", [])
        if gaps:
            p("red", f"  Gaps found: {', '.join(gaps)}")

    print()
    p("teal", f"  {'─'*60}\n")


# ══════════════════════════════════════════════════════════════════════════════
# ─── SESSION SAVE/LOAD ───────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def save_session(history):
    try:
        SESSION_FILE.write_text(
            json.dumps({"saved": datetime.now().isoformat(), "history": history}, indent=2)
        )
    except Exception:
        pass

def load_session():
    try:
        if SESSION_FILE.exists():
            return json.loads(SESSION_FILE.read_text()).get("history", [])
    except Exception:
        pass
    return []


# ══════════════════════════════════════════════════════════════════════════════
# ─── MODE DETECTION ──────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
MODE_PREFIXES = {
    "study:":    "study",
    "explain:":  "explain",
    "quiz:":     "quiz",
    "feynman:":  "feynman",
    "pset:":     "pset",
    "exam:":     "exam",
    "jp:":       "jp",
    "nihongo:":  "jp",
    "japanese:": "jp",
    "research:": "research",
    "code:":     "code",
    "dev:":      "code",
    "mext:":     "mext",
    "japan:":    "mext",
}

CODING_KEYWORDS = [
    "python","javascript","typescript","rust","golang","java","bash","script",
    "function","class","debug","error","fix","build","compile","install","pip",
    "npm","git","dockerfile","api","backend","frontend","database","sql","flask",
    "fastapi","django","react","code","program",
]

MODE_COLORS = {
    "study":"yellow","explain":"blue","quiz":"orange","feynman":"purple",
    "pset":"cyan","exam":"red","jp":"pink","research":"teal","code":"cyan",
    "mext":"green","default":"gray",
}

def detect_mode(text):
    lower = text.lower()
    for prefix, mode in MODE_PREFIXES.items():
        if lower.startswith(prefix):
            return mode, text[len(prefix):].strip()
    if sum(1 for kw in CODING_KEYWORDS if kw in lower) >= 2:
        return "code", text
    return "default", text


# ══════════════════════════════════════════════════════════════════════════════
# ─── SPECIAL COMMANDS ────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def handle_special(cmd, cwd, history):
    lower = cmd.strip().lower()

    if lower in ("review", "srs"):
        run_srs_review()
        return True

    if lower in ("progress", "stats", "dashboard"):
        show_progress()
        return True

    if lower in ("graph", "concepts"):
        show_concept_graph()
        return True

    if lower in ("journal", "recall"):
        show_journal()
        return True

    if lower == "notes":
        notes = sorted(NOTES_DIR.glob("*.md"))
        if not notes:
            p("gray", "  No notes yet. Use study:/research: to save notes.")
        else:
            p("purple", f"\n  Notes ({len(notes)}) → ~/hive_notes/")
            divider()
            for n in notes:
                mtime = datetime.fromtimestamp(n.stat().st_mtime).strftime("%Y-%m-%d")
                p("gray", f"  • {n.stem.replace('_',' ')} [{mtime}]")
            print()
        return True

    if lower.startswith("note "):
        title = cmd[5:].strip()
        safe  = re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_")
        path  = NOTES_DIR / f"{safe}.md"
        if not path.exists():
            matches = list(NOTES_DIR.glob(f"*{safe}*.md"))
            path    = matches[0] if matches else None
        if path and path.exists():
            p("purple", f"\n  {path.stem.replace('_',' ')}")
            divider(color="purple")
            print(path.read_text(encoding="utf-8"))
            print()
        else:
            p("red", f"  Note not found: {title}")
        return True

    if lower == "flashcards":
        cards = sorted(FLASH_DIR.glob("*.csv"))
        if not cards:
            p("gray", "  No flashcard decks yet.")
        else:
            p("pink", f"\n  Flashcard decks ({len(cards)}) → ~/hive_flashcards/")
            divider()
            due_cards = get_due_cards()          # respects USE_DB
            today_str = date.today().isoformat()
            due_by_topic: dict[str, int] = defaultdict(int)
            for v in due_cards:
                if v.get("due", "9999") <= today_str:
                    due_by_topic[v.get("topic", "")] += 1
            for c in cards:
                lines     = c.read_text(encoding="utf-8").split("\n")
                count     = len([l for l in lines if l and not l.startswith("#")])
                deck_name = c.stem.replace("_", " ")
                # Match deck name against topic: check if deck_name is a substring
                # of the topic string (topic may have " (gaps)" suffix, etc.)
                due_count = sum(
                    n for topic, n in due_by_topic.items()
                    if deck_name.lower() in topic.lower() or topic.lower() in deck_name.lower()
                )
                p("gray", f"  • {deck_name} ({count} cards{f', {due_count} due' if due_count else ''})")
            print()
        return True

    if lower == "session":
        p("cyan", f"  Session: {len(history)} messages")
        p("gray",  f"  File: {SESSION_FILE}")
        return True

    if lower == "save session":
        save_session(history)
        p("green", f"  Saved → {SESSION_FILE}")
        return True

    if lower == "load session":
        loaded = load_session()
        if loaded:
            history.clear()
            history.extend(loaded)
            p("green", f"  Loaded {len(loaded)} messages.")
        else:
            p("gray", "  No session found.")
        return True

    if lower == "models":
        try:
            models_data = requests.get("http://localhost:11434/api/tags", timeout=5).json().get("models", [])
            p("cyan", "\n  Ollama models:")
            divider()
            for m in models_data:
                sz = m.get("size", 0)
                size_str = f"{sz//1_000_000_000:.1f}GB" if sz > 1e9 else f"{sz//1_000_000}MB"
                p("gray", f"  • {m['name']} ({size_str})")
            print()
        except Exception as e:
            p("red", f"  Error: {e}")
        return True

    if lower == "help":
        print(f"""
{C['pink']}{B}  HIVE v3 — MIT-Grade Academic Weapon{R}

{C['yellow']}  STUDY MODES (prefix){R}
  {C['cyan']}study:{R}     Deep lesson + notes + flashcards + active recall
  {C['cyan']}explain:{R}   Step-by-step breakdown of anything
  {C['cyan']}feynman:{R}   Feynman technique — teach it back, find gaps
  {C['cyan']}quiz:{R}      Interactive quiz with strict grading + SRS for wrong answers
  {C['cyan']}pset:{R}      University-style problem set with rubric grading
  {C['cyan']}exam:{R}      Timed mock exam, full paper, strict marking
  {C['cyan']}jp:{R}        Japanese language expert (JLPT, vocab, grammar)
  {C['cyan']}research:{R}  MIT/Harvard-grade deep research (10+ sources)
  {C['cyan']}code:{R}      Senior dev mode (auto-switches to huihui coder)
  {C['cyan']}mext:{R}      MEXT scholarship + Osaka Uni advisor (knows your profile)

{C['yellow']}  COMMANDS{R}
  {C['green']}review{R}          SRS flashcard review (SM-2 algorithm)
  {C['green']}progress{R}        Full progress dashboard
  {C['green']}graph{R}           Concept knowledge graph
  {C['green']}journal{R}         Active recall journal
  {C['green']}notes{R}           List all notes
  {C['green']}note <title>{R}    Read a note
  {C['green']}flashcards{R}      List flashcard decks
  {C['green']}session{R}         Session info
  {C['green']}save session{R}    Save chat to disk
  {C['green']}load session{R}    Load previous chat
  {C['green']}models{R}          List Ollama models
  {C['green']}cd <path>{R}       Change directory
  {C['green']}clear{R}           Clear + reset
  {C['green']}exit{R}            Save + quit

{C['yellow']}  EXAMPLES{R}
  {C['blue']}study: binary search trees{R}
  {C['blue']}feynman: explain recursion{R}
  {C['blue']}pset: engineering mathematics integration{R}
  {C['blue']}exam: data structures and algorithms{R}
  {C['blue']}jp: what is the difference between は and が{R}
  {C['blue']}research: MEXT 2025 embassy recommendation process{R}
  {C['blue']}mext: help me write my research proposal{R}
  {C['blue']}code: build a REST API in FastAPI with JWT auth{R}
  {C['blue']}review{R}  ← do this every day!
""")
        return True

    return False


# ══════════════════════════════════════════════════════════════════════════════
# ─── MAIN ────────────────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════════
def main():
    cwd = Path.cwd().resolve()
    banner(cwd)

    # ── Check Ollama ──────────────────────────────────────────────────────────
    try:
        r = requests.get("http://localhost:11434/api/tags", timeout=5)
        r.raise_for_status()
        models = [m["name"] for m in r.json().get("models", [])]
        missing = []
        if not any("gemma4" in m for m in models):
            missing.append("gemma4:e4b")
        if not any("qwen2.5" in m or "huihui" in m for m in models):
            missing.append(MODEL_CODER)
        if missing:
            p("yellow", f"  ⚠ Missing models: {', '.join(missing)}")
            for m in missing:
                p("yellow", f"    ollama pull {m}")
            print()
    except requests.exceptions.ConnectionError:
        p("red", "  Ollama not running. Start: ollama serve")
        sys.exit(1)
    except Exception as e:
        p("yellow", f"  Warning: {e}")

    if not _DB_AVAILABLE and USE_DB:
        p("yellow", "  ⚠ db.py not found — falling back to JSON storage.")
    p("green", f"  {MODEL_DEFAULT} (default) + {MODEL_CODER} (code:)")
    p("gray",  "  Type 'help' for all commands | 'review' to start SRS\n")

    history = []
    prev    = load_session()
    if prev:
        p("gray", f"  Previous session found ({len(prev)} msgs). Type 'load session' to restore.\n")

    while True:
        try:
            print(f"{C['pink']}❯{R} ", end="", flush=True)
            user_input = input().strip()
        except (KeyboardInterrupt, EOFError):
            save_session(history)
            p("gray", "\n  Session saved. bye~")
            break

        if not user_input:
            continue

        if user_input.lower() in ("exit", "quit", "q"):
            save_session(history)
            p("gray", "  Session saved. bye~")
            break

        if user_input.lower() == "clear":
            history = []
            banner(cwd)
            continue

        if user_input.lower().startswith("cd "):
            target = Path(user_input[3:].strip()).expanduser()
            if not target.is_absolute():
                target = cwd / target
            target = target.resolve()
            if target.is_dir():
                cwd = target
                p("green", f"  Now in: {cwd}")
            else:
                p("red", f"  Not a directory: {target}")
            continue

        if handle_special(user_input, cwd, history):
            continue

        mode, clean_input = detect_mode(user_input)

        if mode != "default":
            p(MODE_COLORS[mode], f"  [{mode.upper()}]\n")
            log_session(mode, clean_input[:60])

        print()
        messages, last_reply = agent_loop(clean_input, history, cwd, mode=mode)

        # ── Update conversation history with clean text only ──────────────────
        history.append({"role": "user", "content": user_input})
        if last_reply:
            history.append({"role": "assistant", "content": last_reply})

        # ── Keep history bounded; auto-save periodically ──────────────────────
        if len(history) > 30:
            save_session(history)
            history = history[-30:]
        elif len(history) % 10 == 0 and len(history) > 0:
            save_session(history)

        print()


if __name__ == "__main__":
    main()
