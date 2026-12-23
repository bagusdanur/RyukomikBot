"""One-off diagnostic via REST (no gateway): project channel names + rename audit trail."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests
from config import TOKEN, GUILD_ID, PROJECT_CATEGORY_ID

API = "https://discord.com/api/v10"
HEADERS = {"Authorization": f"Bot {TOKEN}", "User-Agent": "RyukomikDiag/1.0"}
ACTION_NAMES = {10: "channel_create", 11: "channel_update", 12: "channel_delete"}


def get(path, **params):
    resp = requests.get(f"{API}{path}", headers=HEADERS, params=params, timeout=20)
    resp.raise_for_status()
    return resp.json()


def main():
    channels = get(f"/guilds/{GUILD_ID}/channels")
    cat = next((c for c in channels if str(c["id"]) == str(PROJECT_CATEGORY_ID)), None)
    print("CATEGORY:", repr(cat["name"]) if cat else "NOT FOUND", PROJECT_CATEGORY_ID)
    kids = sorted(
        [c for c in channels if c.get("parent_id") == str(PROJECT_CATEGORY_ID)],
        key=lambda c: c.get("position", 0),
    )
    for c in kids:
        print(f"  pos={c.get('position')} type={c.get('type')} {c['name']!r} id={c['id']}")

    print("\n--- AUDIT LOG: channel create/update/delete (latest 100) ---")
    entries = get(f"/guilds/{GUILD_ID}/audit-logs", limit=100)
    users = {u["id"]: u for u in entries.get("users", [])}
    found = 0
    for entry in entries.get("audit_log_entries", []):
        action = entry.get("action_type")
        if action not in ACTION_NAMES:
            continue
        opts = entry.get("options") or {}
        changes = {c["key"]: (c.get("old_value"), c.get("new_value")) for c in entry.get("changes", [])}
        name_change = changes.get("name")
        actor = users.get(entry.get("user_id"), {})
        actor_name = actor.get("global_name") or actor.get("username") or entry.get("user_id")
        target = opts.get("name") or entry.get("target_id")
        if name_change:
            found += 1
        print(
            f"{ACTION_NAMES[action]} | actor={actor_name} | target={target!r} | "
            f"name_change={name_change} | reason={entry.get('reason')!r}"
        )
    print(f"\nTotal rename-bearing entries: {found}")


if __name__ == "__main__":
    main()
