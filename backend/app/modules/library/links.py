"""When are two links the same material? Used to warn before saving a link twice."""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit

# tracking and sharing parameters: they change from share to share but point to the same page
_NOISE = re.compile(r"^(utm_\w+|fbclid|gclid|yclid|mc_\w+|igsh|igshid|si|feature|ref|ref_src|share_id|_t|_r)$")
_YOUTUBE_ID = re.compile(r"^[\w-]{11}$")


def youtube_id(parts) -> str:
    host = parts.netloc.lower().removeprefix("www.").removeprefix("m.").removeprefix("music.")
    path = parts.path
    if host == "youtu.be":
        vid = path.strip("/").split("/")[0]
    elif host.endswith("youtube.com"):
        if path == "/watch":
            vid = dict(parse_qsl(parts.query)).get("v", "")
        else:
            m = re.match(r"^/(shorts|live|embed|v)/([\w-]+)", path)
            vid = m.group(2) if m else ""
    else:
        return ""
    return vid if _YOUTUBE_ID.match(vid) else ""


def link_key(url: str) -> str:
    """A normal form of the link: the same for http/https, www., a trailing slash, #anchors, tracking
    parameters and the many forms of a YouTube video link ("youtu.be/X", "watch?v=X&t=42", "shorts/X")."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip()
    vid = youtube_id(parts)
    if vid:
        return f"youtube:{vid}"
    host = parts.netloc.lower().removeprefix("www.")
    if host.endswith(":443") or host.endswith(":80"):
        host = host.rsplit(":", 1)[0]
    query = sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _NOISE.match(k.lower()))
    path = parts.path.rstrip("/") or ""
    return f"{host}{path}" + (f"?{urlencode(query)}" if query else "")
