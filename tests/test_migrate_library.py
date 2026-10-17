import os

from mutagen.id3 import TCON, TXXX
from mutagen.mp3 import MP3

import migrate_library


def tags_of(path):
    tags = MP3(path).tags
    txxx = {frame.desc: frame.text[0] for frame in tags.getall("TXXX")}
    text = lambda frame_id: str(tags.getall(frame_id)[0]) if tags.getall(frame_id) else None
    return {"txxx": txxx, "title": text("TIT2"), "artist": text("TPE1"), "genre": text("TCON")}


def test_guess_title_and_artist_from_filename():
    assert migrate_library.guess_title_and_artist({"filename": "Artist - Song", "title": "", "artist": ""}) == ("Song", "Artist")
    assert migrate_library.guess_title_and_artist({"filename": "Song Only", "title": "", "artist": ""}) == ("Song Only", "")
    assert migrate_library.guess_title_and_artist({"filename": "x", "title": "T", "artist": "A"}) == ("T", "A")
    assert migrate_library.guess_title_and_artist({"filename": "Artist - Song", "title": "Kept", "artist": ""}) == ("Kept", "Artist")


def test_source_for_prefers_existing_tag_then_argument_then_ids():
    assert migrate_library.source_for({"umupy_source": "youtube", "spotify_id": "s"}) == "youtube"
    assert migrate_library.source_for({"spotify_id": "s"}, "soundcloud") == "soundcloud"
    assert migrate_library.source_for({"spotify_id": "s", "youtube_id": "y"}) == "spotify"
    assert migrate_library.source_for({"youtube_id": "y"}) == "youtube"
    assert migrate_library.source_for({}) is None


def test_scan_and_apply_migrates_legacy_files(make_mp3, tmp_path, capsys):
    folder = tmp_path / "Melodic_Trance_01_01"
    legacy = make_mp3("Anahera", youtube_id="yt1", spotify_id="sp1", title="Anahera", artist="Ferry", directory=str(folder))
    audio = MP3(legacy)
    audio.tags.add(TCON(encoding=3, text=["Music"]))
    audio.save(v2_version=3)
    bare = make_mp3("DJ Someone - Untitled Track", directory=str(folder))
    done = make_mp3("done", youtube_id="y2", title="Done", artist="Me", directory=str(folder))
    audio = MP3(done)
    audio.tags.add(TXXX(encoding=3, desc="UMUPY_SOURCE", text=["youtube"]))
    audio.tags.add(TCON(encoding=3, text=["Trance"]))
    audio.save(v2_version=3)
    (folder / "broken.mp3").write_bytes(b"nope")
    (tmp_path / "root.mp3").write_bytes(b"nope")

    plans = migrate_library.scan(str(tmp_path))
    by_name = {os.path.basename(plan["path"]): plan for plan in plans}

    assert by_name["Anahera.mp3"]["changes"] == ["UMUPY_SOURCE=spotify", "genre=Melodic Trance"]
    assert by_name["Anahera.mp3"]["tags"] == {"YOUTUBE_ID": "yt1", "SPOTIFY_ID": "sp1", "UMUPY_SOURCE": "spotify"}
    assert by_name["DJ Someone - Untitled Track.mp3"]["changes"] == ["artist=DJ Someone", "title=Untitled Track", "genre=Melodic Trance"]
    assert by_name["done.mp3"]["changes"] == []
    assert by_name["broken.mp3"]["error"] == "unreadable MP3"
    assert by_name["root.mp3"]["error"] == "unreadable MP3"

    assert migrate_library.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "5 MP3 file(s) found, 2 need changes, 2 unreadable" in out
    assert "Preview only" in out
    assert tags_of(legacy)["txxx"].get("UMUPY_SOURCE") is None

    assert migrate_library.main([str(tmp_path), "--apply"]) == 0
    assert "[OK] 2 file(s) updated, 0 failed." in capsys.readouterr().out
    migrated = tags_of(legacy)
    assert migrated["txxx"]["UMUPY_SOURCE"] == "spotify"
    assert migrated["txxx"]["SPOTIFY_ID"] == "sp1"
    assert migrated["genre"] == "Melodic Trance"
    assert migrated["artist"] == "Ferry"
    assert tags_of(bare) == {"txxx": {}, "title": "Untitled Track", "artist": "DJ Someone", "genre": "Melodic Trance"}
    assert tags_of(done)["genre"] == "Trance"

    assert migrate_library.scan(str(tmp_path))[0]["changes"] == [] or all(not plan["changes"] for plan in migrate_library.scan(str(tmp_path)) if not plan.get("error"))


def test_source_argument_and_no_folder_genre(make_mp3, tmp_path):
    folder = tmp_path / "Sets"
    path = make_mp3("plain", title="T", artist="A", directory=str(folder))

    plans = migrate_library.scan(str(tmp_path), playlist_source="soundcloud", genre_from_folder=False)

    assert plans[0]["changes"] == ["UMUPY_SOURCE=soundcloud"]
    assert "genre" not in plans[0]["metadata"]
    assert migrate_library.main([str(tmp_path), "--source", "soundcloud", "--no-folder-genre", "--apply"]) == 0
    assert tags_of(path)["txxx"]["UMUPY_SOURCE"] == "soundcloud"


def test_main_handles_missing_folder_and_apply_errors(tmp_path, monkeypatch, capsys):
    assert migrate_library.main([str(tmp_path / "missing")]) == 1
    assert "Folder not found" in capsys.readouterr().out

    monkeypatch.setattr(migrate_library.fix_artwork, "fix_audio_artwork", lambda *a: (_ for _ in ()).throw(RuntimeError("locked")))
    done, failed = migrate_library.apply([{"path": "/x.mp3", "tags": {}, "metadata": {}, "changes": ["x"]}, {"path": "/y", "changes": []}])
    assert (done, failed) == (0, 1)
    assert "[ERROR] /x.mp3: locked" in capsys.readouterr().out


def test_current_metadata_on_unreadable_file(tmp_path):
    broken = tmp_path / "b.mp3"
    broken.write_bytes(b"x")
    assert migrate_library.current_metadata(str(broken)) == {}


def test_plan_keeps_album_and_year(make_mp3, tmp_path):
    from mutagen.id3 import TALB, TDRC

    path = make_mp3("full", youtube_id="y", title="T", artist="A", directory=str(tmp_path / "Folder"))
    audio = MP3(path)
    audio.tags.add(TALB(encoding=3, text=["Album"]))
    audio.tags.add(TDRC(encoding=3, text=["2019-01-01"]))
    audio.save(v2_version=3)
    (tmp_path / "Folder" / "notes.txt").write_text("skip me")

    plan = migrate_library.scan(str(tmp_path))[0]

    assert plan["metadata"]["album"] == "Album"
    assert plan["metadata"]["year"] == "2019"
    assert len(migrate_library.scan(str(tmp_path))) == 1
