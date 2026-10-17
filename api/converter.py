import os

import history
import migrate_library
import yt_downloader
from api import base

MIGRATION_DEFAULTS = {
    "running": False,
    "folder": None,
    "plans": [],
    "pending": 0,
    "unreadable": 0,
    "error": None,
}


class ConverterApi:
    def __init__(self):
        self._migration = base.JobStatus(**MIGRATION_DEFAULTS)
        self._migration_plans = []

    def migration_default_folder(self):
        return yt_downloader.get_downloads_directory()

    def start_migration_scan(self, folder=None, source=None, folder_genre=True):
        folder = folder or yt_downloader.get_downloads_directory()

        if not os.path.isdir(folder):
            return {"error": "Choose an existing folder first."}

        self._migration.reset(running=True, folder=folder)
        base.start_thread(self._migration_worker, folder, source or None, bool(folder_genre))
        return True

    def _migration_worker(self, folder, source, folder_genre):
        status = self._migration

        def work(context):
            plans = migrate_library.scan(folder, source, folder_genre)
            self._migration_plans = plans
            status.update(
                plans=[
                    {
                        "path": plan["path"],
                        "name": os.path.relpath(plan["path"], folder),
                        "changes": plan["changes"],
                        "error": plan.get("error"),
                    }
                    for plan in plans
                ],
                pending=sum(1 for plan in plans if plan["changes"]),
                unreadable=sum(1 for plan in plans if plan.get("error")),
            )

        base.run_job(status, work, "library_migration", folder)

    def get_migration_status(self):
        return self._migration.snapshot()

    def apply_migration(self, paths):
        wanted = set(paths)
        selected = [plan for plan in self._migration_plans if plan["path"] in wanted and plan["changes"]]

        if not selected:
            return {"error": "Nothing selected."}

        run_id = history.start_run("library_migration", target=self._migration.get("folder"), total=len(selected))
        errors = []

        def log(message):
            errors.append(message)

        done, failed = migrate_library.apply(selected, log=log)

        for plan in selected:
            name = os.path.basename(plan["path"])
            failure = next((message for message in errors if plan["path"] in message), None)
            history.log_item(run_id, name, "failed" if failure else "ok", detail=", ".join(plan["changes"]), error=failure)

        history.finish_run(run_id, "completed_with_errors" if failed else "completed")
        return {"updated": done, "failed": failed}
