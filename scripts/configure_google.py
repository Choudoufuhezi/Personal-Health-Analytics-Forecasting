"""Install a Google Web client into the private local .env without printing credentials."""

import base64
import json
import os
import re
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def configure(env: Path, client_file: Path, owner: str) -> None:
    if not env.exists():
        raise ValueError("Run python scripts/setup.py first.")
    lines = env.read_text(encoding="utf-8").splitlines()
    current = dict(
        line.split("=", 1) for line in lines if "=" in line and not line.startswith("#")
    )
    port = current.get("DASHBOARD_PORT") or "5173"
    callback = f"http://127.0.0.1:{port}/api/v1/google/callback"
    client = json.loads(client_file.read_text(encoding="utf-8")).get("web", {})
    if callback not in client.get("redirect_uris", []):
        raise ValueError(
            f"Download a Web application client with this redirect URI: {callback}"
        )
    if not re.fullmatch(r"[a-zA-Z0-9._+-]+@[a-zA-Z0-9.-]+", owner):
        raise ValueError("Enter the Google account email.")
    if current.get("GOOGLE_OWNER_EMAIL", "").lower() not in ("", owner.lower()):
        raise ValueError(
            "The configured owner cannot be replaced by this setup command."
        )
    values = {
        "GOOGLE_CLIENT_ID": client.get("client_id", ""),
        "GOOGLE_CLIENT_SECRET": client.get("client_secret", ""),
        "GOOGLE_OWNER_EMAIL": owner.lower(),
        "GOOGLE_TOKEN_KEY": current.get("GOOGLE_TOKEN_KEY")
        or base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
    }
    if not all(re.fullmatch(r"[a-zA-Z0-9._@+=-]+", v) for v in values.values()):
        raise ValueError("Invalid or missing client settings.")
    retained = [line for line in lines if line.partition("=")[0] not in values]
    retained.extend(f"{name}={value}" for name, value in values.items())
    temporary = env.with_name(".env.google-" + secrets.token_hex(8))
    with os.fdopen(
        os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8"
    ) as output:
        output.write("\n".join(retained) + "\n")
    temporary.replace(env)


if __name__ == "__main__":
    path = Path(
        input("Google Web client JSON file path: ").strip().strip('"')
    ).expanduser()
    email = input("Owner Google email: ").strip()
    try:
        configure(ROOT / ".env", path, email)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
    print("Configured. Run docker compose up -d --build --wait and open Personal.")
