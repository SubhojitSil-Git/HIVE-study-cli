# 🐝 Hive — MIT-Grade Academic Weapon

A fully local, AI-powered study agent that runs in your terminal. Built on [Ollama](https://ollama.com), it gives you deep study sessions, Feynman-technique coaching, spaced repetition flashcards, quizzes, problem sets, mock exams, research mode, and a coding assistant — all without sending a single byte to the cloud.

---

## ✨ Features

| Mode | What it does |
|------|-------------|
| `study:` | Deep lesson with auto-generated notes, flashcards, and active recall |
| `explain:` | Step-by-step breakdown of any concept |
| `feynman:` | Teach-it-back technique — finds gaps in your understanding |
| `quiz:` | Interactive quiz with strict grading + SRS cards for wrong answers |
| `pset:` | University-style problem set with rubric grading |
| `exam:` | Timed mock exam, full paper, strict marking |
| `jp:` | Japanese language expert (JLPT, vocab, grammar) |
| `research:` | Deep research mode (10+ sources, MIT/Harvard-grade) |
| `code:` | Senior dev mode — auto-switches to a dedicated coder model |
| `mext:` | MEXT scholarship & Osaka Uni advisor |

**Built-in tools:**
- 🔁 **Spaced Repetition (SM-2)** — flashcard review that schedules cards intelligently
- 🔥 **Streak tracking** — daily study streak on the home banner
- 📊 **Progress dashboard** — sessions, quiz scores, topics studied
- 🧠 **Concept graph** — visual knowledge map of everything you've studied
- 📓 **Active recall journal** — logs questions, answers, and knowledge gaps
- 💾 **Dual storage** — JSON (default) or SQLite via `db.py`

---

## 🖥️ Requirements

- Python 3.10+
- [Ollama](https://ollama.com) running locally
- The following models pulled in Ollama:

```bash
ollama pull gemma4:e4b
ollama pull huihui_ai/qwen2.5-coder-abliterate
```

---

## ⚡ Quick Start

```bash
# 1. Clone the repo
git clone https://github.com/your-username/hive.git
cd hive

# 2. Run setup (installs deps + adds shell alias)
bash setup.sh
source ~/.bashrc

# 3. Make sure Ollama is running
ollama serve

# 4. Launch Hive
hive
# or directly:
python3 hive.py
```

---

## 📁 File Structure

```
hive/
├── hive.py             # Main agent — all modes and UI
├── db.py               # SQLite backend (drop-in for JSON storage)
├── migrate.py          # One-time migration from JSON → SQLite
├── test_db.py          # Automated test suite for db.py
├── integration_patch.py# Reference guide for wiring db.py into hive.py
├── requirements.txt    # Python dependencies
└── setup.sh            # Setup script + alias installer
```

**Data files (created at runtime, stored in your home directory):**
```
~/.hive_srs.json        # Flashcard SRS data
~/.hive_progress.json   # Sessions, streaks, quiz scores
~/.hive_journal.json    # Active recall journal
~/.hive_concepts.json   # Concept knowledge graph
~/.hive_session.json    # Last chat session
~/hive_notes/           # Auto-generated study notes (Markdown)
~/hive_flashcards/      # Flashcard decks (CSV)
~/hive.db               # SQLite database (if using db.py)
```

---

## 🗄️ Switching to SQLite (Optional)

By default, Hive stores everything in JSON files. To upgrade to the SQLite backend:

```bash
# 1. Dry run — see what would be migrated (safe, no changes)
python3 migrate.py

# 2. Run the actual migration
python3 migrate.py --run

# 3. Verify everything migrated correctly
python3 migrate.py --verify

# 4. In hive.py, set:
USE_DB = True
```

The migration is **non-destructive** — your JSON files are never deleted.

---

## 🧪 Running Tests

```bash
python3 test_db.py
```

Uses a temporary database — never touches your real data. Safe to run anytime.

---

## 💬 Usage Examples

```
study: binary search trees
explain: how does gradient descent work
feynman: recursion
quiz: sorting algorithms
pset: engineering mathematics — integration by parts
exam: data structures and algorithms
jp: what is the difference between は and が
research: transformer architecture attention mechanism
code: build a REST API in FastAPI with JWT auth
mext: help me write my research proposal for Osaka University
review          ← do this every day for SRS
progress        ← see your dashboard
graph           ← see your concept map
journal         ← review your knowledge gaps
```

---

## ⌨️ All Commands

```
review          SRS flashcard review session
progress        Full progress dashboard
graph           Concept knowledge graph
journal         Active recall journal
notes           List all saved notes
note <title>    Read a specific note
flashcards      List flashcard decks
session         Show session info
save session    Save current chat to disk
load session    Load previous chat session
models          List available Ollama models
cd <path>       Change working directory
clear           Clear screen and reset
exit            Save session and quit
```

---

## 🔒 Privacy

Everything runs **100% locally**. No data is sent to any external server. Your notes, flashcards, journal entries, and chat history stay on your machine.

---

## 📄 License

MIT License — free to use, modify, and distribute.
