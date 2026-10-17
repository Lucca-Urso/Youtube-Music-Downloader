import io
import os
import sys

KNOWN_TAGS = ("YOUTUBE_ID", "SPOTIFY_ID", "SOUNDCLOUD_ID", "UMUPY_SOURCE")
METADATA_FIELDS = ("title", "artists", "album", "genre", "year", "track_number")
NOISE_TXXX = ("major_brand", "minor_version", "compatible_brands", "purl", "comment", "synopsis", "description")


def crop_to_square(image):
    width, height = image.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    return image.crop((left, top, left + side, top + side))


def process_thumbnail(image):
    from PIL import Image

    if image.mode in ("RGBA", "P", "LA"):
        image = image.convert("RGB")

    image = crop_to_square(image)
    image = image.resize((800, 800), Image.LANCZOS)
    output = io.BytesIO()
    image.save(output, format="JPEG", quality=90, dpi=(300, 300))
    return output


def build_thumbnail_index(directory):
    image_extensions = {".jpg", ".jpeg", ".png", ".webp"}
    thumbnails = {}

    for file_name in os.listdir(directory):
        file_base_name, extension = os.path.splitext(file_name)
        if extension.lower() in image_extensions:
            thumbnails[file_base_name.lower()] = os.path.join(directory, file_name)

    return thumbnails


def find_thumbnail(audio_base_name, thumbnail_index):
    import difflib
    import re

    normalized_name = audio_base_name.lower()

    if normalized_name in thumbnail_index:
        return thumbnail_index[normalized_name]

    stripped_name = re.sub(r"^\d+\s*[-_.]\s*", "", normalized_name)

    if stripped_name in thumbnail_index:
        return thumbnail_index[stripped_name]

    for thumbnail_name, thumbnail_path in thumbnail_index.items():
        if re.sub(r"^\d+\s*[-_.]\s*", "", thumbnail_name) == normalized_name:
            return thumbnail_path

    similar_names = difflib.get_close_matches(normalized_name, thumbnail_index.keys(), n=1, cutoff=0.7)

    if similar_names:
        return thumbnail_index[similar_names[0]]

    return None


def embed_metadata(audio_path, image_data, tags=None, metadata=None):
    from mutagen.id3 import APIC, COMM, TALB, TCON, TDRC, TIT2, TPE1, TRCK, TXXX
    from mutagen.mp3 import MP3

    audio_file = MP3(audio_path)

    if audio_file.tags is None:
        audio_file.add_tags()

    for tag in KNOWN_TAGS + NOISE_TXXX:
        audio_file.tags.delall(f"TXXX:{tag}")

    audio_file.tags.delall("COMM")

    if image_data is not None:
        audio_file.tags.delall("APIC")
        audio_file.tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="", data=image_data))

    for tag, value in (tags or {}).items():
        if value:
            audio_file.tags.add(TXXX(encoding=3, desc=tag, text=[str(value)]))

    metadata = metadata or {}
    frames = {
        "title": lambda v: TIT2(encoding=3, text=[v]),
        "artists": lambda v: TPE1(encoding=3, text=[", ".join(v) if isinstance(v, list) else str(v)]),
        "album": lambda v: TALB(encoding=3, text=[v]),
        "genre": lambda v: TCON(encoding=3, text=[v]),
        "year": lambda v: TDRC(encoding=3, text=[str(v)]),
        "track_number": lambda v: TRCK(encoding=3, text=[str(v)]),
    }

    for field, build in frames.items():
        value = metadata.get(field)

        if value:
            frame = build(value)
            audio_file.tags.delall(frame.FrameID)
            audio_file.tags.add(frame)

    if not metadata.get("genre"):
        current = audio_file.tags.getall("TCON")

        if current and str(current[0]).strip().lower() in ("music", "unknown", ""):
            audio_file.tags.delall("TCON")

    if not metadata.get("track_number"):
        audio_file.tags.delall("TRCK")

    audio_file.save(v2_version=3)


def fix_audio_artwork(audio_path, tags=None, metadata=None):
    from mutagen.mp3 import MP3
    from PIL import Image

    if not os.path.isfile(audio_path):
        print(f"[ERROR] File not found: {audio_path}")
        return

    directory = os.path.dirname(audio_path)
    file_name = os.path.basename(audio_path)
    audio_base_name = os.path.splitext(file_name)[0]

    print(f"\n[Artwork] {file_name}")

    thumbnail_index = build_thumbnail_index(directory)
    thumbnail_path = find_thumbnail(audio_base_name, thumbnail_index)

    try:
        if thumbnail_path:
            print(f"Thumbnail found: {os.path.basename(thumbnail_path)}")

            processed_image = process_thumbnail(Image.open(thumbnail_path))
            embed_metadata(audio_path, processed_image.getvalue(), tags, metadata)

            try:
                os.remove(thumbnail_path)
            except OSError as error:
                print(f"[WARNING] Could not remove thumbnail: {error}")

            print("[OK] Artwork embedded.")

        else:
            audio_file = MP3(audio_path)
            artwork_list = audio_file.tags.getall("APIC") if audio_file.tags else []

            if not artwork_list:
                embed_metadata(audio_path, None, tags, metadata)
                print("[WARNING] No artwork found. Tags written without artwork.")
                return

            processed_image = process_thumbnail(Image.open(io.BytesIO(artwork_list[0].data)))
            embed_metadata(audio_path, processed_image.getvalue(), tags, metadata)

            print("[OK] Artwork rebuilt from existing APIC.")

    except Exception as error:
        print(f"[ERROR] Failed to process artwork: {error}")


def load_sidecar(audio_path, extra):
    import json

    sidecar = None

    if extra and extra[0] == "--meta":
        sidecar = extra[1] if len(extra) > 1 else None
        extra = extra[2:]

    if not sidecar or not os.path.isfile(sidecar):
        return extra, {}, {}

    try:
        with open(sidecar, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return extra, {}, {}

    return extra, data.get("tags") or {}, data.get("metadata") or {}


def parse_arguments(arguments):
    if not arguments:
        return None

    audio_path, extra = arguments[0], arguments[1:]
    extra, sidecar_tags, metadata = load_sidecar(audio_path, extra)

    if sidecar_tags or metadata:
        tags = dict(sidecar_tags)

        if extra and extra[0] in KNOWN_TAGS and len(extra) % 2 == 0:
            tags.update({extra[i]: extra[i + 1] for i in range(0, len(extra), 2)})

        return audio_path, tags, metadata

    if extra and extra[0] in KNOWN_TAGS:
        if len(extra) % 2:
            return None

        return audio_path, {extra[i]: extra[i + 1] for i in range(0, len(extra), 2)}

    if len(extra) > 2:
        return None

    legacy = dict(zip(("YOUTUBE_ID", "SPOTIFY_ID"), extra))
    return audio_path, legacy


def run(arguments):
    parsed = parse_arguments(arguments)

    if parsed is None:
        print("Usage: python fix_artwork.py <audio_path> [--meta sidecar.json] [TAG value]...")
        print(f"Tags: {', '.join(KNOWN_TAGS)}")
        sys.exit(1)

    fix_audio_artwork(*parsed)


def main():
    run(sys.argv[1:])


if __name__ == "__main__":
    main()
