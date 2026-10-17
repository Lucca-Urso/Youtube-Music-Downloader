import random
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import matching
import providers
import yt_downloader

WORKERS = {"youtube": 3, "soundcloud": 2}
SLEEP_ARGUMENTS = {
    "youtube": ["--sleep-requests", "2", "--sleep-interval", "6", "--max-sleep-interval", "13"],
    "soundcloud": ["--sleep-requests", "1", "--sleep-interval", "8", "--max-sleep-interval", "15"],
}
RATE_LIMITS = {"youtube": (500, 3600), "soundcloud": (300, 600)}
BACKOFF_STEPS = (30, 60, 120, 300, 900)
BLOCK_PATTERNS = ("429", "too many requests", "sign in to confirm", "not a bot", "rate limit", "rate-limit")
TRANSIENT_PATTERNS = ("403", "forbidden", "timed out", "connection reset", "temporarily")
MAX_BLOCK_RETRIES = 2
MAX_TRANSIENT_RETRIES = 1
TRANSIENT_RETRY_DELAY = 8


def is_block_error(error_text):
    text = (error_text or "").lower()
    return any(pattern in text for pattern in BLOCK_PATTERNS)


def is_transient_error(error_text):
    text = (error_text or "").lower()
    return not is_block_error(text) and any(pattern in text for pattern in TRANSIENT_PATTERNS)


class RateLimiter:
    def __init__(self, limits=RATE_LIMITS, clock=time.monotonic, sleeper=time.sleep):
        self.limits = limits
        self.clock = clock
        self.sleeper = sleeper
        self.history = {name: deque() for name in limits}
        self.lock = threading.Lock()

    def acquire(self, provider):
        if provider not in self.limits:
            return

        limit, window = self.limits[provider]

        while True:
            with self.lock:
                now = self.clock()
                stamps = self.history[provider]

                while stamps and now - stamps[0] >= window:
                    stamps.popleft()

                if len(stamps) < limit:
                    stamps.append(now)
                    return

                wait = window - (now - stamps[0])

            self.sleeper(max(wait, 0.1))


class Coordinator:
    def __init__(self, workers=None, limits=RATE_LIMITS, clock=time.monotonic, sleeper=time.sleep):
        self.workers = dict(workers or WORKERS)
        self.clock = clock
        self.sleeper = sleeper
        self.limiter = RateLimiter(limits=limits, clock=clock, sleeper=sleeper)
        self.slots = {name: threading.BoundedSemaphore(count) for name, count in self.workers.items()}
        self.lock = threading.Lock()
        self.engines = set()
        self.resume_at = 0.0
        self.paused_reason = None
        self.block_count = 0

    def register(self, engine):
        with self.lock:
            self.engines.add(engine)

    def unregister(self, engine):
        with self.lock:
            self.engines.discard(engine)

            if not self.engines:
                self.block_count = 0

    def active_jobs(self, provider):
        with self.lock:
            return sum(1 for engine in self.engines if engine.uses(provider))

    def acquire_slot(self, provider, cancel_event):
        slot = self.slots.get(provider)

        if slot is None:
            return True

        while not cancel_event.is_set():
            if slot.acquire(timeout=0.5):
                return True

        return False

    def release_slot(self, provider):
        slot = self.slots.get(provider)

        if slot is not None:
            try:
                slot.release()
            except ValueError:
                pass

    def sleep_arguments(self, provider):
        base_arguments = SLEEP_ARGUMENTS.get(provider)

        if not base_arguments:
            return None

        jobs = max(1, self.active_jobs(provider))
        scaled = []
        iterator = iter(base_arguments)

        for flag in iterator:
            value = next(iterator)

            if flag in ("--sleep-interval", "--max-sleep-interval"):
                value = str(round(float(value) * (1 + 0.5 * (jobs - 1))))

            scaled.extend([flag, value])

        return scaled

    def pause(self, reason, jitter=random.uniform):
        with self.lock:
            step = BACKOFF_STEPS[min(self.block_count, len(BACKOFF_STEPS) - 1)]
            self.block_count += 1
            delay = step + jitter(0, step * 0.2)
            self.resume_at = max(self.resume_at, self.clock() + delay)
            self.paused_reason = reason

        return delay

    def remaining_pause(self):
        with self.lock:
            return self.resume_at - self.clock()


_SHARED = {}
_SHARED_LOCK = threading.Lock()


def shared_coordinator():
    with _SHARED_LOCK:
        if "coordinator" not in _SHARED:
            _SHARED["coordinator"] = Coordinator()

        return _SHARED["coordinator"]


class DownloadEngine:
    def __init__(self, output_directory, ffmpeg_path, clients=None, on_event=None, template="%(title)s.%(ext)s",
                 workers=None, clock=time.monotonic, sleeper=time.sleep, jitter=random.uniform, coordinator=None):
        self.output_directory = output_directory
        self.ffmpeg_path = ffmpeg_path
        self.template = template
        self.clients = clients if clients is not None else {}
        self.on_event = on_event or (lambda kind, payload: None)
        self.workers = workers or WORKERS
        self.clock = clock
        self.sleeper = sleeper
        self.jitter = jitter
        self.coordinator = coordinator or (Coordinator(workers=self.workers, clock=clock, sleeper=sleeper) if workers else shared_coordinator())
        self.limiter = self.coordinator.limiter
        self.lock = threading.Lock()
        self.script_directory = yt_downloader.get_script_directory()
        self.providers_in_use = set()
        self.active = {}
        self.results = []
        self.cancel_event = threading.Event()
        self.skipped = []

    def uses(self, provider):
        return provider in self.providers_in_use

    @property
    def resume_at(self):
        return self.coordinator.resume_at

    @resume_at.setter
    def resume_at(self, value):
        self.coordinator.resume_at = value

    @property
    def paused_reason(self):
        return self.coordinator.paused_reason

    @property
    def block_count(self):
        return self.coordinator.block_count

    def emit(self, kind, payload):
        self.on_event(kind, payload)

    def cancel(self):
        self.cancel_event.set()
        self.resume_at = 0.0

    @property
    def cancelled(self):
        return self.cancel_event.is_set()

    def snapshot(self):
        remaining = self.coordinator.remaining_pause()

        with self.lock:
            paused = remaining > 0 and not self.cancelled
            return {
                "active": [dict(item) for item in self.active.values()],
                "paused": paused,
                "paused_reason": self.paused_reason if paused else None,
                "resume_in": max(0, round(remaining)) if paused else 0,
                "cancelled": self.cancelled,
                "shared_jobs": {name: self.coordinator.active_jobs(name) for name in self.providers_in_use},
            }

    def set_active(self, track, provider, retrying):
        with self.lock:
            self.active[track["id"]] = {
                "id": track["id"],
                "title": track["title"],
                "provider": provider,
                "retrying": retrying,
                "stage": "Starting",
                "percent": None,
                "message": "Starting",
            }

    def report_line(self, track, line):
        info = yt_downloader.describe_output_line(line)

        if not info:
            return

        with self.lock:
            item = self.active.get(track["id"])

            if item is None:
                return

            if info["stage"]:
                item["stage"] = info["stage"]

            if info["percent"] is not None:
                item["percent"] = info["percent"]

            item["message"] = info["message"]

    def clear_active(self, track):
        with self.lock:
            self.active.pop(track["id"], None)

    def wait_if_paused(self):
        while not self.cancelled:
            remaining = self.coordinator.remaining_pause()

            if remaining <= 0:
                return

            self.sleeper(min(remaining, 1.0))

    def pause(self, reason):
        delay = self.coordinator.pause(reason, self.jitter)
        self.emit("paused", {"reason": reason, "seconds": round(delay)})
        return delay

    def download_once(self, candidate, provider, track=None):
        video = {**candidate, "source": provider}
        return yt_downloader.download_video(
            video, self.output_directory, self.template, self.script_directory, self.ffmpeg_path,
            capture=True, sleep_arguments=self.coordinator.sleep_arguments(provider),
            on_line=(lambda line: self.report_line(track, line)) if track is not None else None,
            cancel_event=self.cancel_event,
        )

    def attempt(self, track, candidate, provider, retrying):
        blocks = 0
        transient = 0

        while True:
            self.wait_if_paused()

            if self.cancelled:
                return False, "Cancelled"

            if not self.coordinator.acquire_slot(provider, self.cancel_event):
                return False, "Cancelled"

            try:
                self.limiter.acquire(provider)
                self.set_active(track, provider, retrying)
                return_code, error_text = self.download_once(candidate, provider, track)
            finally:
                self.coordinator.release_slot(provider)

            if return_code == 0:
                return True, None

            if self.cancelled or return_code == yt_downloader.CANCELLED_RETURN_CODE:
                return False, "Cancelled"

            if is_block_error(error_text) and blocks < MAX_BLOCK_RETRIES:
                blocks += 1
                self.pause(error_text)
                self.emit("attempt", {"track": track, "provider": provider, "status": "blocked", "error": error_text})
                continue

            if is_transient_error(error_text) and transient < MAX_TRANSIENT_RETRIES:
                transient += 1
                self.emit("attempt", {"track": track, "provider": provider, "status": "retrying", "error": error_text})
                self.sleeper(TRANSIENT_RETRY_DELAY + self.jitter(0, 4))
                continue

            return False, error_text

    def next_candidate(self, track, tried):
        order = [name for name in providers.DOWNLOAD_ORDER if name not in tried]

        if not order:
            return None, []

        try:
            match, attempts = matching.find_download_source(track, self.clients, order=order)
        except Exception as error:
            return None, [{"provider": order[0], "status": "error", "error": str(error), "score": None}]

        return match, attempts

    def process(self, track):
        if self.cancelled:
            with self.lock:
                self.skipped.append(track["id"])

            return

        candidate = dict(track)
        provider = candidate.get("source") or "youtube"
        tried = []
        retrying = False

        try:
            while True:
                last_candidate = candidate

                if candidate.get("unavailable"):
                    ok, error_text = False, candidate["unavailable"]
                else:
                    ok, error_text = self.attempt(track, candidate, provider, retrying)

                tried.append(provider)

                if ok:
                    self.finish(track, True, candidate, provider, None)
                    return

                if error_text == "Cancelled":
                    self.finish(track, False, last_candidate, provider, "Cancelled")
                    return

                self.emit("attempt", {"track": track, "provider": provider, "status": "failed", "error": error_text})
                candidate, attempts = self.next_candidate(track, tried)

                for item in attempts:
                    if item["status"] != "matched":
                        self.emit("attempt", {"track": track, "provider": item["provider"], "status": item["status"], "error": item.get("error")})

                if not candidate:
                    self.finish(track, False, last_candidate, provider, error_text)
                    return

                provider = candidate["source"]
                retrying = True
                self.emit("attempt", {"track": track, "provider": provider, "status": "retrying", "error": None})
        finally:
            self.clear_active(track)

    def finish(self, track, ok, candidate, provider, error_text):
        result = {
            "id": track["id"],
            "title": track["title"],
            "url": (candidate or track).get("url"),
            "provider": provider,
            "ok": ok,
            "error": error_text,
        }

        with self.lock:
            self.results.append(result)

        self.emit("finished", result)

    def run(self, tracks):
        groups = {}

        for track in tracks:
            groups.setdefault(track.get("source") or "youtube", []).append(track)

        self.providers_in_use = set(groups) | set(providers.DOWNLOAD_ORDER)
        self.coordinator.register(self)
        pools = []

        try:
            for source, items in groups.items():
                pool = ThreadPoolExecutor(max_workers=self.workers.get(source, 1))
                pools.append(pool)

                for track in items:
                    pool.submit(self.process, track)
        finally:
            for pool in pools:
                pool.shutdown(wait=True)

            self.coordinator.unregister(self)

        with self.lock:
            return list(self.results)
