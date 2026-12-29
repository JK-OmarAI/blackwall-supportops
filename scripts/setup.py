"""Generate local-only keys once. Never overwrite a working environment."""
import secrets
from pathlib import Path

target = Path(__file__).resolve().parents[1] / ".env"
with target.open("x", encoding="ascii") as f:
    for key in ("DB_PASSWORD", "OPS_KEY", "WEBHOOK_KEY", "APPROVAL_KEY"):
        f.write(key + "=" + secrets.token_hex(32) + "\n")
print("Created .env. Keep it private. Use OPS_KEY to unlock the local dashboard.")
