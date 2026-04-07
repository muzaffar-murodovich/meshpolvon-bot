import asyncio
import logging
import os
import re
import glob
from urllib.request import urlopen, Request

import instaloader

from config import INSTAGRAM_USERNAME, INSTAGRAM_PASSWORD, TEMP_DIR

logger = logging.getLogger(__name__)

_loader: instaloader.Instaloader | None = None


def _get_loader() -> instaloader.Instaloader:
    """Instaloader instansiyasini yaratadi va login qiladi (bir marta)."""
    global _loader
    if _loader is not None:
        return _loader

    L = instaloader.Instaloader(
        download_video_thumbnails=False,
        download_geotags=False,
        download_comments=False,
        save_metadata=False,
        compress_json=False,
        post_metadata_txt_pattern="",
        max_connection_attempts=1,
        request_timeout=15,
        quiet=True,
    )

    if INSTAGRAM_USERNAME:
        try:
            L.load_session_from_file(INSTAGRAM_USERNAME)
            logger.info("Instagram sessiya yuklandi: %s", INSTAGRAM_USERNAME)
        except FileNotFoundError:
            if INSTAGRAM_PASSWORD:
                try:
                    L.login(INSTAGRAM_USERNAME, INSTAGRAM_PASSWORD)
                    logger.info("Instagram login muvaffaqiyatli")
                except Exception as e:
                    logger.warning("Instagram login xatosi: %s", e)
            else:
                logger.warning("Instagram sessiya fayli topilmadi va parol o'rnatilmagan")
    else:
        logger.warning("INSTAGRAM_USERNAME o'rnatilmagan")

    _loader = L
    return _loader


def _extract_shortcode(url: str) -> str | None:
    m = re.search(r"/(?:p|reel)/([^/?#]+)", url)
    return m.group(1) if m else None


def _extract_story_info(url: str) -> tuple[str, int] | None:
    m = re.search(r"/stories/([^/?#]+)/(\d+)", url)
    if m and m.group(1) != "highlights":
        return m.group(1), int(m.group(2))
    return None


def _extract_highlight_info(url: str) -> tuple[int, int | None] | None:
    """Highlight ID va ixtiyoriy media_id ni oladi."""
    m = re.search(r"/stories/highlights/(\d+)", url)
    if not m:
        return None
    hl_id = int(m.group(1))
    # ?media_id=123 parametri bo'lishi mumkin
    media_m = re.search(r"[?&]media_id=(\d+)", url)
    media_id = int(media_m.group(1)) if media_m else None
    return hl_id, media_id


def _save_url(media_url: str, filepath: str) -> str | None:
    """URL dan faylni yuklab saqlaydi."""
    try:
        req = Request(media_url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=30) as resp:
            with open(filepath, "wb") as f:
                f.write(resp.read())
        return filepath
    except Exception as e:
        logger.warning("Fayl yuklab olishda xatolik: %s", e)
        return None


def _download_post_direct(L: instaloader.Instaloader, shortcode: str, target_dir: str) -> list[str]:
    """Post/reel mediasini to'g'ridan-to'g'ri URL orqali yuklab oladi."""
    post = instaloader.Post.from_shortcode(L.context, shortcode)
    files = []

    if post.typename == "GraphSidecar":
        # Carousel — bir nechta rasm/video
        for i, node in enumerate(post.get_sidecar_nodes(), 1):
            if node.is_video:
                ext = ".mp4"
                media_url = node.video_url
            else:
                ext = ".jpg"
                media_url = node.display_url
            filepath = os.path.join(target_dir, f"{shortcode}_{i}{ext}")
            result = _save_url(media_url, filepath)
            if result:
                files.append(result)
    elif post.is_video:
        filepath = os.path.join(target_dir, f"{shortcode}.mp4")
        result = _save_url(post.video_url, filepath)
        if result:
            files.append(result)
    else:
        # Bitta rasm
        filepath = os.path.join(target_dir, f"{shortcode}.jpg")
        result = _save_url(post.url, filepath)
        if result:
            files.append(result)

    return files


async def download_instagram(url: str) -> list[str]:
    """
    Instagram URL ni yuklab oladi.
    Qaytaradi: yuklab olingan fayllar ro'yxati (bo'sh bo'lishi mumkin).
    """
    task_id = id(asyncio.current_task())
    target_dir = os.path.join(TEMP_DIR, f"ig_{task_id}")
    os.makedirs(target_dir, exist_ok=True)

    def _run() -> list[str]:
        L = _get_loader()

        try:
            # Highlight
            hl_info = _extract_highlight_info(url)
            if hl_info:
                hl_id, target_media_id = hl_info
                # REST API orqali highlight itemlarini olamiz
                sess = L.context._session
                resp = sess.get(
                    "https://www.instagram.com/api/v1/feed/reels_media/",
                    params={"reel_ids": f"highlight:{hl_id}"},
                    headers={"X-IG-App-ID": "936619743392459"},
                )
                resp.raise_for_status()
                data = resp.json()
                reel = data.get("reels", {}).get(f"highlight:{hl_id}")
                if not reel:
                    logger.warning("Highlight topilmadi: %s", hl_id)
                    return []
                items = reel.get("items", [])
                files = []
                for it in items:
                    pk = it.get("pk")
                    if target_media_id and str(pk) != str(target_media_id):
                        continue
                    # media_type: 1=photo, 2=video
                    if it.get("video_versions"):
                        ext = ".mp4"
                        media_url = it["video_versions"][0]["url"]
                    elif it.get("image_versions2"):
                        ext = ".jpg"
                        media_url = it["image_versions2"]["candidates"][0]["url"]
                    else:
                        continue
                    filepath = os.path.join(target_dir, f"hl_{pk}{ext}")
                    result = _save_url(media_url, filepath)
                    if result:
                        files.append(result)
                    if target_media_id:
                        break
                return files

            # Story
            story_info = _extract_story_info(url)
            if story_info:
                username, media_id = story_info
                profile = instaloader.Profile.from_username(L.context, username)
                for story in L.get_stories(userids=[profile.userid]):
                    for item in story.get_items():
                        if item.mediaid == media_id:
                            if item.is_video:
                                ext, media_url = ".mp4", item.video_url
                            else:
                                ext, media_url = ".jpg", item.url
                            filepath = os.path.join(target_dir, f"story_{media_id}{ext}")
                            result = _save_url(media_url, filepath)
                            return [result] if result else []
                return []

            # Post / Reel
            shortcode = _extract_shortcode(url)
            if shortcode:
                return _download_post_direct(L, shortcode, target_dir)

        except Exception as e:
            logger.warning("Instagram yuklab olishda xatolik: %s", e)

        return []

    return await asyncio.get_event_loop().run_in_executor(None, _run)
