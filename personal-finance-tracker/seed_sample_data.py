from finance_tracker import add_transaction, connect_db, init_db, set_budget

SAMPLE_ENTRIES = [
    ("income", 180000.0, "Salary / Stipend", "2026-11-01", "Monthly stipend"),
    ("expense", 42000.0, "Food", "2026-11-03", "Groceries and meals"),
    ("expense", 18500.0, "Data & Utilities", "2026-11-05", "Internet bundle"),
    ("expense", 15000.0, "Transport", "2026-11-09", "Commute"),
    ("income", 35000.0, "Freelance", "2026-11-18", "Small script gig"),
    ("expense", 24000.0, "Tools & Learning", "2026-11-22", "Books and hosting"),
    ("income", 180000.0, "Salary / Stipend", "2026-12-01", "Monthly stipend"),
    ("expense", 49500.0, "Food", "2026-12-04", "Groceries and meals"),
    ("expense", 19000.0, "Transport", "2026-12-10", "Commute"),
    ("expense", 12500.0, "Data & Utilities", "2026-12-14", "Power and data top-up"),
]

SAMPLE_BUDGETS = [
    ("2026-12", "Food", 55000.0),
    ("2026-12", "Transport", 20000.0),
    ("2026-12", "Data & Utilities", 20000.0),
    ("2026-12", "Tools & Learning", 25000.0),
]


def main() -> None:
    db_name = "sample_finance.db"
    conn = connect_db(db_name)
    init_db(conn)
    try:
        existing = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        if existing == 0:
            for kind, amount, category, tx_date, note in SAMPLE_ENTRIES:
                add_transaction(conn, kind, amount, category, tx_date, note)
            for month, category, target in SAMPLE_BUDGETS:
                set_budget(conn, month, category, target)
            print(f"Seeded {db_name} with sample transactions and budgets.")
        else:
            print(f"{db_name} already has {existing} transactions; skipped seeding.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
