import argparse
import csv
import sqlite3
from datetime import date
from pathlib import Path

DEFAULT_DB = "finance.db"

DEFAULT_CATEGORIES = [
    ("Food", "expense"),
    ("Transport", "expense"),
    ("Data & Utilities", "expense"),
    ("Tools & Learning", "expense"),
    ("Salary / Stipend", "income"),
    ("Freelance", "income"),
]


def connect_db(db_path: str = DEFAULT_DB) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL CHECK (kind IN ('income', 'expense'))
        );

        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tx_date TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('income', 'expense')),
            amount REAL NOT NULL CHECK (amount > 0),
            category_id INTEGER NOT NULL,
            note TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (category_id) REFERENCES categories(id)
        );

        CREATE TABLE IF NOT EXISTS monthly_budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            month TEXT NOT NULL CHECK (length(month) = 7),
            category_id INTEGER NOT NULL,
            target_amount REAL NOT NULL CHECK (target_amount > 0),
            UNIQUE (month, category_id),
            FOREIGN KEY (category_id) REFERENCES categories(id)
        );
        """
    )
    conn.executemany(
        "INSERT OR IGNORE INTO categories (name, kind) VALUES (?, ?)",
        DEFAULT_CATEGORIES,
    )
    conn.commit()


def ensure_category(conn: sqlite3.Connection, name: str, kind: str) -> int:
    clean_name = name.strip()
    conn.execute(
        "INSERT OR IGNORE INTO categories (name, kind) VALUES (?, ?)",
        (clean_name, kind),
    )
    row = conn.execute(
        "SELECT id FROM categories WHERE name = ?",
        (clean_name,),
    ).fetchone()
    conn.commit()
    return int(row[0])


def add_transaction(
    conn: sqlite3.Connection,
    kind: str,
    amount: float,
    category: str,
    tx_date: str,
    note: str,
) -> None:
    category_id = ensure_category(conn, category, kind)
    conn.execute(
        """
        INSERT INTO transactions (tx_date, kind, amount, category_id, note)
        VALUES (?, ?, ?, ?, ?)
        """,
        (tx_date, kind, amount, category_id, note.strip()),
    )
    conn.commit()
    print(f"Saved {kind}: {amount:.2f} [{category}] on {tx_date}")


def set_budget(
    conn: sqlite3.Connection,
    month: str,
    category: str,
    target_amount: float,
) -> None:
    category_id = ensure_category(conn, category, "expense")
    conn.execute(
        """
        INSERT INTO monthly_budgets (month, category_id, target_amount)
        VALUES (?, ?, ?)
        ON CONFLICT(month, category_id) DO UPDATE SET target_amount = excluded.target_amount
        """,
        (month.strip(), category_id, target_amount),
    )
    conn.commit()
    print(f"Set budget for {month} [{category}]: {target_amount:.2f}")


def list_transactions(conn: sqlite3.Connection, limit: int = 10) -> None:
    rows = conn.execute(
        """
        SELECT
            t.id,
            t.tx_date,
            t.kind,
            t.amount,
            c.name AS category,
            t.note
        FROM transactions t
        JOIN categories c ON t.category_id = c.id
        ORDER BY t.tx_date DESC, t.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()

    if not rows:
        print("No transactions recorded yet.")
        return

    print(f"\nLast {len(rows)} transactions:")
    for tx_id, tx_date, kind, amount, category, note in rows:
        note_part = f" — {note}" if note else ""
        print(
            f"  #{tx_id} | {tx_date} | {kind:<7} | {amount:>10.2f} | {category}{note_part}"
        )


def export_transactions_csv(conn: sqlite3.Connection, out_path: Path) -> None:
    rows = conn.execute(
        """
        SELECT
            t.id,
            t.tx_date,
            t.kind,
            t.amount,
            c.name AS category,
            t.note,
            t.created_at
        FROM transactions t
        JOIN categories c ON t.category_id = c.id
        ORDER BY t.tx_date ASC, t.id ASC
        """
    ).fetchall()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["id", "date", "kind", "amount", "category", "note", "created_at"]
        )
        writer.writerows(rows)

    print(f"Exported {len(rows)} transactions to {out_path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Personal Finance CLI Logger")
    parser.add_argument("--db", default=DEFAULT_DB, help="SQLite database file path")
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_parser = subparsers.add_parser("add", help="Add an income or expense entry")
    add_parser.add_argument("kind", choices=["income", "expense"])
    add_parser.add_argument("amount", type=float)
    add_parser.add_argument("category")
    add_parser.add_argument(
        "--date", default=date.today().isoformat(), help="YYYY-MM-DD"
    )
    add_parser.add_argument("--note", default="")

    budget_parser = subparsers.add_parser(
        "set-budget", help="Set monthly expense target"
    )
    budget_parser.add_argument("month", help="YYYY-MM, e.g. 2026-12")
    budget_parser.add_argument("category")
    budget_parser.add_argument("amount", type=float)

    list_parser = subparsers.add_parser("list", help="Show recent transactions")
    list_parser.add_argument("--limit", type=int, default=10)

    export_parser = subparsers.add_parser(
        "export-csv", help="Export transactions to CSV"
    )
    export_parser.add_argument("--out", default="outputs/transactions_export.csv")

    return parser


def main() -> None:
    args = build_parser().parse_args()
    conn = connect_db(args.db)
    init_db(conn)
    try:
        if args.command == "add":
            if args.amount <= 0:
                raise SystemExit("Amount must be greater than 0.")
            add_transaction(
                conn, args.kind, args.amount, args.category, args.date, args.note
            )
        elif args.command == "set-budget":
            if args.amount <= 0:
                raise SystemExit("Budget amount must be greater than 0.")
            set_budget(conn, args.month, args.category, args.amount)
        elif args.command == "list":
            list_transactions(conn, args.limit)
        elif args.command == "export-csv":
            export_transactions_csv(conn, Path(args.out))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
