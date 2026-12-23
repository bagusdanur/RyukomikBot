"""One-off: restore emoji prefixes on the Ryukomik project channels.

Non-destructive housekeeping no longer touches these, so this only needs to run once.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests
from config import TOKEN, GUILD_ID

API = "https://discord.com/api/v10"
HEADERS = {
    "Authorization": f"Bot {TOKEN}",
    "User-Agent": "RyukomikDiag/1.0",
    "Content-Type": "application/json",
    "X-Audit-Log-Reason": "Mengembalikan emoji channel project",
}

# channel_id -> desired name (emoji restored from Discord audit log history)
TARGETS = {
    1524467686665621607: "🆕・new-project",
    1524467702960488470: "🔥・update-project",
    1524467707079163908: "⛔・project-drop",
    1531572730715967502: "📋・project-request",
}


def main():
    resp = requests.get(f"{API}/guilds/{GUILD_ID}/channels", headers=HEADERS, timeout=20)
    resp.raise_for_status()
    current = {c["id"]: c for c in resp.json()}
    for channel_id, name in TARGETS.items():
        ch = current.get(str(channel_id))
        if not ch:
            print(f"SKIP {channel_id}: not found")
            continue
        if ch["name"] == name:
            print(f"OK   {channel_id}: already {name!r}")
            continue
        patch = requests.patch(
            f"{API}/channels/{channel_id}", headers=HEADERS, json={"name": name}, timeout=20
        )
        if patch.status_code == 200:
            print(f"DONE {channel_id}: {ch['name']!r} -> {name!r}")
        else:
            print(f"FAIL {channel_id}: {patch.status_code} {patch.text[:200]}")


if __name__ == "__main__":
    main()
