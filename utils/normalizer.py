import base64
import re
from urllib.parse import urlparse, urlunparse, parse_qs


def normalize_url(url: str) -> tuple[str, str | None]:
    """
    URLni normallashtiradi va platformani aniqlaydi.
    Return: (normalized_url, platform) yoki (url, None) agar tanilmasa
    """
    url = url.strip()

    # Twitter / X
    twitter = re.match(
        r"https?://(?:www\.)?"
        r"(?:twitter\.com|x\.com|mobile\.twitter\.com|mobile\.x\.com)"
        r"(/\S+/status/\d+)",
        url,
    )
    if twitter:
        return f"https://twitter.com{twitter.group(1)}", "twitter"

    # Instagram share link: /s/<base64>?story_media_id=...
    ig_share = re.match(
        r"https?://(?:www\.)?instagram\.com/s/([A-Za-z0-9_=+/-]+)",
        url,
    )
    if ig_share:
        try:
            decoded = base64.b64decode(ig_share.group(1)).decode()
        except Exception:
            decoded = ""
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        story_media_id = qs.get("story_media_id", [None])[0]

        if decoded.startswith("highlight:"):
            hl_id = decoded.split(":", 1)[1]
            if story_media_id:
                media_id = story_media_id.split("_")[0]
                return f"https://www.instagram.com/stories/highlights/{hl_id}/?media_id={media_id}", "instagram"
            return f"https://www.instagram.com/stories/highlights/{hl_id}/", "instagram"

    # Instagram: /p/X, /reel/X, /stories/user/id, /stories/highlights/id
    instagram = re.match(
        r"https?://(?:www\.)?instagram\.com"
        r"(/(p|reel)/[^/?#]+/?|/stories/highlights/\d+/?|/stories/[^/?#]+/\d+/?)",
        url,
    )
    if instagram:
        return f"https://www.instagram.com{instagram.group(1)}", "instagram"

    # YouTube
    yt_short = re.match(r"https?://youtu\.be/([^/?#]+)", url)
    if yt_short:
        return f"https://www.youtube.com/watch?v={yt_short.group(1)}", "youtube"

    yt_full = re.match(
        r"https?://(?:www\.)?youtube\.com/watch\?.*v=([^&]+)", url
    )
    if yt_full:
        return f"https://www.youtube.com/watch?v={yt_full.group(1)}", "youtube"

    yt_shorts = re.match(r"https?://(?:www\.)?youtube\.com/shorts/([^/?#]+)", url)
    if yt_shorts:
        return f"https://www.youtube.com/watch?v={yt_shorts.group(1)}", "youtube"

    return url, None


def is_supported_url(url: str) -> bool:
    _, platform = normalize_url(url)
    return platform is not None
