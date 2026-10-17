import json
import os
import platform
import shutil
import sys

import pytest

import yt_downloader


def test_directories(project_dir):
    assert yt_downloader.get_dependencies_directory() == str(project_dir / "Dependencies")
    assert yt_downloader.get_downloads_directory() == str(project_dir / "Downloads")
    assert os.path.isdir(project_dir / "Downloads")
    assert yt_downloader.get_fix_artwork_script().endswith("fix_artwork.py")
    assert len(yt_downloader.get_today().split("_")) == 2


def test_project_directory_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(os.path, "expanduser", lambda _: str(tmp_path))

    assert yt_downloader.get_project_directory() == str(tmp_path / "UMUPY")
    assert yt_downloader.yt_dlp_command() == [sys.executable, "--yt-dlp"]


def test_project_directory_not_frozen(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)

    assert yt_downloader.get_project_directory().endswith("UMUPY")
    assert yt_downloader.yt_dlp_command() == [sys.executable, "-m", "yt_dlp"]


@pytest.fixture
def only_dependencies_directory(project_dir, monkeypatch):
    monkeypatch.setattr(yt_downloader, "bundled_binary_directories", lambda: [str(project_dir / "Dependencies")])


def test_find_ffmpeg_uses_path_when_nothing_is_bundled(monkeypatch, only_dependencies_directory):
    monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/ffmpeg")

    assert yt_downloader.find_ffmpeg() == "/usr/bin/ffmpeg"


def test_find_ffmpeg_prefers_dependencies_over_path(monkeypatch, project_dir, only_dependencies_directory):
    monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/ffmpeg.exe")
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    dependencies = project_dir / "Dependencies"
    dependencies.mkdir()
    (dependencies / "ffmpeg.exe").write_bytes(b"")

    assert yt_downloader.find_ffmpeg() == str(dependencies / "ffmpeg.exe")


def test_find_ffmpeg_missing(monkeypatch, only_dependencies_directory):
    monkeypatch.setattr(shutil, "which", lambda _: None)
    monkeypatch.setattr(platform, "system", lambda: "Darwin")

    assert yt_downloader.find_ffmpeg() is None


def test_find_cookies(project_dir):
    assert yt_downloader.find_cookies() is None
    assert yt_downloader.cookies_arguments() == []

    dependencies = project_dir / "Dependencies"
    dependencies.mkdir()
    (dependencies / "readme.txt").write_text("x")
    assert yt_downloader.find_cookies() is None

    (dependencies / "youtube_cookies.txt").write_text("x")
    assert yt_downloader.find_cookies() == str(dependencies / "youtube_cookies.txt")
    assert yt_downloader.cookies_arguments() == ["--cookies", str(dependencies / "youtube_cookies.txt")]

    if os.name == "posix":
        assert oct(os.stat(dependencies / "youtube_cookies.txt").st_mode & 0o777) == "0o600"


def test_find_cookies_ignores_chmod_failure(project_dir, monkeypatch):
    dependencies = project_dir / "Dependencies"
    dependencies.mkdir()
    (dependencies / "cookies.txt").write_text("x")
    monkeypatch.setattr(os, "name", "posix")
    monkeypatch.setattr(os, "chmod", lambda *_: (_ for _ in ()).throw(OSError("ro")))

    assert yt_downloader.find_cookies() == str(dependencies / "cookies.txt")


def test_ask_yes_no(monkeypatch):
    answers = iter(["maybe", "Y", "n"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    assert yt_downloader.ask_yes_no("?") is True
    assert yt_downloader.ask_yes_no("?") is False


def test_select_duplicate_scan_folders_without_folders(project_dir):
    assert yt_downloader.select_duplicate_scan_folders() == [str(project_dir / "Downloads")]


def test_select_duplicate_scan_folders_all(project_dir, monkeypatch):
    (project_dir / "Downloads" / "A").mkdir(parents=True)
    monkeypatch.setattr("builtins.input", lambda _: "1")

    assert yt_downloader.select_duplicate_scan_folders() == [str(project_dir / "Downloads")]


def test_select_duplicate_scan_folders_specific(project_dir, monkeypatch):
    downloads = project_dir / "Downloads"
    (downloads / "A").mkdir(parents=True)
    (downloads / "B").mkdir()
    monkeypatch.setattr("builtins.input", lambda _: "3, x, 9")

    assert yt_downloader.select_duplicate_scan_folders() == [str(downloads / "B")]


def test_build_library_index(make_mp3, tmp_path, sample_mp3_bytes, capsys):
    make_mp3("tagged", youtube_id="yt1")
    make_mp3("untagged")
    (tmp_path / "raw.mp3").write_bytes(sample_mp3_bytes)
    (tmp_path / "broken.mp3").write_bytes(b"garbage")
    (tmp_path / "ignore.txt").write_text("x")

    index = yt_downloader.build_library_index([str(tmp_path)])

    assert index == {"yt1": str(tmp_path / "tagged.mp3")}
    assert "Could not index" in capsys.readouterr().out


def test_detect_playlist(fake_run):
    fake_run.queue(type("R", (), {"stdout": "My List\n", "returncode": 0})())
    assert yt_downloader.detect_playlist("url", "/dir") == "My List"

    fake_run.queue(type("R", (), {"stdout": "NA\n", "returncode": 0})())
    assert yt_downloader.detect_playlist("url", "/dir") == ""

    fake_run.queue(type("R", (), {"stdout": "", "returncode": 0})())
    assert yt_downloader.detect_playlist("url", "/dir") == ""
    assert "--flat-playlist" in fake_run.last()


def test_resolve_output_directory_video(project_dir, monkeypatch, capsys):
    monkeypatch.setattr(yt_downloader, "detect_playlist", lambda *_: "")

    directory, template = yt_downloader.resolve_output_directory("url", "/dir")

    assert directory == str(project_dir / "Downloads")
    assert template == "%(title)s.%(ext)s"
    assert "Content: Video" in capsys.readouterr().out


def test_resolve_output_directory_playlist(project_dir, monkeypatch):
    monkeypatch.setattr(yt_downloader, "detect_playlist", lambda *_: "Mix")
    monkeypatch.setattr(yt_downloader, "get_today", lambda: "01_01")

    directory, _ = yt_downloader.resolve_output_directory("url", "/dir")

    assert directory == str(project_dir / "Downloads" / "Mix_01_01")
    assert os.path.isdir(directory)


def video_json(video_id, title="T"):
    return json.dumps({"id": video_id, "title": title})


def test_extract_videos_chunk_parses_json_lines(fake_run):
    fake_run.queue(type("R", (), {"stdout": video_json("a") + "\nnot json\n" + video_json("b"), "returncode": 0})())

    videos = yt_downloader.extract_videos_chunk("url", "/dir", 1, 100)

    assert [v["id"] for v in videos] == ["a", "b"]
    assert videos[0]["url"] == "https://www.youtube.com/watch?v=a"
    assert "--playlist-start" in fake_run.last()


def test_extract_videos_paginates_until_short_chunk(monkeypatch, capsys):
    chunks = [
        [{"id": str(i), "title": "t", "url": "u"} for i in range(100)],
        [{"id": "100", "title": "t", "url": "u"}, {"id": "5", "title": "dup", "url": "u"}],
    ]
    monkeypatch.setattr(yt_downloader, "extract_videos_chunk", lambda *_: chunks.pop(0))

    videos = yt_downloader.extract_videos("url", "/dir")

    assert len(videos) == 101


def test_extract_videos_stops_when_only_duplicates(monkeypatch):
    chunks = [
        [{"id": str(i), "title": "t", "url": "u"} for i in range(100)],
        [{"id": "1", "title": "t", "url": "u"}],
    ]
    monkeypatch.setattr(yt_downloader, "extract_videos_chunk", lambda *_: chunks.pop(0))

    assert len(yt_downloader.extract_videos("url", "/dir")) == 100


def test_probe_url_error(fake_run):
    fake_run.queue(type("R", (), {"stdout": "abc\n", "stderr": "", "returncode": 0})())
    assert yt_downloader.probe_url_error("url", "/dir") is None

    fake_run.queue(type("R", (), {"stdout": "", "stderr": "WARNING: x\nERROR: bad url\n", "returncode": 1})())
    assert yt_downloader.probe_url_error("url", "/dir") == "ERROR: bad url"

    fake_run.queue(type("R", (), {"stdout": "", "stderr": "line1\nline2\nline3\nline4", "returncode": 1})())
    assert yt_downloader.probe_url_error("url", "/dir") == "line2 | line3 | line4"

    fake_run.queue(type("R", (), {"stdout": "", "stderr": "", "returncode": 1})())
    assert "no results" in yt_downloader.probe_url_error("url", "/dir")


def test_filter_pending_videos(capsys):
    videos = [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}]

    pending = yt_downloader.filter_pending_videos(videos, {"a": "path"})

    assert pending == [{"id": "b", "title": "B"}]
    assert "[SKIPPED] A" in capsys.readouterr().out


def test_list_image_files_and_cleanup(tmp_path, capsys):
    assert yt_downloader.list_image_files(str(tmp_path / "missing")) == set()

    (tmp_path / "keep.jpg").write_bytes(b"")
    before = yt_downloader.list_image_files(str(tmp_path))
    (tmp_path / "new.webp").write_bytes(b"")
    (tmp_path / "song.mp3").write_bytes(b"")

    yt_downloader.remove_residual_thumbnails(str(tmp_path), before)

    assert sorted(os.listdir(tmp_path)) == ["keep.jpg", "song.mp3"]
    assert "Removed residual thumbnail" in capsys.readouterr().out


def test_remove_residual_thumbnails_only_touches_own_thumbnail(tmp_path, capsys):
    (tmp_path / "Other Song.jpg").write_bytes(b"")
    (tmp_path / "My Song.jpg").write_bytes(b"")

    yt_downloader.remove_residual_thumbnails(str(tmp_path), set(), "My Song")

    assert sorted(os.listdir(tmp_path)) == ["Other Song.jpg"]

    yt_downloader.remove_residual_thumbnails(str(tmp_path), set(), "Unrelated Title")

    assert sorted(os.listdir(tmp_path)) == ["Other Song.jpg"]


def test_download_video_failure_keeps_other_thumbnails(fake_run, tmp_path):
    def fail(command):
        (tmp_path / "Song.jpg").write_bytes(b"")
        (tmp_path / "Concurrent Track.jpg").write_bytes(b"")
        return type("R", (), {"returncode": 1, "stdout": "", "stderr": "ERROR: x"})()

    fake_run.queue(fail)

    yt_downloader.download_video(VIDEO, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg", capture=True)

    assert sorted(os.listdir(tmp_path)) == ["Concurrent Track.jpg"]


def test_remove_residual_thumbnails_handles_os_error(tmp_path, monkeypatch, capsys):
    (tmp_path / "new.jpg").write_bytes(b"")
    monkeypatch.setattr(os, "remove", lambda _: (_ for _ in ()).throw(OSError("locked")))

    yt_downloader.remove_residual_thumbnails(str(tmp_path), set())

    assert "Could not remove residual thumbnail" in capsys.readouterr().out


VIDEO = {"id": "vid1", "title": "Song", "url": "https://www.youtube.com/watch?v=vid1"}


def test_download_video_success_with_capture(fake_run, tmp_path, monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)

    result = yt_downloader.download_video(
        VIDEO, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg", capture=True
    )

    command = fake_run.last()
    assert result == (0, None)
    assert "--extract-audio" in command
    assert command[command.index("--ffmpeg-location") + 1] == "/bin/ffmpeg"
    assert "youtube:player_client=default,web_embedded" in command
    assert "fix_artwork.py" in command[command.index("--exec") + 1]
    assert command[-1] == VIDEO["url"]


def test_download_video_passes_spotify_id_and_frozen_exec(fake_run, tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    yt_downloader.download_video(
        {**VIDEO, "spotify_id": "sp9"}, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg"
    )

    exec_argument = fake_run.last()[fake_run.last().index("--exec") + 1]
    assert "--fix-artwork" in exec_argument
    assert "--meta" in exec_argument
    assert exec_argument.endswith("YOUTUBE_ID %(id)q SPOTIFY_ID sp9")


def test_download_video_tags_soundcloud_source(fake_run, tmp_path):
    yt_downloader.download_video(
        {**VIDEO, "source": "soundcloud", "spotify_id": "sp9"}, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg"
    )

    exec_argument = fake_run.last()[fake_run.last().index("--exec") + 1]
    assert exec_argument.endswith("SOUNDCLOUD_ID %(id)q SPOTIFY_ID sp9")


def test_post_download_arguments_edge_cases():
    assert yt_downloader.post_download_arguments({"source": "unknown"}) == "%(filepath)q YOUTUBE_ID %(id)q"
    assert yt_downloader.post_download_arguments({"source": "spotify", "spotify_id": "sp"}) == "%(filepath)q SPOTIFY_ID %(id)q"
    assert yt_downloader.post_download_arguments({"source": "youtube"}, "/tmp/m.json") == '%(filepath)q --meta "/tmp/m.json" YOUTUBE_ID %(id)q'


def test_sidecar_payload_uses_origin_as_source_of_truth():
    video = {
        "id": "yt1", "title": "YT Title", "source": "youtube", "spotify_id": "sp1",
        "origin": {"source": "spotify", "id": "sp1", "title": "Real Title", "artists": ["A", "B"], "album": "Alb", "genre": "House", "year": "2020", "track_number": 3},
    }

    payload = yt_downloader.sidecar_payload(video)

    assert payload["tags"] == {"UMUPY_SOURCE": "spotify", "YOUTUBE_ID": "yt1", "SPOTIFY_ID": "sp1"}
    assert payload["metadata"] == {"title": "Real Title", "artists": ["A", "B"], "album": "Alb", "genre": "House", "year": "2020", "track_number": 3}

    plain = yt_downloader.sidecar_payload({"id": "sc9", "title": "T", "source": "soundcloud"})
    assert plain["tags"] == {"UMUPY_SOURCE": "soundcloud", "SOUNDCLOUD_ID": "sc9"}
    assert plain["metadata"] == {"title": "T"}


def test_write_sidecar_creates_json_in_output_folder(tmp_path):
    path = yt_downloader.write_sidecar({"id": "v", "title": "T", "source": "youtube"}, str(tmp_path / "out"))

    assert path.startswith(str(tmp_path / "out"))
    assert path.endswith(".umupy.json")
    import json
    assert json.load(open(path))["tags"]["YOUTUBE_ID"] == "v"


def test_download_video_removes_sidecar(fake_run, tmp_path):
    yt_downloader.download_video(VIDEO, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg")

    assert not [f for f in os.listdir(tmp_path) if f.endswith(".umupy.json")]


def test_download_video_drops_unsafe_spotify_id(fake_run, tmp_path):
    yt_downloader.download_video(
        {**VIDEO, "spotify_id": "abc; rm -rf /"}, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg"
    )

    exec_argument = fake_run.last()[fake_run.last().index("--exec") + 1]
    assert "rm -rf" not in exec_argument
    assert exec_argument.endswith("YOUTUBE_ID %(id)q")


def test_is_safe_track_id():
    assert yt_downloader.is_safe_track_id("3n3Ppam7vgaVa1iaRUc9Lp") is True
    assert yt_downloader.is_safe_track_id("dQw4w9WgXcQ") is True
    assert yt_downloader.is_safe_track_id("") is False
    assert yt_downloader.is_safe_track_id(None) is False
    assert yt_downloader.is_safe_track_id(123) is False
    assert yt_downloader.is_safe_track_id("a b") is False
    assert yt_downloader.is_safe_track_id("x" * 65) is False


def test_download_video_failure_reports_error_and_cleans(fake_run, tmp_path, monkeypatch):
    def fail(command):
        (tmp_path / "Song.jpg").write_bytes(b"")
        return type("R", (), {"returncode": 1, "stdout": "", "stderr": "WARNING: x\nERROR: 403 Forbidden"})()

    fake_run.queue(fail)

    code, error = yt_downloader.download_video(
        VIDEO, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg", capture=True
    )

    assert code == 1
    assert error == "ERROR: 403 Forbidden"
    assert not (tmp_path / "Song.jpg").exists()


def test_download_video_failure_without_error_lines(fake_run, tmp_path):
    fake_run.queue(type("R", (), {"returncode": 2, "stdout": "", "stderr": ""})())

    code, error = yt_downloader.download_video(
        VIDEO, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg", capture=True
    )

    assert code == 2
    assert error == "yt-dlp exited with code 2"


def test_download_video_without_capture_returns_code(fake_run, tmp_path):
    fake_run.queue(type("R", (), {"returncode": 1})())

    assert yt_downloader.download_video(VIDEO, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg") == 1


def test_process_download_exits_without_ffmpeg(monkeypatch, capsys):
    monkeypatch.setattr(yt_downloader, "find_ffmpeg", lambda: None)
    monkeypatch.setattr("builtins.input", lambda _: "")

    with pytest.raises(SystemExit):
        yt_downloader.process_download()

    assert "FFmpeg not found" in capsys.readouterr().out


def test_process_download_full_flow(project_dir, monkeypatch, capsys):
    monkeypatch.setattr(yt_downloader, "find_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(yt_downloader, "select_duplicate_scan_folders", lambda: ["/scan"])
    monkeypatch.setattr(yt_downloader, "build_library_index", lambda _: {"dup": "x"})
    monkeypatch.setattr(yt_downloader, "resolve_output_directory", lambda *_: (str(project_dir), "%(title)s.%(ext)s"))
    monkeypatch.setattr(
        yt_downloader,
        "extract_videos",
        lambda *_: [
            {"id": "dup", "title": "Dup", "url": "u"},
            {"id": "ok", "title": "Good", "url": "u1"},
            {"id": "bad", "title": "Bad", "url": "u2"},
        ],
    )
    monkeypatch.setattr(yt_downloader, "download_video", lambda video, *_: 0 if video["id"] == "ok" else 1)

    answers = iter(["y", "", "https://yt", "n", ""])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    yt_downloader.process_download()

    out = capsys.readouterr().out
    assert "[ERROR] URL not provided." in out
    assert "[OK] 1/2 musics downloaded." in out
    assert "1 download(s) failed" in out


def test_process_download_nothing_to_download(project_dir, monkeypatch, capsys):
    monkeypatch.setattr(yt_downloader, "find_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(yt_downloader, "resolve_output_directory", lambda *_: (str(project_dir), "t"))
    monkeypatch.setattr(yt_downloader, "extract_videos", lambda *_: [])
    answers = iter(["n", "https://yt", "n", ""])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    yt_downloader.process_download()

    assert "Nothing to download" in capsys.readouterr().out


def test_process_download_scan_with_no_folders(project_dir, monkeypatch, capsys):
    monkeypatch.setattr(yt_downloader, "find_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(yt_downloader, "select_duplicate_scan_folders", lambda: [])
    monkeypatch.setattr(yt_downloader, "resolve_output_directory", lambda *_: (str(project_dir), "t"))
    monkeypatch.setattr(yt_downloader, "extract_videos", lambda *_: [])
    answers = iter(["y", "https://yt", "n", ""])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    yt_downloader.process_download()

    assert "Nothing to download" in capsys.readouterr().out


def test_main_calls_process_download(monkeypatch):
    called = []
    monkeypatch.setattr(yt_downloader, "process_download", lambda: called.append(True))

    yt_downloader.main()

    assert called == [True]


def test_describe_output_line():
    progress = yt_downloader.describe_output_line("[download]  43.2% of    5.12MiB at    1.20MiB/s ETA 00:03")
    assert progress == {"stage": "Downloading", "percent": 43.2, "message": "Downloading 43% of 5.12MiB at 1.20MiB/s · 00:03 left"}
    assert yt_downloader.describe_output_line("[download]   7.0% of ~ 12.00MiB")["message"] == "Downloading 7% of 12.00MiB"
    assert yt_downloader.describe_output_line("[ExtractAudio] Destination: a.mp3")["stage"] == "Converting to MP3"
    assert yt_downloader.describe_output_line("[youtube] x: Downloading webpage")["stage"] == "Fetching track info"
    assert yt_downloader.describe_output_line("[youtube] Sleeping 6.0 seconds ...")["stage"] == "Waiting before next request"
    assert yt_downloader.describe_output_line("ERROR: nope")["stage"] == "Error"
    assert yt_downloader.describe_output_line("WARNING: careful")["stage"] is None
    assert yt_downloader.describe_output_line("   ") is None
    assert yt_downloader.describe_output_line("unrelated text") is None


@pytest.fixture
def real_subprocess(monkeypatch):
    import subprocess as real

    from tests.conftest import REAL_RUN

    monkeypatch.setattr(real, "run", REAL_RUN)
    return real


def test_run_streaming_collects_lines(fake_run, tmp_path):
    import subprocess

    monkeypatch_popen = subprocess.Popen
    code, lines = yt_downloader.run_streaming(
        [sys.executable, "-c", "import sys; print('one'); sys.stdout.write('two\\rthree\\n'); sys.exit(3)"], cwd=str(tmp_path),
        on_line=lambda line: None,
    )

    assert code == 3
    assert lines == ["one", "two", "three"]
    assert subprocess.Popen is monkeypatch_popen


def test_run_streaming_cancels_running_process(fake_run, tmp_path):
    import threading

    cancel = threading.Event()
    seen = []

    def on_line(line):
        seen.append(line)
        cancel.set()

    code, lines = yt_downloader.run_streaming(
        [sys.executable, "-u", "-c", "import time, sys\nprint('started', flush=True)\ntime.sleep(30)\nprint('never')"],
        cwd=str(tmp_path), on_line=on_line, cancel_event=cancel,
    )

    assert code == yt_downloader.CANCELLED_RETURN_CODE
    assert seen == ["started"]
    assert "never" not in lines


def test_download_video_streaming_reports_lines_and_cancel(tmp_path, monkeypatch):
    import threading

    lines = []
    monkeypatch.setattr(yt_downloader, "run_streaming", lambda command, cwd, on_line, cancel_event: (on_line("[download] 50% of 1MiB") or (0, ["[download] 50% of 1MiB"])))

    result = yt_downloader.download_video(VIDEO, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg", on_line=lines.append)

    assert result == (0, None)
    assert lines == ["[download] 50% of 1MiB"]

    def cancelled_run(command, cwd, on_line, cancel_event):
        (tmp_path / "Song.m4a.part").write_bytes(b"")
        (tmp_path / "Song.jpg").write_bytes(b"")
        return yt_downloader.CANCELLED_RETURN_CODE, [f"[download] Destination: {tmp_path}/Song.m4a", "[download] 10%"]

    monkeypatch.setattr(yt_downloader, "run_streaming", cancelled_run)
    (tmp_path / "Other.mp3").write_bytes(b"")

    result = yt_downloader.download_video(VIDEO, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg", cancel_event=threading.Event())

    assert result == (yt_downloader.CANCELLED_RETURN_CODE, "Cancelled")
    assert sorted(os.listdir(tmp_path)) == ["Other.mp3"]

    monkeypatch.setattr(yt_downloader, "run_streaming", lambda *a, **k: (1, ["WARNING: x", "ERROR: bad"]))
    assert yt_downloader.download_video(VIDEO, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg", on_line=lambda _: None) == (1, "ERROR: bad")

    monkeypatch.setattr(yt_downloader, "run_streaming", lambda *a, **k: (2, []))
    assert yt_downloader.download_video(VIDEO, str(tmp_path), "%(title)s.%(ext)s", "/dir", "/bin/ffmpeg", on_line=lambda _: None)[1] == "yt-dlp exited with code 2"


def test_remove_partial_downloads_edge_cases(tmp_path):
    yt_downloader.remove_partial_downloads(str(tmp_path / "missing"), "x")
    yt_downloader.remove_partial_downloads(str(tmp_path), None)
    (tmp_path / "Song.webm").write_bytes(b"")
    (tmp_path / "Songbird.mp3").write_bytes(b"")
    (tmp_path / "Unrelated Thing.part").write_bytes(b"")

    yt_downloader.remove_partial_downloads(str(tmp_path), "Song")

    assert sorted(os.listdir(tmp_path)) == ["Songbird.mp3", "Unrelated Thing.part"]


def test_run_streaming_handles_trailing_text_and_kill_failures(fake_run, monkeypatch, tmp_path):
    import threading

    code, lines = yt_downloader.run_streaming([sys.executable, "-c", "import sys; sys.stdout.write('tail without newline')"], cwd=str(tmp_path))
    assert (code, lines) == (0, ["tail without newline"])

    monkeypatch.setattr(os, "killpg", lambda *a: (_ for _ in ()).throw(ProcessLookupError()), raising=False)
    monkeypatch.setattr(yt_downloader.subprocess.Popen, "terminate", lambda self: (_ for _ in ()).throw(OSError("gone")))
    cancel = threading.Event()
    cancel.set()
    code, _ = yt_downloader.run_streaming([sys.executable, "-c", "print('x')"], cwd=str(tmp_path), cancel_event=cancel)
    assert code == yt_downloader.CANCELLED_RETURN_CODE


def test_run_streaming_on_windows_uses_terminate(fake_run, monkeypatch, tmp_path):
    import subprocess
    import threading

    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200, raising=False)
    real_popen = subprocess.Popen
    terminated = []

    class Fake:
        def __init__(self, command, **kwargs):
            assert kwargs.get("creationflags") == 0x200
            self.stdout = __import__("io").StringIO("line\n")
            self.returncode = None
            self.polls = 0

        def poll(self):
            self.polls += 1
            self.returncode = 0 if self.polls > 1 else None
            return self.returncode

        def terminate(self):
            terminated.append(True)

    monkeypatch.setattr(subprocess, "Popen", Fake)
    cancel = threading.Event()
    cancel.set()

    code, lines = yt_downloader.run_streaming(["x"], cwd=str(tmp_path), cancel_event=cancel)

    assert terminated == [True]
    assert code == yt_downloader.CANCELLED_RETURN_CODE
    assert lines == ["line"]
    assert subprocess.Popen is Fake
    monkeypatch.setattr(subprocess, "Popen", real_popen)


def test_remove_partial_downloads_ignores_unremovable(tmp_path, monkeypatch):
    (tmp_path / "Song.webm").write_bytes(b"")
    monkeypatch.setattr(os, "remove", lambda _: (_ for _ in ()).throw(OSError("locked")))

    yt_downloader.remove_partial_downloads(str(tmp_path), "Song")

    assert os.path.exists(tmp_path / "Song.webm")


def test_remove_partial_downloads_uses_destinations_from_output(tmp_path):
    (tmp_path / "Old.mp3").write_bytes(b"")
    (tmp_path / "Neighbour Finished.mp3").write_bytes(b"")
    (tmp_path / "Real Title.mp3").write_bytes(b"")
    (tmp_path / "Real Title.m4a.part").write_bytes(b"")
    (tmp_path / "Real Title.jpg").write_bytes(b"")
    lines = [
        f"[download] Destination: {tmp_path}/Real Title.m4a",
        f"[ExtractAudio] Destination: {tmp_path}/Real Title.mp3",
        "[download]  10% of 1MiB",
    ]

    assert yt_downloader.own_file_stems(lines, "t0") == {"real title", "t0"}
    yt_downloader.remove_partial_downloads(str(tmp_path), "t0", lines)

    assert sorted(os.listdir(tmp_path)) == ["Neighbour Finished.mp3", "Old.mp3"]
    yt_downloader.remove_partial_downloads(str(tmp_path), None, [])
    assert len(os.listdir(tmp_path)) == 2
