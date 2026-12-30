import os

from mutagen.mp4 import MP4, MP4Cover, MP4StreamInfoError

TEXT_TAGS = {
    "artist": "\xa9ART",
    "title": "\xa9nam",
    "album": "\xa9alb",
    "composer": "\xa9wrt",
    "albumartist": "aART",
    "grouping": "\xa9grp",
    "date": "\xa9day",
    "genre": "\xa9gen",
    "lyrics": "\xa9lyr",
    "comment": "\xa9cmt",
    "encodedby": "\xa9too",
    "director": "\xa9dir",
    "copyright": "cprt",
    "albumsort": "soal",
    "albumartistsort": "soaa",
    "artistsort": "soar",
    "titlesort": "sonm",
    "composersort": "soco",
    "showsort": "sosn",
    "show": "tvsh",
    "work": "\xa9wrk",
    "movement": "\xa9mvn",
}
FREEFORM_TAGS = {
    "musicbrainz_recordingid": "MusicBrainz Track Id",
    "musicbrainz_artistid": "MusicBrainz Artist Id",
    "musicbrainz_albumid": "MusicBrainz Album Id",
    "musicbrainz_albumartistid": "MusicBrainz Album Artist Id",
    "releasestatus": "MusicBrainz Album Status",
    "releasecountry": "MusicBrainz Album Release Country",
    "releasetype": "MusicBrainz Album Type",
    "musicbrainz_workid": "MusicBrainz Work Id",
    "musicbrainz_composerid": "MusicBrainz Composer Id",
    "musicbrainz_releasegroupid": "MusicBrainz Release Group Id",
    "musicbrainz_trackid": "MusicBrainz Release Track Id",
    "asin": "ASIN",
    "barcode": "BARCODE",
    "producer": "PRODUCER",
    "lyricist": "LYRICIST",
    "conductor": "CONDUCTOR",
    "engineer": "ENGINEER",
    "mixer": "MIXER",
    "remixer": "REMIXER",
    "isrc": "ISRC",
    "media": "MEDIA",
    "label": "LABEL",
    "catalognumber": "CATALOGNUMBER",
    "language": "LANGUAGE",
    "script": "SCRIPT",
    "mood": "MOOD",
    "subtitle": "SUBTITLE",
    "discsubtitle": "DISCSUBTITLE",
    "key": "initialkey",
    "artists": "ARTISTS",
    "albumartists": "ALBUMARTISTS",
}
SPECIAL_TAGS = {
    "tracknumber",
    "totaltracks",
    "discnumber",
    "totaldiscs",
    "compilation",
}
SUPPORTED_EXTENSIONS = (".mp4", ".m4a", ".m4v", ".mov")


def _as_values(value):
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if item not in (None, "")]
    if value in (None, ""):
        return []
    return [str(value)]


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _apply_cover(mp4_tags, cover):
    if not cover or not cover.get("data"):
        return
    if cover.get("mime") == "image/png":
        image_format = MP4Cover.FORMAT_PNG
    else:
        image_format = MP4Cover.FORMAT_JPEG
    mp4_tags["covr"] = [MP4Cover(cover["data"], image_format)]


def _apply_release_tags(mp4_tags, metadata, cover):
    for name, value in metadata.items():
        if name in ("tracknumber", "totaltracks", "discnumber", "totaldiscs"):
            continue
        if name == "compilation":
            if value:
                mp4_tags["cpil"] = True
            continue
        values = _as_values(value)
        if not values:
            continue
        if name in TEXT_TAGS:
            mp4_tags[TEXT_TAGS[name]] = values
            continue
        tag_name = FREEFORM_TAGS.get(name, name)
        mp4_tags[f"----:com.apple.iTunes:{tag_name}"] = [
            item.encode("utf-8") for item in values
        ]

    track_number = _as_int(metadata.get("tracknumber"))
    if track_number is not None:
        total_tracks = _as_int(metadata.get("totaltracks")) or 0
        mp4_tags["trkn"] = [(track_number, total_tracks)]

    disc_number = _as_int(metadata.get("discnumber"))
    if disc_number is not None:
        total_discs = _as_int(metadata.get("totaldiscs")) or 0
        mp4_tags["disk"] = [(disc_number, total_discs)]

    _apply_cover(mp4_tags, cover)


def write_release_metadata(filepath, metadata, cover=None):
    ext = os.path.splitext(filepath)[1].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return

    try:
        audio = MP4(filepath)
        if audio.tags is None:
            audio.add_tags()
        audio.tags.clear()
        _apply_release_tags(audio.tags, metadata, cover)
        audio.save()
    except MP4StreamInfoError:
        pass


def write_metadata(filepath, title, artist=""):
    ext = os.path.splitext(filepath)[1].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return

    try:
        tags = MP4(filepath)
        tags["\xa9nam"] = [title]
        if artist:
            tags["\xa9ART"] = [artist]
        tags.save()
    except MP4StreamInfoError:
        pass
