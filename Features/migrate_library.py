import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fix_artwork
import library
import yt_downloader
from providers import TAGS

NOISE_GENRES = {"", "music", "unknown", "other", "genre"}
TITLE_SPLIT = re.compile(r"\s+[-–—]\s+")


def guess_title_and_artist(entry):
    title = (entry.get("title") or "").strip()
    artist = (entry.get("artist") or "").strip()

    if title and artist:
        return title, artist

    parts = TITLE_SPLIT.split(entry["filename"], maxsplit=1)

    if len(parts) == 2:
        return (title or parts[1].strip()), (artist or parts[0].strip())

    return (title or entry["filename"].strip()), artist


def source_for(entry, playlist_source=None):
    if entry.get("umupy_source"):
        return entry["umupy_source"]

    if playlist_source:
        return playlist_source

    for name in ("spotify", "soundcloud", "youtube"):
        if entry.get(f"{name}_id"):
            return name

    return None


def current_metadata(path):
    from mutagen.mp3 import MP3

    try:
        tags = MP3(path).tags
    except Exception:
        return {}

    def text(frame_id):
        frames = tags.getall(frame_id) if tags else []
        return str(frames[0].text[0]).strip() if frames and frames[0].text else ""

    return {"album": text("TALB"), "genre": text("TCON"), "year": text("TDRC")[:4], "track_number": text("TRCK").split("/")[0]}


def plan_file(entry, folder_name, playlist_source=None, genre_from_folder=True):
    existing = current_metadata(entry["path"])
    title, artist = guess_title_and_artist(entry)
    source = source_for(entry, playlist_source)

    metadata = {"title": title, "artists": [artist] if artist else []}

    if existing.get("album"):
        metadata["album"] = existing["album"]

    if existing.get("year", "").isdigit():
        metadata["year"] = existing["year"]

    genre = existing.get("genre", "")

    if genre.strip().lower() in NOISE_GENRES and genre_from_folder:
        genre = folder_name

    if genre:
        metadata["genre"] = genre

    tags = {tag: entry.get(f"{name}_id") for name, tag in TAGS.items() if entry.get(f"{name}_id")}

    if source:
        tags["UMUPY_SOURCE"] = source

    changes = []

    if not entry.get("umupy_source") and source:
        changes.append(f"UMUPY_SOURCE={source}")

    if not entry.get("artist") and artist:
        changes.append(f"artist={artist}")

    if not entry.get("title"):
        changes.append(f"title={title}")

    if existing.get("genre", "").strip().lower() in NOISE_GENRES and metadata.get("genre"):
        changes.append(f"genre={metadata['genre']}")

    return {"path": entry["path"], "tags": tags, "metadata": metadata, "changes": changes}


def folder_label(folder):
    import rekordbox_playlist_creator as rpc

    return rpc.folder_playlist_name(folder)


def scan(root, playlist_source=None, genre_from_folder=True):
    plans = []

    for current, _, names in os.walk(root):
        label = folder_label(current) if os.path.abspath(current) != os.path.abspath(root) else None

        for name in sorted(names):
            if not name.lower().endswith(".mp3"):
                continue

            path = os.path.join(current, name)
            entry, ok = library.read_file(path)

            if not ok:
                plans.append({"path": path, "error": "unreadable MP3", "changes": []})
                continue

            plans.append(plan_file(entry, label or "", playlist_source, genre_from_folder and bool(label)))

    return plans


def apply(plans, log=print):
    done = 0
    failed = 0

    for plan in plans:
        if plan.get("error") or not plan["changes"]:
            continue

        try:
            fix_artwork.fix_audio_artwork(plan["path"], plan["tags"], plan["metadata"])
            done += 1
        except Exception as error:
            failed += 1
            log(f"[ERROR] {plan['path']}: {error}")

    return done, failed


def main(argv=None):
    parser = argparse.ArgumentParser(description="Bring existing downloads up to the current UMUPY tag layout.")
    parser.add_argument("folder", nargs="?", default=yt_downloader.get_downloads_directory(), help="folder to migrate (default: Downloads)")
    parser.add_argument("--apply", action="store_true", help="write the changes; without it only a preview is shown")
    parser.add_argument("--source", choices=sorted(TAGS), help="source of truth to record when a file has no provider tag")
    parser.add_argument("--no-folder-genre", action="store_true", help="do not use the folder name as genre when the genre is missing")
    arguments = parser.parse_args(argv)

    if not os.path.isdir(arguments.folder):
        print(f"[ERROR] Folder not found: {arguments.folder}")
        return 1

    plans = scan(arguments.folder, arguments.source, not arguments.no_folder_genre)
    pending = [plan for plan in plans if plan["changes"]]
    broken = [plan for plan in plans if plan.get("error")]

    print(f"\n{len(plans)} MP3 file(s) found, {len(pending)} need changes, {len(broken)} unreadable.\n")

    for plan in pending:
        print(f"  {os.path.relpath(plan['path'], arguments.folder)}")
        print(f"      {', '.join(plan['changes'])}")

    for plan in broken:
        print(f"  [SKIP] {os.path.relpath(plan['path'], arguments.folder)}: {plan['error']}")

    if not arguments.apply:
        print("\nPreview only. Run again with --apply to write these changes.")
        return 0

    done, failed = apply(pending)
    print(f"\n[OK] {done} file(s) updated, {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
