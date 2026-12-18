# Personal Finance & Expense Tracker

A command-line personal finance logger and reporting tool built with **Python**, **SQLite**, **Pandas**, and **Matplotlib**. This is the second project in my public data engineering portfolio following the Python and SQL tracks in Harvard's CS50x.

## Project Scope & Transparency

I have not yet completed formal coursework in statistics or machine learning. I built this project out of curiosity to practice relational database design (`FOREIGN KEY`, `CHECK`, and `UNIQUE` constraints), SQL aggregations, Pandas pivot tables, and data visualization.

I collaborated with **Gemini** as a learning partner to break down concepts, structure the scripts, and debug issues along the way. Every command and script below was run and tested locally in my workflow.

## Project Structure

```text
personal-finance-tracker/
├── .gitignore
├── README.md
├── requirements.txt
├── finance_tracker.py      # CLI: add entries, set budgets, list, export CSV
├── finance_report.py       # Pandas summaries, budget variance, and PNG charts
├── seed_sample_data.py     # Generates synthetic sample_finance.db for testing
└── outputs/                # Generated CSV exports and charts (ignored in Git)
    └── .gitkeep