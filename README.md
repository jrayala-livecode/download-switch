# download-switch

A timer job for a Radarr + qBittorrent movie box. qBittorrent only runs a few downloads at once. A torrent that has already started and then stalled keeps one of those slots, so the rest of the queue waits.

This script pauses that torrent and tells Radarr to blocklist the release and search for a different one.

## What it changes

A torrent is eligible only when all of these are true:

- Its qBittorrent category is `radarr`.
- It is `stalledDL`, or it is `downloading` / `forcedDL` slower than 32 KB/s.
- The same info-hash made no progress since the previous run.

The first time a torrent looks stuck, the script only records how many bytes are complete. The next run switches it if those bytes have not increased. A one-off stall is not enough.

Queued torrents are ignored, even when they report zero seeds. They have not been tried yet. Finished and seeding torrents are ignored. A download that is still gaining bytes is ignored, however slow it is, once it is above 32 KB/s.

On a switch the script:

1. Pauses the torrent in qBittorrent (`torrents/stop`, or `torrents/pause` on older clients).
2. Asks Radarr to remove that queue item, blocklist the release, and search again (`skipRedownload=false`).

If Radarr has no queue row for that hash, the torrent is paused and a line is written to stderr. Nothing is blocklisted.

## Requirements

- Python 3.9 or newer. The script uses the standard library only.
- Docker, and permission to run `docker exec`.
- A qBittorrent container with `wget` inside it. The default container name is `qbittorrent`. The script calls `http://127.0.0.1:8080` from inside that container, so the WebUI password is not used.
- Radarr's API v3, reachable from the host that runs the script.
- Movie torrents in the qBittorrent category `radarr`, which is what Radarr uses when qBittorrent is its download client.

## Configure

```sh
cp example.env .env
chmod 600 .env
```

| Variable | Meaning |
|---|---|
| `RADARR_URL` | Radarr base URL. Default `http://127.0.0.1:7878`. |
| `RADARR_API_KEY` | Radarr API key from Settings → General, or from `config.xml`. Required. |
| `QBIT_CONTAINER` | Docker container name. Default `qbittorrent`. |
| `STATE_PATH` | Optional path for the progress file. Default `state.json` next to `switch.py`. |

Do not commit `.env` or `state.json`.

## Run once

```sh
set -a
. ./.env
set +a
python3 switch.py
```

No output means nothing was switched. `switch <name>` means Radarr was asked for another release. The first successful run only writes `state.json`.

## Run every 10 minutes

The unit files expect the checkout at `~/download-switch`.

```sh
mkdir -p ~/.config/systemd/user
cp download-switch.service download-switch.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now download-switch.timer
```

`loginctl enable-linger "$USER"` keeps the timer running when you are logged out.

```sh
systemctl --user list-timers download-switch.timer
journalctl --user -u download-switch.service
```

## Tests

```sh
python3 -m pip install pytest
python3 -m pytest
```
