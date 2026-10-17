import threading
import time

import history
import yt_downloader
from api import jobs
from api.jobs import Job, JobManager

VIDEO = {"id": "v1", "title": "Song", "url": "https://youtube/v1", "source": "youtube"}


def test_job_manager_limits_concurrent_busy_jobs():
    manager = JobManager()

    created = [manager.create("sync", f"job {i}") for i in range(3)]
    assert all(created)
    assert len({job.id for job in created}) == 3
    assert manager.create() is not None

    for job in created:
        job.download.update(running=True)

    assert manager.busy_count() == 3
    assert manager.create() is None
    assert manager.remove(created[0].id) is False

    created[0].download.update(running=False)
    assert manager.create("download") is not None
    assert manager.remove(created[0].id) is True
    assert manager.remove("missing") is False
    assert manager.get("missing", create=False) is None
    assert manager.get().id == jobs.DEFAULT_JOB


def test_job_summary_reflects_stage_and_label():
    job = Job("abc", "sync")
    assert job.summary()["stage"] == "idle"
    assert job.summary()["label"] == "New job"

    job.analysis.update(running=True, playlist="Mix")
    assert job.summary()["stage"] == "analyzing"
    assert job.summary()["label"] == "Mix"

    job.analysis.update(running=False)
    job.sync.update(running=True, phase="fetching")
    assert job.summary()["stage"] == "comparing"
    job.sync.update(phase="matching")
    assert job.summary()["stage"] == "matching"

    job.sync.update(running=False)
    job.chain.update(running=True, stage="planning")
    assert job.summary()["stage"] == "planning"
    job.chain.update(stage=None)
    assert job.summary()["stage"] == "working"

    job.chain.update(running=False)
    job.download.update(running=True, total=4, items=[{"ok": True}])
    summary = job.summary()
    assert summary["stage"] == "downloading"
    assert (summary["done"], summary["total"]) == (1, 4)
    assert summary["busy"] is True

    manager = JobManager()
    manager._jobs["abc"] = job
    assert manager.list()[0]["id"] == "abc"


def test_api_creates_lists_and_removes_jobs(api):
    first = api.create_job("sync", "House")
    second = api.create_job()

    listed = api.list_jobs()
    assert listed["limit"] == 3
    assert [job["label"] for job in listed["jobs"]] == ["House", "New job"]
    assert api.remove_job(first["id"]) == {"ok": True}
    assert api.remove_job(second["id"]) == {"ok": True}

    for _ in range(3):
        job = api.create_job()
        api._job(job["id"]).download.update(running=True)

    assert "up to 3 operations" in api.create_job()["error"]
    assert api.list_jobs()["busy"] == 3


def test_jobs_keep_independent_status(api, project_dir, monkeypatch):
    monkeypatch.setattr(yt_downloader, "download_video", lambda video, *a, **k: (0, None))
    first = api.create_job()["id"]
    second = api.create_job()["id"]

    api.start_download([VIDEO], playlist_name="One", job_id=first)
    api.start_download([VIDEO, {**VIDEO, "id": "v2", "title": "Other"}], playlist_name="Two", job_id=second)

    assert len(api.get_status(first)["items"]) == 1
    assert len(api.get_status(second)["items"]) == 2
    assert api.get_status()["items"] == []
    summaries = {job["id"]: job for job in api.list_jobs()["jobs"]}
    assert summaries[first]["label"] == "One" and summaries[second]["label"] == "Two"
    monkeypatch.setattr("api.base.open_in_file_manager", lambda directory: directory)
    assert api.open_output_directory(first).endswith("One")
    assert api.open_output_directory(second).endswith("Two")


def test_cancel_download_marks_history_and_status(api, project_dir, monkeypatch):
    calls = []

    def fake_download(video, *args, cancel_event=None, **kwargs):
        calls.append(video["id"])
        api.cancel_download()
        return yt_downloader.CANCELLED_RETURN_CODE, "Cancelled"

    monkeypatch.setattr(yt_downloader, "download_video", fake_download)

    api.start_download([VIDEO, {**VIDEO, "id": "v2", "title": "Two"}])
    status = api.get_status()

    assert calls == ["v1"]
    assert status["cancelled"] is True
    assert status["running"] is False
    assert [(i["ok"], i["error"]) for i in status["items"]] == [(False, "Cancelled")]
    run = history.list_runs()[0]
    assert run["status"] == "cancelled"
    items = history.get_run(run["id"])["items"]
    assert [(i["title"], i["status"]) for i in items] == [("Song", "cancelled"), ("Download stopped by the user", "cancelled")]
    assert "2 track(s) not downloaded" in items[1]["detail"]


def test_cancel_before_engine_starts_skips_everything(api, project_dir, monkeypatch):
    monkeypatch.setattr(yt_downloader, "download_video", lambda *a, **k: (0, None))
    job = api._job()
    original_start = api._download_worker

    def delayed_worker(job, videos, output_directory, playlist_name, operation):
        api.cancel_download()
        original_start(job, videos, output_directory, playlist_name, operation)

    monkeypatch.setattr(api, "_download_worker", delayed_worker)

    api.start_download([VIDEO])

    assert api.get_status()["items"] == []
    assert api.get_status()["cancelled"] is True
    assert api.cancel_download()["running"] is False


def test_chain_download_cancelled_skips_rekordbox_plan(api, project_dir, monkeypatch, tmp_path):
    api._job().sync.update(folder=str(tmp_path), playlist="Mix")
    monkeypatch.setattr(yt_downloader, "download_video", lambda *a, **k: (api.cancel_download() and (yt_downloader.CANCELLED_RETURN_CODE, "Cancelled")))
    monkeypatch.setattr(api, "rekordbox_sync_plan", lambda *a: (_ for _ in ()).throw(AssertionError("must not plan")))

    api.start_chain_download([VIDEO], True, "Mix")
    status = api.get_chain_status()

    assert status["stage"] == "review"
    assert status["rekordbox"] is None
    assert status["download"]["cancelled"] is True
