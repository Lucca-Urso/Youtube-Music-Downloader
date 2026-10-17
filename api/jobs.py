import threading
import time
import uuid

from api import base

MAX_JOBS = 3
DEFAULT_JOB = "main"


class Job:
    def __init__(self, job_id, kind="download"):
        self.id = job_id
        self.kind = kind
        self.label = None
        self.created_at = time.time()
        self.analysis = base.JobStatus(**ANALYSIS_DEFAULTS)
        self.download = base.JobStatus(**DOWNLOAD_DEFAULTS)
        self.sync = base.JobStatus(**SYNC_DEFAULTS)
        self.chain = base.JobStatus(**CHAIN_DEFAULTS)
        self.engine = None
        self.cancel_requested = False

    def busy(self):
        return any(status.get("running") for status in (self.analysis, self.download, self.sync, self.chain))

    def summary(self):
        download = self.download.snapshot()
        sync = self.sync.snapshot()
        analysis = self.analysis.snapshot()
        chain = self.chain.snapshot()
        engine = self.engine
        active = engine.snapshot()["active"] if engine else []

        if download["running"]:
            stage = "downloading"
        elif chain["running"]:
            stage = chain["stage"] or "working"
        elif sync["running"]:
            stage = "comparing" if sync["phase"] in ("fetching", "comparing") else "matching"
        elif analysis["running"]:
            stage = "analyzing"
        else:
            stage = "idle"

        return {
            "id": self.id,
            "kind": self.kind,
            "label": self.label or sync["playlist"] or analysis["playlist"] or download["output_directory"] or "New job",
            "stage": stage,
            "busy": self.busy(),
            "cancel_requested": self.cancel_requested,
            "done": len(download["items"]),
            "total": download["total"],
            "active": [item["title"] for item in active],
            "error": download.get("error") or sync["error"] or analysis["error"] or chain["error"],
        }


ANALYSIS_DEFAULTS = {
    "running": False,
    "phase": None,
    "processed": 0,
    "total": 0,
    "playlist": None,
    "matched": [],
    "unmatched": [],
    "sources": [],
    "current": None,
    "error": None,
}

DOWNLOAD_DEFAULTS = {
    "running": False,
    "total": 0,
    "current": None,
    "items": [],
    "output_directory": None,
    "cancelled": False,
}

SYNC_DEFAULTS = {
    "running": False,
    "phase": None,
    "playlist": None,
    "folder": None,
    "total": 0,
    "processed": 0,
    "in_sync": 0,
    "orphans": [],
    "missing": [],
    "sources": [],
    "current": None,
    "error": None,
}

CHAIN_DEFAULTS = {
    "running": False,
    "stage": None,
    "folder": None,
    "playlist": None,
    "rekordbox": None,
    "error": None,
}


class JobManager:
    def __init__(self):
        self._jobs = {}
        self._lock = threading.Lock()

    def get(self, job_id=None, create=True):
        job_id = job_id or DEFAULT_JOB

        with self._lock:
            job = self._jobs.get(job_id)

            if job is None and create:
                job = Job(job_id)
                self._jobs[job_id] = job

            return job

    def create(self, kind="download", label=None):
        with self._lock:
            busy = [job for job in self._jobs.values() if job.busy()]

            if len(busy) >= MAX_JOBS:
                return None

            job_id = uuid.uuid4().hex[:8]
            job = Job(job_id, kind)
            job.label = label
            self._jobs[job_id] = job
            return job

    def remove(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)

            if job is None or job.busy():
                return False

            del self._jobs[job_id]
            return True

    def list(self):
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda job: job.created_at)

        return [job.summary() for job in jobs]

    def busy_count(self):
        with self._lock:
            return sum(1 for job in self._jobs.values() if job.busy())
