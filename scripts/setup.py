"""Generate local database passwords exactly once."""

from pathlib import Path
from secrets import token_hex

root = Path(__file__).resolve().parents[1]
target = root / ".env"
if target.exists():
    print("Keeping existing .env")
else:
    lines = (root / ".env.example").read_text().splitlines()
    with target.open("x", encoding="utf-8") as output:
        for line in lines:
            if line.endswith("_PASSWORD="):
                line += token_hex(32)
            output.write(line + "\n")
    target.chmod(0o600)
    print("Created private .env. Keep it with your local database backup.")
