from api.chain import ChainApi
from api.converter import ConverterApi
from api.downloader import DownloaderApi
from api.history_api import HistoryApi
from api.jobs import MAX_JOBS, JobManager
from api.playlist_builder import PlaylistBuilderApi
from api.setup import SetupApi
from api.synchronizer import SynchronizerApi


class UmupyApi(DownloaderApi, SynchronizerApi, PlaylistBuilderApi, ChainApi, ConverterApi, HistoryApi, SetupApi):
    def __init__(self):
        self._jobs = JobManager()
        PlaylistBuilderApi.__init__(self)
        ConverterApi.__init__(self)

    def create_job(self, kind="download", label=None):
        job = self._jobs.create(kind, label)

        if job is None:
            return {"error": f"You can run up to {MAX_JOBS} operations at the same time. Wait for one to finish or stop it."}

        return {"id": job.id, "kind": job.kind}

    def list_jobs(self):
        return {"jobs": self._jobs.list(), "limit": MAX_JOBS, "busy": self._jobs.busy_count()}

    def remove_job(self, job_id):
        return {"ok": self._jobs.remove(job_id)}
