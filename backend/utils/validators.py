import re
from urllib.parse import parse_qs, urlparse


def sanitize_filename(filename):
    cleaned = re.sub(r'[<>:"/\\|?*]', "_", filename)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().rstrip(".")
    return cleaned[:180] or "transcript"


def extract_channel_name(channel_url):
    if "@" not in channel_url:
        return ""

    channel_name = channel_url.split("@", 1)[1]
    channel_name = channel_name.split("/", 1)[0]
    channel_name = channel_name.split("?", 1)[0]
    return channel_name.strip()


def extract_video_id(video_url):
    parsed_url = urlparse(video_url)
    if "youtu.be" in parsed_url.netloc:
        return parsed_url.path.lstrip("/")
    return parse_qs(parsed_url.query).get("v", [None])[0]


def normalize_channel_videos_url(channel_url):
    base, separator, query = channel_url.partition("?")
    normalized = base.rstrip("/")

    if not normalized.endswith("/videos"):
        normalized = f"{normalized}/videos"

    if separator and query:
        return f"{normalized}?{query}"

    return normalized


def select_video_filters(option, value):
    if option == "months":
        return {"months": value, "num_videos": None}
    return {"months": None, "num_videos": value}
