import sqlite3
from bs4 import BeautifulSoup
import requests


# Step 1: Connect to SQLite database
print("Step 1: Connecting to SQLite database ('jobs.db')...")
conn = sqlite3.connect("jobs.db")
cursor = conn.cursor()

# Create table with a UNIQUE constraint on the job URL
# This is the secret to deduplication: SQLite will reject duplicate URLs automatically!

cursor.execute("""
    CREATE TABLE IF NOT EXISTS job_listings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT,
        company TEXT,
        location TEXT,
        url TEXT UNIQUE
    )
""")
conn.commit()

# Step 2: Fecth job board page

url = "https://realpython.github.io/fake-jobs/"
print(f"Step 2: Scraping listings from {url}...")

response = requests.get(url)
if response.status_code != 200:
    print(f"Failed to fetch page. Status code: {response.status_code}")
    conn.close()
    exit()

soup = BeautifulSoup(response.text, "html.parser")
job_cards = soup.find_all("div", class_="card-content")

new_jobs_added = 0
duplicates_skipped = 0

# Step 3: Extract and store with deduplication
for card in job_cards:
    title_elem = card.find("h2", class_="title")
    company_elem = card.find("h3", class_="company")
    location_elem = card.find("p", class_="location")
    links = card.find_all("a")

    if title_elem and company_elem and links:
        title = title_elem.text.strip()
        company = company_elem.text.strip()
        location = location_elem.text.strip() if location_elem else "Remote"
        job_url = links[1]["href"]  # The apply linl

        try:
            # INSERT OR IGNORE uses our UNIQUE constraint on 'url' to skip duplicates
            cursor.execute(
                """
                    INSERT OR IGNORE INTO job_listings (title, company, location, url)
                    VALUES (?, ?, ?, ?)
                """,
                (title, company, location, job_url),
            )

            # Check if a row was actually inserted or ignore
            if cursor.rowcount > 0:
                new_jobs_added += 1
            else:
                duplicates_skipped += 1

        except sqlite3.Error as e:
            print(f"Database error: {e}")

# Commit changes and close connection
conn.commit()
conn.close()

print("\n--- Scraping Summary ---")
print(f"Successfully added {new_jobs_added} new unique jobs to database.")
print(f"Skipped {duplicates_skipped} duplicate listings already in database.")
print(f"[Success] Job pipeline execution complete!")
