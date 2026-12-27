"""Show what people thought of the answers, bad ones first."""

import argparse
from collections import Counter
from pathlib import Path

from reliability_lab.database import Database

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("database", type=Path, nargs="?", default=Path("chats.db"))
path = parser.parse_args().database
if not path.exists():
    parser.error(f"{path} does not exist yet. Chat with the agent first.")

rated = Database(path).rated()
bad = [row for row in rated if row["thumb"] == "down"]
print(f"Thumbs up: {len(rated) - len(bad)}. Thumbs down: {len(bad)}.")
for reason, count in Counter(row["reason"] or "no reason given" for row in bad).most_common():
    print(f"  {reason}: {count}")
for row in bad:
    print(f"\nChat {row['chat_id']}, answer {row['number']}, {row['model']}, {row['reason'] or 'no reason given'}")
    print(f"  Customer: {row['customer']}\n  Agent: {row['reply']}")
