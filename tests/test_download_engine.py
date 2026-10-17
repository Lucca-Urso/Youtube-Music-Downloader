import threading
import time

import pytest

import download_engine
import matching
import yt_downloader
from download_engine import DownloadEngine, RateLimiter


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def track(track_id, source="youtube", title=None):
    return {"id": track_id, "title": title or f"Track {track_id}", "url": f"https://{source}/{track_id}", "source": source}


@pytest.fixture
def engine_factory(tmp_path, monkeypatch):
    def make(outcomes, workers=None, clients=None):
        clock = Clock()
        events = []
        calls = []
        lock = threading.Lock()

        def fake_download(video, output_directory, template, script_directory, ffmpeg_path, capture=False, sleep_arguments=None, on_line=None, cancel_event=None):
            with lock:
                calls.append({"id": video["id"], "source": video["source"], "sleep": sleep_arguments})
                queue = outcomes[(video["id"], video["source"])]
                result = queue.pop(0) if isinstance(queue, list) else queue

            return result

        monkeypatch.setattr(yt_downloader, "download_video", fake_download)
        engine = DownloadEngine(
            str(tmp_path), "/bin/ffmpeg", clients=clients or {}, on_event=lambda kind, payload: events.append((kind, payload)),
            workers=workers or {"youtube": 2, "soundcloud": 1}, clock=clock, sleeper=clock.sleep, jitter=lambda a, b: 0,
        )
        return engine, events, calls, clock

    return make


def test_is_block_error():
    assert download_engine.is_block_error("ERROR: HTTP Error 429: Too Many Requests")
    assert download_engine.is_block_error("Sign in to confirm you're not a bot")
    assert not download_engine.is_block_error("ERROR: HTTP Error 403: Forbidden")
    assert not download_engine.is_block_error(None)


def test_rate_limiter_blocks_when_window_is_full():
    clock = Clock()
    limiter = RateLimiter(limits={"youtube": (2, 60)}, clock=clock, sleeper=clock.sleep)

    limiter.acquire("youtube")
    limiter.acquire("youtube")
    start = clock.now
    limiter.acquire("youtube")

    assert clock.now - start == pytest.approx(60)
    limiter.acquire("unknown")


def test_engine_downloads_all_tracks_in_parallel_pools(engine_factory):
    engine, events, calls, _ = engine_factory({
        ("a", "youtube"): (0, None),
        ("b", "youtube"): (0, None),
        ("c", "soundcloud"): (0, None),
    })

    results = engine.run([track("a"), track("b"), track("c", "soundcloud")])

    assert sorted(r["id"] for r in results) == ["a", "b", "c"]
    assert all(r["ok"] for r in results)
    assert {c["id"]: c["sleep"] for c in calls}["a"] == download_engine.SLEEP_ARGUMENTS["youtube"]
    assert {c["id"]: c["sleep"] for c in calls}["c"] == download_engine.SLEEP_ARGUMENTS["soundcloud"]
    assert [kind for kind, _ in events].count("finished") == 3
    assert engine.snapshot() == {"active": [], "paused": False, "paused_reason": None, "resume_in": 0, "cancelled": False, "shared_jobs": {"youtube": 0, "soundcloud": 0}}


def test_engine_falls_back_to_another_provider(engine_factory, monkeypatch):
    engine, events, calls, _ = engine_factory({
        ("a", "youtube"): (1, "ERROR: Video unavailable"),
        ("sc1", "soundcloud"): (0, None),
    })
    monkeypatch.setattr(
        matching, "find_download_source",
        lambda t, clients, order=None: ({"id": "sc1", "title": "SC", "url": "https://sc/1", "source": "soundcloud", "score": 80},
                                        [{"provider": "soundcloud", "status": "matched", "error": None, "score": 80}]),
    )

    results = engine.run([track("a")])

    assert results == [{"id": "a", "title": "Track a", "url": "https://sc/1", "provider": "soundcloud", "ok": True, "error": None}]
    assert [c["source"] for c in calls] == ["youtube", "soundcloud"]
    statuses = [(p["provider"], p["status"]) for k, p in events if k == "attempt"]
    assert statuses == [("youtube", "failed"), ("soundcloud", "retrying")]


def test_engine_reports_failure_when_no_fallback_found(engine_factory, monkeypatch):
    engine, events, _, _ = engine_factory({("a", "youtube"): (1, "ERROR: unavailable")})
    monkeypatch.setattr(
        matching, "find_download_source",
        lambda t, clients, order=None: (None, [{"provider": "soundcloud", "status": "not_found", "error": None, "score": None}]),
    )

    results = engine.run([track("a")])

    assert results[0]["ok"] is False
    assert results[0]["error"] == "ERROR: unavailable"
    statuses = [(p["provider"], p["status"]) for k, p in events if k == "attempt"]
    assert statuses == [("youtube", "failed"), ("soundcloud", "not_found")]


def test_engine_handles_search_errors_during_fallback(engine_factory, monkeypatch):
    engine, events, _, _ = engine_factory({("a", "soundcloud"): (1, "ERROR: gone")})
    monkeypatch.setattr(matching, "find_download_source", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("down")))

    results = engine.run([track("a", "soundcloud")])

    assert results[0]["ok"] is False
    statuses = [(p["provider"], p["status"], p["error"]) for k, p in events if k == "attempt"]
    assert statuses == [("soundcloud", "failed", "ERROR: gone"), ("youtube", "error", "down")]


def test_engine_stops_when_every_provider_was_tried(engine_factory, monkeypatch):
    engine, _, _, _ = engine_factory({
        ("a", "youtube"): (1, "ERROR: x"),
        ("sc", "soundcloud"): (1, "ERROR: y"),
    })
    monkeypatch.setattr(
        matching, "find_download_source",
        lambda t, clients, order=None: ({"id": "sc", "title": "SC", "url": "u", "source": "soundcloud", "score": 80}, []),
    )

    results = engine.run([track("a")])

    assert results[0]["ok"] is False
    assert results[0]["provider"] == "soundcloud"
    assert results[0]["error"] == "ERROR: y"


def test_engine_pauses_on_block_and_retries_same_provider(engine_factory):
    engine, events, calls, clock = engine_factory({
        ("a", "youtube"): [(1, "ERROR: HTTP Error 429: Too Many Requests"), (0, None)],
    })

    start = clock.now
    results = engine.run([track("a")])

    assert results[0]["ok"] is True
    assert [c["source"] for c in calls] == ["youtube", "youtube"]
    paused = [p for k, p in events if k == "paused"]
    assert paused == [{"reason": "ERROR: HTTP Error 429: Too Many Requests", "seconds": 30}]
    assert clock.now - start >= 30
    assert [p["status"] for k, p in events if k == "attempt"] == ["blocked"]


def test_engine_gives_up_after_repeated_blocks(engine_factory, monkeypatch):
    engine, events, calls, _ = engine_factory({
        ("a", "youtube"): [(1, "429"), (1, "429"), (1, "429")],
    })
    monkeypatch.setattr(matching, "find_download_source", lambda *a, **k: (None, []))

    results = engine.run([track("a")])

    assert results[0]["ok"] is False
    assert len(calls) == 3
    assert [p["seconds"] for k, p in events if k == "paused"] == [30, 60]


def test_pause_backoff_grows_and_snapshot_reports_it(engine_factory):
    engine, _, _, clock = engine_factory({})

    for expected in (30, 60, 120, 300, 900, 900):
        assert engine.pause("blocked") == expected
        clock.now = engine.resume_at + 1

    engine.pause("again")
    snapshot = engine.snapshot()
    assert snapshot["paused"] is True
    assert snapshot["paused_reason"] == "again"
    assert snapshot["resume_in"] == 900


def test_active_tracking_and_wait_if_paused(engine_factory):
    engine, _, _, clock = engine_factory({})
    engine.set_active(track("a"), "youtube", True)

    assert engine.snapshot()["active"] == [
        {"id": "a", "title": "Track a", "provider": "youtube", "retrying": True, "stage": "Starting", "percent": None, "message": "Starting"}
    ]

    engine.report_line(track("a"), "[download]  43.2% of 5.12MiB at 1.20MiB/s ETA 00:03")
    item = engine.snapshot()["active"][0]
    assert item["percent"] == 43.2 and item["stage"] == "Downloading" and "1.20MiB/s" in item["message"]
    engine.report_line(track("a"), "[ExtractAudio] Destination: x.mp3")
    assert engine.snapshot()["active"][0]["stage"] == "Converting to MP3"
    engine.report_line(track("a"), "noise")
    engine.report_line(track("zzz"), "[ExtractAudio] x")

    engine.clear_active(track("a"))
    assert engine.snapshot()["active"] == []

    engine.resume_at = clock.now + 2.5
    engine.wait_if_paused()
    assert clock.now >= engine.resume_at


def test_next_candidate_without_remaining_providers(engine_factory):
    engine, _, _, _ = engine_factory({})

    assert engine.next_candidate(track("a"), ["youtube", "soundcloud"]) == (None, [])


def test_engine_skips_download_of_unavailable_track(engine_factory, monkeypatch):
    engine, events, calls, _ = engine_factory({("y1", "youtube"): (0, None)})
    monkeypatch.setattr(
        matching, "find_download_source",
        lambda t, clients, order=None: ({"id": "y1", "title": "YT", "url": "u", "source": "youtube", "score": 90}, []),
    )
    unavailable = {**track("a", "soundcloud"), "unavailable": "DRM protected"}

    results = engine.run([unavailable])

    assert results[0]["ok"] is True
    assert [c["source"] for c in calls] == ["youtube"]
    assert [(p["provider"], p["status"], p["error"]) for k, p in events if k == "attempt"][0] == ("soundcloud", "failed", "DRM protected")


def test_engine_defaults(tmp_path):
    engine = DownloadEngine(str(tmp_path), "/bin/ffmpeg")

    assert engine.workers is download_engine.WORKERS
    engine.emit("noop", {})


def test_transient_error_is_retried_on_same_provider(engine_factory):
    engine, events, calls, clock = engine_factory({
        ("a", "youtube"): [(1, "ERROR: unable to download video data: HTTP Error 403: Forbidden"), (0, None)],
    })

    results = engine.run([track("a")])

    assert results[0]["ok"] is True
    assert [c["source"] for c in calls] == ["youtube", "youtube"]
    assert [(p["status"], p["provider"]) for k, p in events if k == "attempt"] == [("retrying", "youtube")]
    assert not [1 for k, _ in events if k == "paused"]


def test_transient_error_gives_up_after_one_retry(engine_factory, monkeypatch):
    engine, events, calls, _ = engine_factory({("a", "youtube"): [(1, "403 Forbidden"), (1, "403 Forbidden")]})
    monkeypatch.setattr(matching, "find_download_source", lambda *a, **k: (None, []))

    results = engine.run([track("a")])

    assert results[0]["ok"] is False
    assert results[0]["url"] == "https://youtube/a"
    assert len(calls) == 2


def test_is_transient_error():
    assert download_engine.is_transient_error("HTTP Error 403: Forbidden")
    assert not download_engine.is_transient_error("HTTP Error 429")
    assert not download_engine.is_transient_error("This video is DRM protected")


def test_cancel_stops_pending_tracks_and_marks_running_as_cancelled(engine_factory, monkeypatch):
    engine, events, calls, _ = engine_factory({})
    seen_events = []

    def fake_download(video, *args, cancel_event=None, **kwargs):
        seen_events.append(cancel_event)
        engine.cancel()
        return yt_downloader.CANCELLED_RETURN_CODE, "Cancelled"

    monkeypatch.setattr(yt_downloader, "download_video", fake_download)

    results = engine.run([track("a"), track("b"), track("c")])

    assert seen_events == [engine.cancel_event]
    assert [(r["id"], r["ok"], r["error"]) for r in results] == [("a", False, "Cancelled")]
    assert sorted(engine.skipped) == ["b", "c"]
    assert engine.snapshot()["cancelled"] is True
    assert engine.snapshot()["paused"] is False
    assert [k for k, _ in events] == ["finished"]


def test_cancel_during_pause_wakes_immediately(engine_factory):
    engine, _, _, clock = engine_factory({})
    engine.pause("blocked")
    engine.cancel()

    engine.wait_if_paused()
    assert engine.attempt(track("a"), track("a"), "youtube", False) == (False, "Cancelled")


def make_coordinator(clock, workers=None):
    return download_engine.Coordinator(workers=workers or {"youtube": 2, "soundcloud": 1}, clock=clock, sleeper=clock.sleep)


def test_coordinator_scales_sleep_with_active_jobs():
    clock = Clock()
    coordinator = make_coordinator(clock)
    one = download_engine.DownloadEngine("/tmp", "/bin/ffmpeg", coordinator=coordinator, clock=clock, sleeper=clock.sleep)
    two = download_engine.DownloadEngine("/tmp", "/bin/ffmpeg", coordinator=coordinator, clock=clock, sleeper=clock.sleep)
    three = download_engine.DownloadEngine("/tmp", "/bin/ffmpeg", coordinator=coordinator, clock=clock, sleeper=clock.sleep)

    assert coordinator.sleep_arguments("youtube") == ["--sleep-requests", "2", "--sleep-interval", "6", "--max-sleep-interval", "13"]
    assert coordinator.sleep_arguments("unknown") is None

    for engine in (one, two, three):
        engine.providers_in_use = {"youtube"}
        coordinator.register(engine)

    assert coordinator.active_jobs("youtube") == 3
    assert coordinator.active_jobs("soundcloud") == 0
    assert coordinator.sleep_arguments("youtube") == ["--sleep-requests", "2", "--sleep-interval", "12", "--max-sleep-interval", "26"]

    coordinator.unregister(one)
    assert coordinator.sleep_arguments("youtube")[3] == "9"
    coordinator.unregister(two)
    coordinator.unregister(three)
    assert coordinator.active_jobs("youtube") == 0


def test_coordinator_slots_cap_concurrency_across_engines(monkeypatch):
    clock = Clock()
    coordinator = make_coordinator(clock, {"youtube": 2})
    running = []
    peak = []
    lock = threading.Lock()
    release = threading.Event()

    def fake_download(video, *args, **kwargs):
        with lock:
            running.append(video["id"])
            peak.append(len(running))

        release.wait(timeout=2)

        with lock:
            running.remove(video["id"])

        return 0, None

    monkeypatch.setattr(yt_downloader, "download_video", fake_download)
    engines = [
        download_engine.DownloadEngine("/tmp", "/bin/ffmpeg", coordinator=coordinator, workers={"youtube": 3}, clock=clock, sleeper=lambda s: time.sleep(0.01))
        for _ in range(3)
    ]
    threads = [threading.Thread(target=engine.run, args=([track(f"{i}-{n}") for n in range(2)],)) for i, engine in enumerate(engines)]
    [t.start() for t in threads]
    time.sleep(0.3)
    release.set()
    [t.join() for t in threads]

    assert max(peak) <= 2
    assert sum(len(engine.results) for engine in engines) == 6


def test_coordinator_pause_is_shared_between_engines():
    clock = Clock()
    coordinator = make_coordinator(clock)
    first = download_engine.DownloadEngine("/tmp", "/bin/ffmpeg", coordinator=coordinator, clock=clock, sleeper=clock.sleep, jitter=lambda a, b: 0)
    second = download_engine.DownloadEngine("/tmp", "/bin/ffmpeg", coordinator=coordinator, clock=clock, sleeper=clock.sleep, jitter=lambda a, b: 0)

    assert first.pause("429") == 30
    assert second.snapshot()["paused"] is True
    assert second.snapshot()["resume_in"] == 30
    assert second.pause("again") == 60
    assert first.block_count == 2

    coordinator.register(first)
    coordinator.unregister(first)
    assert coordinator.block_count == 0


def test_coordinator_slot_acquire_gives_up_when_cancelled():
    clock = Clock()
    coordinator = make_coordinator(clock, {"youtube": 1})
    cancel = threading.Event()
    assert coordinator.acquire_slot("youtube", cancel) is True
    cancel.set()
    assert coordinator.acquire_slot("youtube", cancel) is False
    assert coordinator.acquire_slot("unknown", cancel) is True
    coordinator.release_slot("youtube")
    coordinator.release_slot("youtube")
    coordinator.release_slot("unknown")


def test_shared_coordinator_is_a_singleton():
    assert download_engine.shared_coordinator() is download_engine.shared_coordinator()
    engine = download_engine.DownloadEngine("/tmp", "/bin/ffmpeg")
    assert engine.coordinator is download_engine.shared_coordinator()
    engine.resume_at = 0.0
