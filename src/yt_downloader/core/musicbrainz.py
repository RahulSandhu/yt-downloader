import json
import logging
import re
import unicodedata
from time import sleep
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

RELEASE_ENDPOINT = "https://musicbrainz.org/ws/2/release/"
COVER_ART_ENDPOINT = "https://coverartarchive.org"
SEARCH_PAGE = "https://musicbrainz.org/search"
RELEASE_INCLUDES = (
    "artist-credits+recordings+release-groups+labels+media+isrcs+genres+tags"
    "+artist-rels+recording-rels+work-rels+recording-level-rels+work-level-rels"
)
BUSY_STATUSES = (429, 503)
RETRY_DELAYS = (1, 2)
USER_AGENT = (
    "yt-downloader/0.2.0 (https://github.com/RahulSandhu/yt-downloader)"
)
MBID_PATTERN = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE,
)
RELATION_FIELDS = {
    "composer": "composer",
    "lyricist": "lyricist",
    "writer": "writer",
    "producer": "producer",
    "engineer": "engineer",
    "mixer": "mixer",
    "arranger": "arranger",
    "remixer": "remixer",
    "conductor": "conductor",
}
logger = logging.getLogger("musicbrainz")


def _escape_term(value):
    return value.replace("\\", "\\\\").replace('"', '\\"')


def browser_search_url(title, artist):
    terms = []
    if title.strip():
        terms.append(f'recording:"{_escape_term(title.strip())}"')
    if artist.strip():
        terms.append(f'artist:"{_escape_term(artist.strip())}"')
    params = {
        "query": " AND ".join(terms),
        "type": "recording",
        "method": "advanced",
    }
    return f"{SEARCH_PAGE}?{urlencode(params)}"


def parse_release_reference(value):
    value = value.strip()
    if MBID_PATTERN.fullmatch(value):
        return value.lower()

    parts = urlsplit(value)
    segments = [segment for segment in parts.path.split("/") if segment]
    valid_url = (
        parts.scheme in ("http", "https")
        and parts.netloc.lower() in ("musicbrainz.org", "www.musicbrainz.org")
        and len(segments) >= 2
        and segments[0].lower() == "release"
        and MBID_PATTERN.fullmatch(segments[1])
    )
    if valid_url:
        return segments[1].lower()

    raise ValueError("Enter a MusicBrainz release URL or ID.")


def _normalise(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _unique(values):
    seen = set()
    result = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _artist_credit(credit):
    parts = []
    for item in credit or []:
        name = item.get("name") or item.get("artist", {}).get("name", "")
        parts.append(name + item.get("joinphrase", ""))
    return "".join(parts).strip()


def _artist_sort(credit):
    parts = []
    for item in credit or []:
        artist = item.get("artist") or {}
        name = artist.get("sort-name") or item.get("name", "")
        parts.append(name + item.get("joinphrase", ""))
    return "".join(parts).strip()


def _artist_ids(credit):
    return _unique(
        (item.get("artist") or {}).get("id") for item in credit or []
    )


def _pick_genre(*sources):
    for genres in sources:
        if not genres:
            continue
        best = max(genres, key=lambda genre: genre.get("count", 0))
        if best.get("name"):
            return best["name"]
    return None


def _find_track(release, song_title):
    target = _normalise(song_title)
    if not target:
        raise ValueError("Enter a song name to match the track in that release.")

    matches = []
    for medium in release.get("media") or []:
        for track in medium.get("tracks") or []:
            recording = track.get("recording") or {}
            titles = (track.get("title"), recording.get("title"))
            if any(title and _normalise(title) == target for title in titles):
                matches.append((medium, track))

    if not matches:
        raise ValueError(
            f'No track matching "{song_title}" was found in that release.'
        )
    if len(matches) > 1:
        raise ValueError(
            f'Multiple tracks match "{song_title}" in that release.'
        )
    return matches[0]


def _collect_relations(recording):
    fields = {name: [] for name in RELATION_FIELDS.values()}
    work_ids = []
    composer_ids = []

    def visit(relations):
        for relation in relations or []:
            relation_type = relation.get("type")
            artist = relation.get("artist")
            if relation_type in RELATION_FIELDS and artist:
                fields[RELATION_FIELDS[relation_type]].append(artist.get("name"))
                if relation_type == "composer" and artist.get("id"):
                    composer_ids.append(artist["id"])
            work = relation.get("work")
            if work:
                if work.get("id"):
                    work_ids.append(work["id"])
                visit(work.get("relations"))

    visit(recording.get("relations"))
    for name, values in fields.items():
        fields[name] = _unique(values)
    return fields, _unique(work_ids), _unique(composer_ids)


def _to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def extract_release_metadata(release, song_title):
    medium, track = _find_track(release, song_title)
    recording = track.get("recording") or {}
    release_group = release.get("release-group") or {}
    release_credit = release.get("artist-credit") or []
    track_credit = (
        track.get("artist-credit")
        or recording.get("artist-credit")
        or release_credit
    )

    tags = {
        "title": track.get("title") or recording.get("title") or song_title,
        "artist": _artist_credit(track_credit),
        "artistsort": _artist_sort(track_credit),
        "album": release.get("title", ""),
        "albumartist": _artist_credit(release_credit),
        "albumartistsort": _artist_sort(release_credit),
        "musicbrainz_recordingid": recording.get("id", ""),
        "musicbrainz_trackid": track.get("id", ""),
        "musicbrainz_albumid": release.get("id", ""),
        "musicbrainz_releasegroupid": release_group.get("id", ""),
        "musicbrainz_artistid": _artist_ids(track_credit),
        "musicbrainz_albumartistid": _artist_ids(release_credit),
    }

    date = release.get("date")
    if date:
        tags["date"] = date
    original_date = release_group.get("first-release-date")
    if original_date:
        tags["originaldate"] = original_date

    track_number = _to_int(track.get("position"))
    if track_number is None:
        track_number = _to_int(track.get("number"))
    if track_number is not None:
        tags["tracknumber"] = track_number
    total_tracks = _to_int(medium.get("track-count"))
    if total_tracks is None:
        total_tracks = len(medium.get("tracks") or [])
    if total_tracks:
        tags["totaltracks"] = total_tracks

    disc_number = _to_int(medium.get("position"))
    if disc_number is not None:
        tags["discnumber"] = disc_number
    total_discs = len(release.get("media") or [])
    if total_discs:
        tags["totaldiscs"] = total_discs

    genre = _pick_genre(
        release.get("genres"),
        release_group.get("genres"),
        recording.get("genres"),
        [
            genre
            for item in track_credit
            for genre in (item.get("artist") or {}).get("genres") or []
        ],
        [
            genre
            for item in release_credit
            for genre in (item.get("artist") or {}).get("genres") or []
        ],
    )
    if genre:
        tags["genre"] = genre

    labels = []
    catalog_numbers = []
    for info in release.get("label-info") or []:
        label = (info.get("label") or {}).get("name", "").strip()
        if label and label.lower() != "[no label]":
            labels.append(label)
        catalog_number = (info.get("catalog-number") or "").strip()
        if catalog_number and catalog_number.lower() != "[none]":
            catalog_numbers.append(catalog_number)
    labels = _unique(labels)
    catalog_numbers = _unique(catalog_numbers)
    if labels:
        tags["label"] = labels
    if catalog_numbers:
        tags["catalognumber"] = catalog_numbers

    barcode = release.get("barcode")
    if barcode:
        tags["barcode"] = barcode
    asin = release.get("asin")
    if asin:
        tags["asin"] = asin

    isrcs = _unique(recording.get("isrcs") or [])
    if isrcs:
        tags["isrc"] = isrcs
    media = medium.get("format")
    if media:
        tags["media"] = media

    status = release.get("status")
    if status:
        tags["releasestatus"] = status.lower()
    primary_type = release_group.get("primary-type")
    secondary_types = release_group.get("secondary-types") or []
    release_types = [primary_type.lower()] if primary_type else []
    release_types.extend(value.lower() for value in secondary_types)
    if release_types:
        tags["releasetype"] = " + ".join(release_types)
    if "compilation" in [value.lower() for value in secondary_types]:
        tags["compilation"] = True

    country = release.get("country")
    if country:
        tags["releasecountry"] = country

    relations, work_ids, composer_ids = _collect_relations(recording)
    for name, values in relations.items():
        if values:
            tags[name] = values
    if work_ids:
        tags["musicbrainz_workid"] = work_ids
    if composer_ids:
        tags["musicbrainz_composerid"] = composer_ids

    return {name: value for name, value in tags.items() if value not in ("", None, [])}


def _open_url(request, timeout):
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            return urlopen(request, timeout=timeout)
        except HTTPError as error:
            if error.code in BUSY_STATUSES and attempt < len(RETRY_DELAYS):
                delay = RETRY_DELAYS[attempt]
                logger.warning(
                    "MusicBrainz returned %s, retrying in %ss",
                    error.code,
                    delay,
                )
                sleep(delay)
                continue
            raise


def _request_json(url, timeout):
    request = Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with _open_url(request, timeout) as response:
            return json.loads(response.read())
    except HTTPError as error:
        if error.code in BUSY_STATUSES:
            logger.error("MusicBrainz is busy after retries")
            raise RuntimeError(
                "MusicBrainz is busy. Try again later."
            ) from error
        logger.error("MusicBrainz request failed: %s", error)
        raise RuntimeError(
            "MusicBrainz lookup failed. Please try again later."
        ) from error
    except (OSError, ValueError) as error:
        logger.error("MusicBrainz request failed: %s", error)
        raise RuntimeError(
            "MusicBrainz lookup failed. Please try again later."
        ) from error


def _cover_url(release):
    release_id = release.get("id")
    cover_info = release.get("cover-art-archive") or {}
    if release_id and cover_info.get("front", True):
        return f"{COVER_ART_ENDPOINT}/release/{release_id}/front-500"

    group_id = (release.get("release-group") or {}).get("id")
    if group_id:
        return f"{COVER_ART_ENDPOINT}/release-group/{group_id}/front-500"
    return None


def _image_mime(data, content_type):
    mime = content_type.split(";")[0].strip().lower()
    if mime in ("image/jpeg", "image/png"):
        return mime
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return "image/jpeg"


def _fetch_cover(release, timeout):
    url = _cover_url(release)
    if not url:
        return None
    request = Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "image/jpeg,image/png"},
    )
    try:
        with _open_url(request, timeout) as response:
            data = response.read()
            content_type = response.headers.get("Content-Type", "")
    except (OSError, ValueError) as error:
        logger.warning("Could not download cover art: %s", error)
        return None
    if not data:
        return None
    return {"data": data, "mime": _image_mime(data, content_type)}


def fetch_release(reference, song_title, timeout=10):
    mbid = parse_release_reference(reference)
    logger.info("Fetching release %s", mbid)
    params = {"inc": RELEASE_INCLUDES, "fmt": "json"}
    url = f"{RELEASE_ENDPOINT}{mbid}?{urlencode(params)}"
    release = _request_json(url, timeout)
    try:
        tags = extract_release_metadata(release, song_title)
    except ValueError as error:
        logger.error("%s", error)
        raise
    logger.info(
        "Matched track: %s - %s",
        tags.get("artist", ""),
        tags.get("title", song_title),
    )
    if tags.get("album"):
        logger.info("Release: %s", tags["album"])
    cover = _fetch_cover(release, timeout)
    if cover:
        logger.info(
            "Downloaded cover art (%s, %s bytes)",
            cover["mime"],
            len(cover["data"]),
        )
    else:
        logger.warning("No cover art available")
    return {"tags": tags, "cover": cover}
