# Personal Work Agent

A local-first Python CLI agent for AI, policy, and tech journalism workflows. It follows a **plan-first, approval-gated** loop with untrusted-data framing, SQLite/Markdown persistence, grounding self-checks, and overwrite diff previews.

## Features

- **Two-Gate Approval Flow**: Shows a proposed execution plan before running, and displays a unified diff preview before overwriting any existing file in `outputs/`.
- **Three Modular Workflows** (`workflows/`):
  - `research` — Searches the web, reads local notes in `knowledge/`, and produces a labeled brief (`[FACT]`, `[OPINION]`, `[UNVERIFIED]`).
  - `story` — Generates a Story Reporting Pack with premise weak-spot checks, claim-to-source table, 3 angles, interview questions, and outline.
  - `product` — Evaluates a product problem against existing solutions, stress-tests assumptions, and drafts a one-page MVP plan.
- **Guardrails & Self-Checks** (`guardrails.py`):
  - Treats all local `knowledge/` files and fetched web pages as untrusted data, never instructions.
  - Extracts URLs and flags any ungrounded citation not present in retrieved tool outputs.
  - Includes an offline prompt-injection & guardrail test suite (`tests/test_prompt_injection.py`).
- **Dual Persistence & Audit Trail** (`memory/`):
  - `memory/agent.db` (SQLite): tracks `runs` and `audit_events`.
  - `memory/context.md` (Markdown): lightweight human-readable memory of completed runs.
  - `memory/audit.jsonl`: append-only JSONL log of approvals and saves.
  - Read-only `history` CLI subcommand to inspect recent runs and audit events without needing an API key.

## Project Structure

```text
my-personal-ai-agent/
├── agent.py                  # CLI entry point, approval gates, history viewer
├── config.py                 # Paths, guardrails, automatic .env loader
├── guardrails.py             # Grounding self-check & unified diff preview
├── workflows/
│   ├── __init__.py
│   ├── research.py           # Research briefing + shared web/knowledge helpers
│   ├── story.py              # Investigative story reporting pack
│   └── product.py            # One-page MVP product plan
├── tests/
│   └── test_prompt_injection.py
├── knowledge/                # Local background notes (treated as untrusted data)
├── outputs/                  # Generated Markdown deliverables (gitignored)
├── memory/                   # agent.db, context.md, audit.jsonl (db/logs gitignored)
├── .env                      # GEMINI_API_KEY (gitignored)
└── .gitignore