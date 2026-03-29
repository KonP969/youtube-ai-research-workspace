import subprocess


def error_payload(
    code,
    message,
    *,
    retriable=False,
    details=None,
    scope="global",
    title=None,
    url=None,
):
    payload = {
        "code": code,
        "message": message,
        "retriable": retriable,
        "scope": scope,
    }
    if details is not None:
        payload["details"] = details
    if title is not None:
        payload["title"] = title
    if url is not None:
        payload["url"] = url
    return payload


def classify_exception(error, *, scope="global", title=None, url=None):
    original_message = str(error)
    message = original_message
    lower_message = original_message.lower()
    error_name = error.__class__.__name__.lower()
    details = None

    if "cancelled" in error_name or "stopped by the user" in lower_message:
        code = "CANCELLED"
        retriable = True
        message = "Processing was stopped. You can start another scrape whenever you're ready."
    elif any(token in error_name for token in ("ipblocked", "requestblocked")) or (
        "youtube is blocking requests from your ip" in lower_message
        or "youtube temporarily blocked requests from your ip" in lower_message
    ):
        code = "REQUEST_BLOCKED"
        retriable = True
        message = (
            "YouTube temporarily blocked requests from your IP while retrieving transcripts. "
            "Wait a few minutes, then retry with a smaller range."
        )
    elif isinstance(error, subprocess.TimeoutExpired) or "timeout" in lower_message:
        code = "TIMEOUT"
        retriable = True
    elif "invalid channel url format" in lower_message or "invalid channel url" in lower_message:
        code = "INVALID_CHANNEL_URL"
        retriable = False
    elif "no videos found" in lower_message:
        code = "NO_VIDEOS_FOUND"
        retriable = False
    elif "no transcripts were downloaded" in lower_message:
        code = "NO_TRANSCRIPTS"
        retriable = False
    elif "failed with return code" in lower_message:
        code = "YT_DLP_ERROR"
        retriable = True
        message = (
            "We could not fetch the channel video list from YouTube. "
            "Please retry in a moment or reduce the requested range."
        )
    elif any(token in error_name for token in ("notranscript", "transcriptdisabled", "transcriptsdisabled")):
        code = "NO_SUBTITLES"
        retriable = False
        message = "This video does not expose subtitles, so no transcript could be saved."
    elif "subtitle" in lower_message or "transcript" in lower_message:
        code = "NO_SUBTITLES"
        retriable = False
        message = "No usable subtitles were available for this video."
    else:
        code = "PROCESSING_ERROR"
        retriable = False

    if message != original_message:
        details = {"originalMessage": original_message}

    return error_payload(
        code,
        message,
        retriable=retriable,
        details=details,
        scope=scope,
        title=title,
        url=url,
    )
