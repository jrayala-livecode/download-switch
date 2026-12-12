#!/usr/bin/env python3
"""Pause a Radarr torrent that made no progress across two runs, then ask for another release."""

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

SPEED_FLOOR = 32 * 1024
STATE_NAME = "state.json"


def candidate(torrent):
    if (torrent.get("category") or "") != "radarr":
        return False
    state = torrent.get("state") or ""
    if state == "stalledDL":
        return True
    if state in ("downloading", "forcedDL"):
        return (torrent.get("dlspeed") or 0) < SPEED_FLOOR
    return False


def decide(torrent, previous):
    """Return skip, record, or switch. previous is the last saved completed-byte count or None."""
    if not candidate(torrent):
        return "skip"
    completed = int(torrent.get("completed") or 0)
    if previous is None:
        return "record"
    if completed > int(previous):
        return "record"
    return "switch"


def queue_id_for(records, info_hash):
    want = (info_hash or "").lower()
    for rec in records:
        if (rec.get("downloadId") or "").lower() == want:
            return rec.get("id")
    return None


def load_state(path):
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def save_state(path, state):
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def qbit_torrents(container):
    out = subprocess.check_output(
        [
            "docker", "exec", container, "wget", "-qO-",
            "http://127.0.0.1:8080/api/v2/torrents/info?category=radarr",
        ],
        text=True,
    )
    data = json.loads(out or "[]")
    if not isinstance(data, list):
        raise RuntimeError("qBittorrent did not return a torrent list")
    return data


def qbit_pause(container, info_hash):
    data = "hashes=" + info_hash
    errors = []
    for path in ("torrents/stop", "torrents/pause"):
        proc = subprocess.run(
            [
                "docker", "exec", container, "wget", "-qO-",
                "--post-data", data,
                "http://127.0.0.1:8080/api/v2/" + path,
            ],
            text=True,
            capture_output=True,
        )
        if proc.returncode == 0:
            return
        errors.append(proc.stderr.strip() or proc.stdout.strip() or path)
    raise RuntimeError("qBittorrent pause failed: " + "; ".join(errors))


def _radarr_request(url, key, path, method="GET"):
    req = urllib.request.Request(
        url.rstrip("/") + path,
        headers={"X-Api-Key": key},
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"Radarr {method} {path} -> {exc.code} {detail}") from exc
    if not body:
        return None
    return json.loads(body)


def radarr_queue(url, key):
    page = 1
    records = []
    while page < 20:
        data = _radarr_request(url, key, f"/api/v3/queue?page={page}&pageSize=200")
        if isinstance(data, list):
            return data
        batch = (data or {}).get("records") or []
        records.extend(batch)
        total = (data or {}).get("totalRecords", len(records))
        if not batch or len(records) >= total:
            return records
        page += 1
    return records


def radarr_replace(url, key, queue_id):
    query = "removeFromClient=true&blocklist=true&skipRedownload=false"
    _radarr_request(url, key, f"/api/v3/queue/{queue_id}?{query}", method="DELETE")


def switch_stuck(torrents, previous, pause, replace, queue_records):
    """Apply decide. pause(hash) and replace(queue_id) are injected. Returns the next state."""
    nxt = {}
    for torrent in torrents:
        info_hash = torrent.get("hash") or ""
        action = decide(torrent, previous.get(info_hash))
        if action == "skip":
            continue
        if action == "record":
            nxt[info_hash] = int(torrent.get("completed") or 0)
            continue
        name = torrent.get("name") or info_hash
        pause(info_hash)
        queue_id = queue_id_for(queue_records, info_hash)
        if queue_id is None:
            print(f"paused {name}; Radarr has no queue item", file=sys.stderr)
            continue
        replace(queue_id)
        print(f"switch {name}")
    return nxt


def main():
    url = os.environ.get("RADARR_URL", "http://127.0.0.1:7878")
    key = os.environ.get("RADARR_API_KEY", "")
    container = os.environ.get("QBIT_CONTAINER", "qbittorrent")
    if not key:
        raise SystemExit("RADARR_API_KEY is missing")
    state_path = Path(os.environ.get("STATE_PATH", Path(__file__).resolve().parent / STATE_NAME))
    previous = load_state(state_path)
    torrents = qbit_torrents(container)
    records = radarr_queue(url, key)
    nxt = switch_stuck(
        torrents,
        previous,
        lambda info_hash: qbit_pause(container, info_hash),
        lambda queue_id: radarr_replace(url, key, queue_id),
        records,
    )
    save_state(state_path, nxt)


if __name__ == "__main__":
    main()
