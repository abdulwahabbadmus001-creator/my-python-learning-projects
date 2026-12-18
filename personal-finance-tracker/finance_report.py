import argparse
import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

QUERY = """
SELECT
    t.id,
    t.tx_date,
    t.kind,
    t.amount,
    c.name AS category,
    t.note
FROM transactions t
JOIN categories c ON t.category_id = c.id
ORDER BY t.tx_date ASC, t.id ASC
"""


def load_transactions(db_path: Path) -> pd.DataFrame:
    if not db_path.exists():
        raise FileNotFoundError(
            f"Database not found: {db_path}. Run finance_tracker.py or seed_sample_data.py first."
        )
    conn = sqlite3.connect(db_path)
    try:
        df = pd.read_sql_query(QUERY, conn)
    finally:
        conn.close()

    if df.empty:
        return df

    df["tx_date"] = pd.to_datetime(df["tx_date"], errors="coerce")
    df["month"] = df["tx_date"].dt.to_period("M").astype(str)
    return df


def print_summary(df: pd.DataFrame, db_path: Path) -> None:
    print(f"\n=== Finance Report ({db_path}) ===")
    if df.empty:
        print("No transactions found in database.")
        return

    monthly = df.pivot_table(
        index="month",
        columns="kind",
        values="amount",
        aggfunc="sum",
        fill_value=0.0,
    ).reindex(columns=["income", "expense"], fill_value=0.0)
    monthly["net"] = monthly["income"] - monthly["expense"]

    print("\nMonthly Income vs. Expenses:")
    print(monthly.to_string(float_format=lambda x: f"{x:,.2f}"))

    total_income = float(monthly["income"].sum())
    total_expense = float(monthly["expense"].sum())
    total_net = total_income - total_expense
    print(
        f"\nOverall Totals -> Income: {total_income:,.2f} | "
        f"Expenses: {total_expense:,.2f} | Net: {total_net:,.2f}"
    )


def save_category_chart(df: pd.DataFrame, out_dir: Path) -> Path | None:
    expenses = df[df["kind"] == "expense"]
    if expenses.empty:
        print("No expense rows; skipped spending_by_category.png.")
        return None

    by_category = (
        expenses.groupby("category")["amount"].sum().sort_values(ascending=True)
    )

    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.barh(by_category.index, by_category.values, color="#2b6cb0")
    ax.set_title("Total Spending by Category")
    ax.set_xlabel("Amount")
    ax.set_ylabel("Category")
    ax.grid(axis="x", linestyle="--", alpha=0.4)
    fig.tight_layout()

    out_path = out_dir / "spending_by_category.png"
    fig.savefig(out_path, dpi=200)
    plt.close(fig)
    return out_path


def save_monthly_chart(df: pd.DataFrame, out_dir: Path) -> Path | None:
    if df.empty:
        print("No rows; skipped monthly_cashflow.png.")
        return None

    monthly = (
        df.pivot_table(
            index="month",
            columns="kind",
            values="amount",
            aggfunc="sum",
            fill_value=0.0,
        )
        .reindex(columns=["income", "expense"], fill_value=0.0)
        .sort_index()
    )

    x = range(len(monthly.index))
    width = 0.38

    fig, ax = plt.subplots(figsize=(8.5, 4.5))
    ax.bar(
        [i - width / 2 for i in x],
        monthly["income"],
        width=width,
        label="Income",
        color="#2f855a",
    )
    ax.bar(
        [i + width / 2 for i in x],
        monthly["expense"],
        width=width,
        label="Expense",
        color="#c53030",
    )
    ax.set_title("Monthly Income vs. Expenses")
    ax.set_xticks(list(x))
    ax.set_xticklabels(monthly.index, rotation=20, ha="right")
    ax.set_ylabel("Amount")
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    fig.tight_layout()

    out_path = out_dir / "monthly_cashflow.png"
    fig.savefig(out_path, dpi=200)
    plt.close(fig)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate finance summaries and charts."
    )
    parser.add_argument(
        "--db",
        default="finance.db",
        help="Path to SQLite database (default: finance.db; try sample_finance.db)",
    )
    parser.add_argument(
        "--out-dir",
        default="outputs",
        help="Directory for generated charts (default: outputs)",
    )
    args = parser.parse_args()

    db_path = Path(args.db)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    df = load_transactions(db_path)
    print_summary(df, db_path)

    cat_chart = save_category_chart(df, out_dir)
    month_chart = save_monthly_chart(df, out_dir)

    saved = [str(p) for p in (cat_chart, month_chart) if p is not None]
    if saved:
        print(f"Saved charts: {', '.join(saved)}")


if __name__ == "__main__":
    main()
