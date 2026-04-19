# Security Policy

## Overview

Hive is a **fully local** AI agent. It runs entirely on your machine via Ollama — no data is sent to any external AI service. This document explains the real security considerations you should understand before using it.

---

## ⚠️ The Most Important Thing To Understand

Hive is an **agentic system**. The AI model controls tools that can:

- Read, write, edit, and **delete files** anywhere on your filesystem
- **Execute arbitrary shell commands** via `run_command`
- Fetch pages from the web
- Open files with your system's default applications

This is intentional — it's what makes Hive powerful. But it means **you are trusting the local LLM with real system access.** Treat it accordingly.

---

## 🔧 What The Agent Can Do (Tool Surface)

| Tool | Risk Level | What it does |
|------|-----------|--------------|
| `run_command` | 🔴 High | Runs any shell command via `subprocess` with `shell=True` |
| `write_file` | 🟠 Medium | Creates or overwrites any file your user can write |
| `delete_file` | 🟠 Medium | Permanently deletes files (no trash, no confirmation) |
| `edit_file` | 🟡 Low-Med | Replaces a string in an existing file |
| `read_file` | 🟡 Low | Reads any file your user can read |
| `fetch_page` | 🟡 Low | Makes outbound HTTP requests |
| `web_search` | 🟡 Low | Queries DuckDuckGo, Wikipedia, and Bing |
| `open_file` | 🟢 Low | Calls `xdg-open` on a path |

There are **no blocklists, sandboxes, or path restrictions** on any of these tools. The AI can theoretically target any path it knows about.

---

## 🔴 Known Risks

### 1. Unrestricted Shell Execution
`run_command` uses `shell=True` with no command filtering. A misbehaving or manipulated model response could execute destructive commands. The only safeguard is a 120-second timeout.

**Mitigation:** Run Hive as a regular user, never as root. Consider running inside a virtual machine or container if you're working with sensitive data.

### 2. No Path Restrictions on File Tools
`read_file`, `write_file`, `delete_file`, and `edit_file` accept any absolute path. There is no allowlist limiting operations to a safe directory.

**Mitigation:** Be cautious when asking the agent to work with paths outside your project directory. Review what the agent is doing via the `[READ]`/`[WRITE]`/`[DEL]` labels it prints before executing.

### 3. Your Home Directory Is In The System Prompt
The system prompt hardcodes `User home: /home/wayne`. If you share your session history or screenshots, this leaks your username.

**Mitigation:** Change this line in `hive.py` before sharing or committing anything:
```python
# Around line 811 in hive.py
User home: /home/your-username   # ← update or remove this line
```

### 4. `math_eval` Uses `eval()`
Mathematical expressions are evaluated with `eval()`. The builtins are stripped and only `math` functions are allowed — but this is still a `eval()` call. Do not expose this tool to untrusted input sources.

### 5. Prompt Injection via Fetched Web Content
When `fetch_page` or `web_search` retrieves content, that content goes directly into the model's context. A malicious web page could theoretically contain text designed to manipulate the model into taking unintended actions (prompt injection).

**Mitigation:** Be deliberate about what URLs you ask the agent to fetch.

### 6. Data Files Are Plaintext
All your study data — notes, flashcards, journal entries, quiz scores — is stored unencrypted in `~/hive_notes/`, `~/.hive_*.json`, and `~/hive.db`. Anyone with access to your home directory can read it.

**Mitigation:** Standard OS-level protections (user account permissions, full disk encryption) apply here.

---

## ✅ What Hive Does NOT Do

- ❌ Send your data to any cloud AI API (Ollama is local-only)
- ❌ Collect telemetry or usage data
- ❌ Store API keys (none are used)
- ❌ Make outbound connections except for `web_search` / `fetch_page` tool calls you trigger
- ❌ Run a server or expose any network port

---

## 🛡️ Recommended Practices

1. **Never run as root.** The agent has full tool access — always run as a regular user.
2. **Watch the tool labels** printed before each action (`[RUN]`, `[WRITE]`, `[DEL]`). If something looks wrong, hit `Ctrl+C` immediately.
3. **Keep `USE_DB` and model choices consistent.** Don't swap models mid-session in ways that change the system prompt behaviour unpredictably.
4. **Don't commit data files.** Add the following to your `.gitignore`:
   ```
   hive.db
   *.db
   .hive_*.json
   ~/hive_notes/
   ~/hive_flashcards/
   ```
5. **Review generated files before running them.** If you use `code:` mode and the agent writes a script, read it before executing it.
6. **Consider a VM or container** for high-security environments. Hive is designed for personal use — if you're working on sensitive projects, isolating it is the safest option.

---

## Reporting Issues

This is a personal/open-source project. If you find a security issue, open a GitHub issue or contact the maintainer directly. There is no formal bug bounty program.
