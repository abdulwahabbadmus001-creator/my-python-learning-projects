import argparse
import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from config import (
    AUDIT_JSONL_PATH,
    CONTEXT_MD_PATH,
    DB_PATH,
    GEMINI_MODEL,
    KNOWLEDGE_DIR,
    MEMORY_DIR,
    OUTPUTS_DIR,
    SYSTEM_GUARDRAILS,
)
from guardrails import build_diff_preview, run_grounding_self_check
from workflows import (
    run_product_workflow,
    run_research_workflow,
    run_story_workflow,
)


def ensure_dirs_and_memory() -> sqlite3.Connection:
    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)

    if not CONTEXT_MD_PATH.exists():
        CONTEXT_MD_PATH.write_text(
            "# Agent Memory & Decisions\n\n- Initialized Work Agent (SQLite + Markdown memory).\n",
            encoding="utf-8",
        )

    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workflow TEXT NOT NULL,
            goal TEXT NOT NULL,
            output_path TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            detail TEXT NOT NULL,
            approved INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def log_audit(
    conn: sqlite3.Connection, event_type: str, detail: str, approved: bool
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "INSERT INTO audit_events (event_type, detail, approved, created_at) VALUES (?, ?, ?, ?)",
        (event_type, detail[:2000], int(approved), now),
    )
    conn.commit()

    record = {
        "ts": now,
        "event": event_type,
        "approved": approved,
        "detail": detail[:2000],
    }
    with AUDIT_JSONL_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return (slug or "output")[:60]


def ask_yes_no(prompt: str) -> bool:
    return input(f"{prompt} [y/N]: ").strip().lower() in {"y", "yes"}


def append_decision_memory(workflow: str, goal: str, output_file: Path) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    entry = (
        f"- [{stamp}] Completed **{workflow}** on **{goal}** -> `{output_file.name}`\n"
    )
    with CONTEXT_MD_PATH.open("a", encoding="utf-8") as f:
        f.write(entry)


def print_history(conn: sqlite3.Connection, limit: int = 10) -> None:
    print(f"\n=== RECENT RUNS (last {limit}) ===")
    runs = conn.execute(
        """
        SELECT id, workflow, goal, output_path, status, created_at
        FROM runs
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    if not runs:
        print("No runs recorded yet.")
    else:
        for run_id, workflow, goal, output_path, status, created_at in runs:
            print(
                f"#{run_id} | {created_at} | {workflow} | {status} | "
                f"{goal} -> {Path(output_path).name}"
            )

    print(f"\n=== RECENT AUDIT EVENTS (last {limit}) ===")
    events = conn.execute(
        """
        SELECT id, event_type, approved, detail, created_at
        FROM audit_events
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    if not events:
        print("No audit events recorded yet.")
    else:
        for ev_id, event_type, approved, detail, created_at in events:
            verdict = "APPROVED" if approved else "DENIED"
            print(f"#{ev_id} | {created_at} | {event_type} | {verdict} | {detail}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Personal Work Agent")
    sub = parser.add_subparsers(dest="command", required=True)

    research_cmd = sub.add_parser("research", help="Run the research workflow")
    research_cmd.add_argument("topic", help="Research topic in quotes")
    research_cmd.add_argument("--model", default=GEMINI_MODEL)

    story_cmd = sub.add_parser("story", help="Run the story reporting workflow")
    story_cmd.add_argument("idea", help="Story idea in quotes")
    story_cmd.add_argument("--model", default=GEMINI_MODEL)

    product_cmd = sub.add_parser("product", help="Run the product MVP workflow")
    product_cmd.add_argument("problem", help="Product problem statement in quotes")
    product_cmd.add_argument("--model", default=GEMINI_MODEL)

    history_cmd = sub.add_parser("history", help="Print recent runs and audit events")
    history_cmd.add_argument(
        "--limit", type=int, default=10, help="Number of rows to show"
    )

    args = parser.parse_args()

    if args.command == "history":
        if not DB_PATH.exists():
            print(f"No database found at: {DB_PATH}")
            return
        conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
        try:
            print_history(conn, limit=max(1, args.limit))
        finally:
            conn.close()
        return

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("Missing GEMINI_API_KEY environment variable.")

    if args.command == "research":
        goal = args.topic
        runner = run_research_workflow
        step3_desc = f"Synthesize labeled brief ([FACT]/[OPINION]/[UNVERIFIED]) using {args.model}"
    elif args.command == "story":
        goal = args.idea
        runner = run_story_workflow
        step3_desc = f"Build claim-to-source table, angles, interview questions & outline using {args.model}"
    else:
        goal = args.problem
        runner = run_product_workflow
        step3_desc = f"Define user, check existing solutions, challenge assumptions & draft 1-page MVP using {args.model}"

    conn = ensure_dirs_and_memory()
    out_path = OUTPUTS_DIR / f"{args.command}-{slugify(goal)}.md"

    try:
        print(f"\n=== PROPOSED PLAN ({args.command}) ===")
        print(f"1. Read notes from: {KNOWLEDGE_DIR}")
        print(f"2. Search & fetch sources via Python HTTP for: {goal}")
        print(f"3. {step3_desc}")
        print(f"4. Run grounding/citation self-check & save to: {out_path}")
        print(
            "Guardrails active: untrusted-data framing, self-check audit, diff preview on overwrite."
        )

        if not ask_yes_no("\nApprove this plan?"):
            log_audit(conn, "plan_approval", f"{args.command}:{goal}", False)
            print("Cancelled before execution.")
            return
        log_audit(conn, "plan_approval", f"{args.command}:{goal}", True)

        memory_excerpt = CONTEXT_MD_PATH.read_text(encoding="utf-8", errors="replace")
        content, urls = runner(
            goal,
            api_key=api_key,
            model=args.model,
            knowledge_dir=KNOWLEDGE_DIR,
            memory_excerpt=memory_excerpt,
            step_callback=lambda msg: print(f"[STEP] {msg}"),
        )

        print("[STEP] Running citation & grounding self-check...")
        report = run_grounding_self_check(
            content,
            urls,
            api_key=api_key,
            model=args.model,
            require_external_urls=(args.command == "research"),
        )
        audit_block = (
            "\n\n---\n\n## Grounding Self-Check\n"
            f"- **Status:** {'PASS' if report.passed else 'WARN'}\n"
            f"- **Ungrounded URLs:** {', '.join(report.ungrounded_urls) if report.ungrounded_urls else 'None'}\n"
            f"- **Untagged bullet lines (heuristic):** {report.untagged_bullets}\n"
            f"- **Auditor notes:**\n{report.audit_notes}\n"
        )
        final_text = SYSTEM_GUARDRAILS + "\n---\n\n" + content.strip() + audit_block

        if out_path.exists():
            existing_text = out_path.read_text(encoding="utf-8", errors="replace")
            print(f"\n=== DIFF PREVIEW ({out_path.name}) ===")
            print(build_diff_preview(existing_text, final_text, out_path.name))
            if not ask_yes_no(
                f"\nFile already exists ({out_path.name}). Overwrite it?"
            ):
                log_audit(conn, "overwrite_file", str(out_path), False)
                print("Skipped writing output file.")
                return
            log_audit(conn, "overwrite_file", str(out_path), True)

        out_path.write_text(final_text, encoding="utf-8")
        append_decision_memory(args.command, goal, out_path)

        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO runs (workflow, goal, output_path, status, created_at) VALUES (?, ?, ?, ?, ?)",
            (args.command, goal, str(out_path), "completed", now),
        )
        conn.commit()
        log_audit(
            conn,
            f"save_{args.command}",
            f"{out_path} ({len(urls)} sources, grounding_passed={report.passed})",
            True,
        )
        print(
            f"\nSaved {args.command} output to: {out_path} (grounding={'PASS' if report.passed else 'WARN'})"
        )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
