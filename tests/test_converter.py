import os

from mutagen.id3 import TCON
from mutagen.mp3 import MP3

import history
import migrate_library


def test_migration_scan_and_apply(api, project_dir, make_mp3):
    folder = project_dir / "Downloads" / "Trance"
    legacy = make_mp3("legacy", spotify_id="sp1", title="T", artist="A", directory=str(folder))
    audio = MP3(legacy)
    audio.tags.add(TCON(encoding=3, text=["Music"]))
    audio.save(v2_version=3)
    (folder / "broken.mp3").write_bytes(b"x")

    assert api.migration_default_folder() == str(project_dir / "Downloads")
    assert api.start_migration_scan(str(project_dir / "nope")) == {"error": "Choose an existing folder first."}

    api.start_migration_scan()
    status = api.get_migration_status()

    assert status["running"] is False
    assert status["folder"] == str(project_dir / "Downloads")
    assert status["pending"] == 1
    assert status["unreadable"] == 1
    by_name = {plan["name"]: plan for plan in status["plans"]}
    assert by_name[os.path.join("Trance", "legacy.mp3")]["changes"] == ["UMUPY_SOURCE=spotify", "genre=Trance"]
    assert by_name[os.path.join("Trance", "broken.mp3")]["error"] == "unreadable MP3"

    assert api.apply_migration([]) == {"error": "Nothing selected."}
    result = api.apply_migration([legacy, str(folder / "broken.mp3")])

    assert result == {"updated": 1, "failed": 0}
    assert {f.desc: f.text[0] for f in MP3(legacy).tags.getall("TXXX")}["UMUPY_SOURCE"] == "spotify"
    run = history.list_runs()[0]
    assert run["operation"] == "library_migration"
    assert run["status"] == "completed"
    assert history.get_run(run["id"])["items"][0]["detail"] == "UMUPY_SOURCE=spotify, genre=Trance"


def test_migration_apply_records_failures(api, project_dir, make_mp3, monkeypatch):
    folder = project_dir / "Downloads" / "X"
    path = make_mp3("legacy", spotify_id="sp1", title="T", artist="A", directory=str(folder))
    api.start_migration_scan(str(project_dir / "Downloads"), "youtube", False)
    assert api.get_migration_status()["plans"][0]["changes"] == ["UMUPY_SOURCE=youtube"]

    monkeypatch.setattr(migrate_library.fix_artwork, "fix_audio_artwork", lambda *a: (_ for _ in ()).throw(RuntimeError("locked")))

    result = api.apply_migration([path])

    assert result == {"updated": 0, "failed": 1}
    run = history.list_runs()[0]
    assert run["status"] == "completed_with_errors"
    assert "locked" in history.get_run(run["id"])["items"][0]["error"]


def test_migration_scan_error_is_reported(api, project_dir, monkeypatch):
    monkeypatch.setattr(migrate_library, "scan", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))

    api.start_migration_scan()

    assert api.get_migration_status()["error"] == "boom"
