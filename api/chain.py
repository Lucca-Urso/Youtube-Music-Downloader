import os
import re

import history
import yt_downloader
from api import base

def safe_folder_name(name):
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name or "").strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:80] or "Playlist"


def default_sync_folder(name):
    return os.path.join(yt_downloader.get_downloads_directory(), safe_folder_name(name))


class ChainApi:
    def start_chain(self, urls, folder=None, scan_folders=None, job_id=None):
        job = self._job(job_id)
        job.chain.reset(running=True, stage="analyzing", folder=folder)
        return self.start_sync_analysis(urls, folder or None, default_sync_folder, scan_folders, job_id=job.id)

    def start_chain_download(self, videos, rekordbox=True, rekordbox_playlist=None, job_id=None):
        job = self._job(job_id)
        folder = job.sync.get("folder")
        playlist = job.sync.get("playlist")

        if not folder:
            return {"error": "Run the analysis first."}

        if rekordbox and not (rekordbox_playlist or "").strip():
            return {"error": "Choose or name the RekordBox playlist first."}

        job.cancel_requested = False
        job.chain.reset(running=True, stage="downloading", folder=folder, playlist=playlist)
        job.download.reset(running=True, total=len(videos), output_directory=folder)
        base.start_thread(self._chain_worker, job, videos, folder, playlist, rekordbox, (rekordbox_playlist or "").strip())
        return folder

    def _chain_worker(self, job, videos, folder, playlist, rekordbox, rekordbox_playlist=None):
        status = job.chain

        def work(context):
            if videos:
                run_id = history.start_run("sync_download", target=playlist or folder, total=len(videos))
                context["run_id"] = run_id
                self._run_engine(job, videos, folder, run_id)

            job.download.update(running=False, current=None)

            if rekordbox and not job.download.get("cancelled"):
                status.update(stage="planning")
                status.update(rekordbox=self.rekordbox_sync_plan(folder, rekordbox_playlist))

            status.update(stage="review")

        base.run_job(status, work, "sync_download", playlist or folder)

    def get_chain_status(self, job_id=None):
        job = self._job(job_id)
        status = job.chain.snapshot()
        status["download"] = self.get_status(job.id)
        status["sync"] = self.get_sync_status(job.id)
        return status
