import os
import shutil
from datetime import datetime

AUDIO_EXTENSIONS = {".mp3", ".m4a", ".wav", ".flac", ".aiff", ".aif"}


def normalize_path(path):
    return os.path.normcase(os.path.normpath(os.path.abspath(str(path))))


def read_audio_details(path):
    from mutagen.mp3 import MP3

    details = {"album": "", "genre": "", "year": None, "track_number": None, "length": None, "bitrate": None, "sample_rate": None}

    try:
        audio = MP3(path)
    except Exception:
        return details

    tags = audio.tags or {}

    def text(frame_id):
        frames = tags.getall(frame_id) if tags else []
        return str(frames[0].text[0]).strip() if frames and frames[0].text else ""

    details["album"] = text("TALB")
    details["genre"] = text("TCON")
    year = text("TDRC")[:4]
    details["year"] = int(year) if year.isdigit() else None
    track = text("TRCK").split("/")[0]
    details["track_number"] = int(track) if track.isdigit() else None

    if audio.info:
        details["length"] = int(round(audio.info.length)) if audio.info.length else None
        details["bitrate"] = int(audio.info.bitrate / 1000) if audio.info.bitrate else None
        details["sample_rate"] = audio.info.sample_rate or None

    return details


def list_local_tracks(folder):
    import library

    tracks = []

    for root, _, names in os.walk(folder):
        for name in sorted(names):
            if os.path.splitext(name)[1].lower() not in AUDIO_EXTENSIONS:
                continue

            path = os.path.join(root, name)
            entry = {"path": path, "title": os.path.splitext(name)[0], "artist": ""}

            if name.lower().endswith(".mp3"):
                info, _ = library.read_file(path)
                entry["title"] = info["title"] or entry["title"]
                entry["artist"] = info["artist"]
                entry.update(read_audio_details(path))

            tracks.append(entry)

    return tracks


def find_or_create(db, getter, adder, name):
    if not name:
        return None

    existing = next((row for row in getter(Name=name)), None)
    return existing or adder(name)


def content_fields(db, track):
    fields = {"Title": track["title"]}
    artist = find_or_create(db, db.get_artist, db.add_artist, track.get("artist"))
    genre = find_or_create(db, db.get_genre, db.add_genre, track.get("genre"))
    album = None

    if track.get("album"):
        album = next((row for row in db.get_album(Name=track["album"])), None) or db.add_album(track["album"], artist=artist)

    if artist is not None:
        fields["ArtistID"] = artist.ID

    if album is not None:
        fields["AlbumID"] = album.ID

    if genre is not None:
        fields["GenreID"] = genre.ID

    for key, column in (("year", "ReleaseYear"), ("track_number", "TrackNo"), ("length", "Length"), ("bitrate", "BitRate"), ("sample_rate", "SampleRate")):
        if track.get(key):
            fields[column] = track[key]

    return fields


def playlist_name_for(folder):
    import rekordbox_playlist_creator as rpc

    return rpc.folder_playlist_name(folder)


def find_playlist(db, name):
    for playlist in db.get_playlist():
        if playlist.Name == name and not getattr(playlist, "SmartList", None):
            return playlist

    return None


def collection_by_path(db):
    index = {}

    for content in db.get_content():
        if content.FolderPath:
            index.setdefault(normalize_path(content.FolderPath), content)

    return index


def playlist_songs(db, playlist):
    songs = []

    for song in db.get_playlist_songs(PlaylistID=playlist.ID):
        content = song.Content
        songs.append({
            "song_id": song.ID,
            "path": content.FolderPath if content else None,
            "title": (content.Title if content else None) or "",
            "artist": (content.Artist.Name if content and content.Artist else "") or "",
        })

    return songs


def plan_sync(db, folder, playlist_name=None):
    playlist_name = playlist_name or playlist_name_for(folder)
    local_tracks = list_local_tracks(folder)
    collection = collection_by_path(db)
    playlist = find_playlist(db, playlist_name)
    songs = playlist_songs(db, playlist) if playlist else []
    in_playlist = {normalize_path(song["path"]): song for song in songs if song["path"]}
    local_paths = {normalize_path(track["path"]) for track in local_tracks}

    add = []
    keep = []

    for track in local_tracks:
        key = normalize_path(track["path"])
        item = {**track, "in_collection": key in collection}

        if key in in_playlist:
            keep.append(item)
        else:
            add.append(item)

    remove = [song for key, song in in_playlist.items() if key not in local_paths]

    return {
        "playlist": playlist_name,
        "exists": playlist is not None,
        "folder": folder,
        "add": add,
        "keep": keep,
        "remove": remove,
    }


def database_stamp(db):
    path = os.path.join(str(getattr(db, "db_directory", "") or ""), "master.db")

    if not os.path.isfile(path):
        return None

    stat = os.stat(path)
    return (stat.st_mtime_ns, stat.st_size)


def backup_database(db, backup_root):
    source = os.path.join(str(db.db_directory), "master.db")

    if not os.path.isfile(source):
        return None

    os.makedirs(backup_root, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = os.path.join(backup_root, f"master_{stamp}.db")
    shutil.copy2(source, target)
    return target


def apply_sync(db, plan, add_paths, remove_song_ids, backup_root=None):
    result = {"backup": None, "created": False, "added": [], "removed": [], "errors": []}

    if backup_root:
        result["backup"] = backup_database(db, backup_root)

    playlist = find_playlist(db, plan["playlist"])

    if playlist is None and add_paths:
        playlist = db.create_playlist(plan["playlist"])
        result["created"] = True

    collection = collection_by_path(db)
    wanted = {normalize_path(path) for path in add_paths}

    for track in plan["add"]:
        key = normalize_path(track["path"])

        if key not in wanted:
            continue

        try:
            content = collection.get(key)

            if content is None:
                content = db.add_content(track["path"], **content_fields(db, track))
                collection[key] = content

            db.add_to_playlist(playlist, content)
            result["added"].append(track["path"])
        except Exception as error:
            result["errors"].append({"path": track["path"], "error": str(error)})

    wanted_removals = set(remove_song_ids)

    for song in plan["remove"]:
        if song["song_id"] not in wanted_removals or playlist is None:
            continue

        try:
            db.remove_from_playlist(playlist, song["song_id"])
            result["removed"].append(song["path"])
        except Exception as error:
            result["errors"].append({"path": song["path"], "error": str(error)})

    if result["added"] or result["removed"] or result["created"]:
        db.commit()

    return result
