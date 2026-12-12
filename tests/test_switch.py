import switch


def torrent(**overrides):
    base = {
        "category": "radarr",
        "state": "stalledDL",
        "dlspeed": 0,
        "completed": 100,
        "hash": "abc",
        "name": "Example",
    }
    base.update(overrides)
    return base


def test_queued_with_no_seeds_is_left_alone():
    assert switch.decide(torrent(state="queuedDL", dlspeed=0), None) == "skip"


def test_fast_download_is_left_alone():
    assert switch.decide(torrent(state="downloading", dlspeed=4_000_000), None) == "skip"


def test_stalled_is_recorded_on_the_first_sight():
    assert switch.decide(torrent(), None) == "record"


def test_stalled_with_no_new_bytes_switches():
    assert switch.decide(torrent(completed=100), 100) == "switch"


def test_slow_download_that_gained_bytes_is_kept():
    item = torrent(state="downloading", dlspeed=10_000, completed=200)
    assert switch.decide(item, 100) == "record"


def test_slow_download_with_no_new_bytes_switches():
    item = torrent(state="downloading", dlspeed=10_000, completed=100)
    assert switch.decide(item, 100) == "switch"


def test_seeding_is_left_alone():
    assert switch.decide(torrent(state="stalledUP", completed=100), 100) == "skip"


def test_queue_id_matches_hash_ignoring_case():
    records = [{"id": 7, "downloadId": "ABC"}, {"id": 8, "downloadId": "zzz"}]
    assert switch.queue_id_for(records, "abc") == 7
    assert switch.queue_id_for(records, "missing") is None


def test_switch_stuck_pauses_and_replaces_only_the_stalled_repeat():
    paused = []
    replaced = []
    torrents = [
        torrent(hash="dead", name="Sleep", completed=50),
        torrent(hash="live", name="Brazil", state="downloading", dlspeed=4_000_000, completed=10),
        torrent(hash="wait", name="Queued", state="queuedDL", completed=0),
    ]
    nxt = switch.switch_stuck(
        torrents,
        {"dead": 50},
        paused.append,
        replaced.append,
        [{"id": 3, "downloadId": "dead"}],
    )
    assert paused == ["dead"]
    assert replaced == [3]
    assert nxt == {}
