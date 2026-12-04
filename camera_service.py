"""Telecamere pubbliche: probing, immagini e stream."""

import hashlib
import io
import json
import re
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen



runtime = None

def _camera_stream(tags, surveillance):
    keys = runtime.CAMERA_STREAM_TAGS + (runtime.CAMERA_PAGE_TAGS if surveillance else ())
    for key in keys:
        value = str(tags.get(key) or "").strip()
        if value.startswith(("http://", "https://")):
            return value
    return ""


def _camera_box(radius_km):
    for limit, delta, nodes in runtime.CAMERA_BOXES:
        if radius_km <= limit:
            return delta, nodes
    return runtime.CAMERA_BOXES[-1][1], runtime.CAMERA_BOXES[-1][2]


def _camera_link(url):
    """A camera address worth fetching: http(s), a public host, nothing local."""
    try:
        parts = urlsplit(str(url or "").strip())
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    if parts.username or parts.password:
        return ""
    host = parts.hostname.strip("[]").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith((
        ".local", ".internal", ".home", ".lan",
    )):
        return ""
    # A camera is on the internet: the hub must not be a door to this
    # machine's own network.
    if not runtime._camera_public_host(host, parts.port or 80):
        return ""
    return runtime.urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))


def _camera_public_host(host, port):
    """True when every address this host resolves to is on the public net."""
    try:
        addresses = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    for info in addresses:
        try:
            address = runtime.ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if not address.is_global:
            return False
    return True


def _camera_kind(body, header):
    """The picture type of these bytes, even when the host lies about it."""
    if body[:2] == b"\xff\xd8":
        return "image/jpeg"
    if body[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    if body[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if body[4:12] in (b"ftypavif", b"ftypavis"):
        return "image/avif"
    return header if header in runtime.CAMERA_IMAGE_TYPES else ""


def _camera_size(body):
    """Width and height of a picture, read from its own header: a logo banner
    is as wide as the page and six times taller than a frame, and it must not
    pass for the camera."""
    if body[:2] == b"\xff\xd8":
        index = 2
        while index + 9 < len(body):
            if body[index] != 0xFF:
                index += 1
                continue
            marker = body[index + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                          0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                height = int.from_bytes(body[index + 5:index + 7], "big")
                width = int.from_bytes(body[index + 7:index + 9], "big")
                return width, height
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                index += 2
                continue
            length = int.from_bytes(body[index + 2:index + 4], "big")
            if length < 2:
                return None
            index += 2 + length
        return None
    if body[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(body[16:20], "big"), int.from_bytes(body[20:24], "big")
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        chunk = body[12:16]
        if chunk == b"VP8X" and len(body) >= 30:
            return int.from_bytes(body[24:27], "little") + 1, int.from_bytes(
                body[27:30], "little") + 1
        if chunk == b"VP8 " and len(body) >= 30:
            return int.from_bytes(body[26:28], "little") & 0x3FFF, int.from_bytes(
                body[28:30], "little") & 0x3FFF
    return None


def _camera_frame_wanted(body):
    """Is this picture a camera frame (a photo) rather than the site around it?"""
    if len(body) < runtime.CAMERA_PICTURE_MIN_BYTES:
        return False
    size = runtime._camera_size(body)
    if size is None:
        return True
    width, height = size
    if width < 320 or height < 200:
        return False
    # A roundshot panorama is very wide on purpose; a site's banner is wide
    # and flat, which the height above already refuses.
    return 0.25 <= width / height <= 8.0


def _camera_download(url):
    """The bytes behind a camera address and their type; (b"", "") when it
    answers with something that cannot be shown."""
    request = Request(url, headers={
        "User-Agent": runtime.CAMERA_PICTURE_AGENT,
        "Accept": "image/avif,image/webp,image/jpeg,image/png,text/html;q=0.9,*/*;q=0.8",
        "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
    })
    with runtime.urlopen(request, timeout=runtime.CAMERA_PICTURE_TIMEOUT) as response:
        header = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        body = response.read(runtime.CAMERA_IMAGE_BYTES + 1)
    if len(body) > runtime.CAMERA_IMAGE_BYTES:
        return b"", ""
    return body, runtime._camera_kind(body, header)


def _camera_page_pictures(page, base):
    """The pictures a webcam page embeds, the most promising first: the frame it
    advertises, then an image that names itself a camera, then the rest."""
    try:
        text = page.decode("utf-8", "replace")
    except (LookupError, UnicodeError):
        return []
    ranked = []
    seen = set()

    def add(value, weight):
        value = (value or "").strip()
        if not value or value[:1] == "#" or value.lower().startswith(
            ("data:", "javascript:", "mailto:")
        ):
            return
        if runtime.CAMERA_DECORATION.search(value):
            return
        try:
            link = runtime._camera_link(runtime.urljoin(base, value))
        except ValueError:
            return
        if link and link not in seen:
            seen.add(link)
            ranked.append((weight, link))

    for meta in re.findall(r"<meta\b[^>]*>", text, re.I):
        if not re.search(
            r"(?:property|name)=[\"'](?:og:image(?::secure_url)?|twitter:image)[\"']",
            meta, re.I,
        ):
            continue
        content = re.search(r"content=[\"']([^\"']+)[\"']", meta, re.I)
        if content:
            add(content.group(1), 4)
    # A page can name the frame it will show without an <img> around it, and
    # viewsurf writes it without a scheme (//filmspv.viewsurf.com/…20261201_1646.jpg).
    for link in re.findall(
        r"(?:https?:)?//[^\"'\s<>]+\.(?:jpe?g|png|webp)(?:\?[^\"'\s<>]*)?", text, re.I
    ):
        add(link, 3 if runtime.CAMERA_PICTURE_WORDS.search(link) else 2)
    for tag in re.findall(r"<(?:img|source|iframe)\b[^>]*>", text, re.I):
        source = re.search(
            r"(?:src|data-src|data-original)=[\"']([^\"']+)[\"']", tag, re.I
        )
        if not source:
            continue
        value = source.group(1)
        add(value, 3 if runtime.CAMERA_PICTURE_WORDS.search(value) else 2)
    # The frame is a photo: a .jpg beats a .png, which is usually the site's
    # own decoration.
    ranked.sort(key=lambda item: (-item[0], 0 if re.search(
        r"\.jpe?g(?=$|\?)", item[1], re.I) else 1))
    return [link for _, link in ranked[:runtime.CAMERA_PICTURE_TRIES]]


def _camera_picture(link):
    """The picture for one address, with the address it really came from.

    The address matters: to know whether the camera has a new frame, the next
    question has to go to the picture itself, not to the page around it.
    """
    try:
        body, kind = runtime._camera_download(link)
    except (URLError, HTTPError, OSError, TimeoutError, ValueError):
        return None
    if not body:
        return None
    if kind:
        return (body, kind, link) if runtime._camera_frame_wanted(body) else None
    if b"<html" not in body[:4096].lower() and b"<img" not in body[:65536].lower():
        return None
    page, base = body, link
    # Two steps are enough: the site's page and the frame it embeds there.
    for _ in range(2):
        next_page = next_base = None
        for picture in runtime._camera_page_pictures(page, base):
            try:
                picture_body, picture_kind = runtime._camera_download(picture)
            except (URLError, HTTPError, OSError, TimeoutError, ValueError):
                continue
            if picture_body and picture_kind and runtime._camera_frame_wanted(picture_body):
                return picture_body, picture_kind, picture
            if picture_body and b"<html" in picture_body[:4096].lower():
                next_page, next_base = picture_body, picture
                break
        if next_page is None:
            return None
        page, base = next_page, next_base
    return None


def camera_picture(url):
    """The live picture behind a camera link, or None when there is none."""
    link = runtime._camera_link(url)
    if not link:
        raise ValueError("Indirizzo della telecamera non valido.")
    now = runtime.time.time()
    with runtime.globe_cache_lock:
        cached = runtime.camera_pictures.get(link)
    if cached:
        age = now - cached[0]
        if cached[1] is not None and age < runtime.CAMERA_PICTURE_FRESH_SECONDS:
            return cached[1]
        if cached[1] is None and age < runtime.CAMERA_PICTURE_BROKEN_SECONDS:
            return None
    picture = runtime._camera_picture(link)
    with runtime.globe_cache_lock:
        runtime.camera_pictures[link] = (time.time(), picture)
        if len(runtime.camera_pictures) > 240:
            oldest = sorted(
                runtime.camera_pictures, key=lambda key: runtime.camera_pictures[key][0]
            )[:120]
            for key in oldest:
                runtime.camera_pictures.pop(key, None)
    return picture[:2] if picture else None


def _camera_revalidate(picture_url, etag, modified):
    """Ask the picture again, and let it answer "not changed" with 304."""
    headers = {
        "User-Agent": runtime.CAMERA_PICTURE_AGENT,
        "Accept": "image/avif,image/webp,image/jpeg,image/png,*/*;q=0.8",
        "Cache-Control": "no-cache",
    }
    if etag:
        headers["If-None-Match"] = etag
    if modified:
        headers["If-Modified-Since"] = modified
    request = Request(picture_url, headers=headers)
    try:
        with runtime.urlopen(request, timeout=runtime.CAMERA_PICTURE_TIMEOUT) as response:
            header = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            body = response.read(runtime.CAMERA_IMAGE_BYTES + 1)
            if len(body) > runtime.CAMERA_IMAGE_BYTES:
                return b"", "", etag, modified, False
            return (
                body,
                runtime._camera_kind(body, header),
                response.headers.get("ETag"),
                response.headers.get("Last-Modified"),
                False,
            )
    except HTTPError as error:
        if error.code == 304:
            return b"", "", etag, modified, True
        raise


def camera_probe(url, force=False):
    """The camera's newest frame and whether it is new.

    Twice a second is enough to feel live, so an answer younger than that is
    reused: a viewer that asks fast must not ask the camera twice for the very
    same frame. The frame is only downloaded when the camera says it changed.
    """
    link = runtime._camera_link(url)
    if not link:
        raise ValueError("Indirizzo della telecamera non valido.")
    now = runtime.time.time()
    with runtime.globe_cache_lock:
        record = runtime.camera_watch.get(link)
    if record and not force:
        # A panorama of a few megabytes cannot be downloaded ten times a second:
        # the bigger the frame, the longer the camera gets before it is asked
        # again, which is also the pace those cameras really update at.
        interval = max(runtime.CAMERA_PROBE_INTERVAL, len(record["body"]) / 300_000)
        if now - record["at"] < interval:
            return record
    if record is None:
        picture = runtime._camera_picture(link)
        if not picture:
            return None
        body, kind, picture_url = picture
        record = {
            "picture_url": picture_url,
            "body": body,
            "kind": kind,
            "digest": hashlib.sha1(body).hexdigest(),
            "etag": None,
            "modified": None,
            "at": now,
            "changed": True,
        }
        with runtime.globe_cache_lock:
            runtime.camera_watch[link] = record
            if len(runtime.camera_watch) > 240:
                oldest = sorted(runtime.camera_watch, key=lambda key: runtime.camera_watch[key]["at"])[:120]
                for key in oldest:
                    runtime.camera_watch.pop(key, None)
        return record
    try:
        body, kind, etag, modified, unchanged = runtime._camera_revalidate(
            record["picture_url"], record["etag"], record["modified"]
        )
    except (URLError, HTTPError, OSError, TimeoutError, ValueError):
        record["at"] = runtime.time.time()
        record["changed"] = False
        return record
    record["at"] = runtime.time.time()
    if unchanged or not body:
        record["changed"] = False
        return record
    digest = hashlib.sha1(body).hexdigest()
    record["changed"] = digest != record["digest"]
    record.update({
        "body": body,
        "kind": kind or record["kind"],
        "digest": digest,
        "etag": etag,
        "modified": modified,
    })
    return record


def camera_is_live_stream(url):
    """Does this camera hand back a video stream (MJPEG) instead of a photo?"""
    link = runtime._camera_link(url)
    if not link:
        raise ValueError("Indirizzo della telecamera non valido.")
    now = runtime.time.time()
    with runtime.globe_cache_lock:
        known = runtime.camera_streams.get(link)
    if known and now - known[0] < runtime.CAMERA_STREAM_SECONDS:
        return known[1]
    live = False
    try:
        request = Request(link, headers={
            "User-Agent": runtime.CAMERA_PICTURE_AGENT,
            "Accept": "multipart/x-mixed-replace,image/jpeg,*/*;q=0.8",
        })
        with runtime.urlopen(request, timeout=runtime.CAMERA_PICTURE_TIMEOUT) as response:
            header = (response.headers.get("Content-Type") or "").lower()
            live = header.startswith("multipart/x-mixed-replace")
    except (URLError, HTTPError, OSError, TimeoutError, ValueError):
        live = False
    with runtime.globe_cache_lock:
        runtime.camera_streams[link] = (time.time(), live)
    return live


def camera_send_image(handler, body, kind, changed=None):
    handler.send_response(200)
    handler.send_header("Content-Type", kind or "image/jpeg")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    if changed is not None:
        handler.send_header("X-Camera-Changed", "1" if changed else "0")
    handler.end_headers()
    handler.wfile.write(body)


def camera_stream(handler, url):
    """Relay a MJPEG camera as it sends it: an <img> then really moves.

    A snapshot camera has no stream to relay, so it gets its newest frame
    instead; the page falls back to asking for new frames as they appear.
    """
    link = runtime._camera_link(url)
    if not link:
        handler._send_json(400, {"error": "Indirizzo della telecamera non valido."})
        return
    request = Request(link, headers={
        "User-Agent": runtime.CAMERA_PICTURE_AGENT,
        "Accept": "multipart/x-mixed-replace,image/jpeg,*/*;q=0.8",
    })
    try:
        upstream = runtime.urlopen(request, timeout=runtime.CAMERA_PICTURE_TIMEOUT)
    except (URLError, HTTPError, OSError, TimeoutError, ValueError):
        record = runtime.camera_probe(link)
        if record is None:
            handler._send_json(502, {
                "error": "Questa telecamera non manda una foto adesso.",
            })
            return
        runtime.camera_send_image(handler, record["body"], record["kind"])
        return
    header = (upstream.headers.get("Content-Type") or "").lower()
    if not header.startswith("multipart/x-mixed-replace"):
        try:
            body = upstream.read(runtime.CAMERA_IMAGE_BYTES + 1)
        finally:
            upstream.close()
        kind = runtime._camera_kind(body, "")
        if not body or not kind:
            handler._send_json(502, {
                "error": "Questa telecamera non manda una foto adesso.",
            })
            return
        runtime.camera_send_image(handler, body, kind)
        return
    handler.send_response(200)
    handler.send_header("Content-Type", header)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Connection", "close")
    handler.end_headers()
    handler.close_connection = True
    deadline = runtime.time.time() + runtime.CAMERA_STREAM_SECONDS
    try:
        while runtime.time.time() < deadline:
            chunk = (
                upstream.read1(65536) if hasattr(upstream, "read1")
                else upstream.read(16384)
            )
            if not chunk:
                break
            handler.wfile.write(chunk)
            handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
        pass
    finally:
        upstream.close()


def _camera_live_known(link):
    """What the last check said about an address: True, False or None (never
    asked, or the answer is too old to trust)."""
    with runtime.globe_cache_lock:
        known = runtime.camera_live.get(link)
    if not known:
        return None
    age = runtime.time.time() - known[0]
    if known[1] and age < runtime.CAMERA_LIVE_GOOD_SECONDS:
        return True
    if not known[1] and age < runtime.CAMERA_LIVE_BROKEN_SECONDS:
        return False
    return None


def _camera_live_remember(link, ok):
    with runtime.globe_cache_lock:
        runtime.camera_live[link] = (time.time(), ok)
        if len(runtime.camera_live) > 4000:
            oldest = sorted(runtime.camera_live, key=lambda key: runtime.camera_live[key][0])[:2000]
            for key in oldest:
                runtime.camera_live.pop(key, None)


def camera_live_links(links):
    """The addresses that really hand back a frame right now.

    A build asks about every camera it found, but only pays for the ones it has
    never checked: the answers are kept, so the layer fills up quickly the more
    it is used. The check stops once it has enough working cameras, so a wide
    box does not turn into a hundred slow timeouts."""
    live = set()
    unknown = []
    for link in links:
        known = runtime._camera_live_known(link)
        if known is True:
            live.add(link)
        elif known is None and link not in unknown:
            unknown.append(link)
    if not unknown or len(live) >= runtime.CAMERA_LIVE_TARGET:
        return live

    queue = iter(unknown)
    deadline = runtime.time.monotonic() + runtime.CAMERA_LIVE_SECONDS
    pool = runtime.ThreadPoolExecutor(max_workers=runtime.CAMERA_LIVE_WORKERS)
    pending = {}

    def ask_next():
        for link in queue:
            pending[pool.submit(runtime.camera_picture, link)] = link
            return True
        return False

    try:
        for _ in range(runtime.CAMERA_LIVE_WORKERS):
            if not ask_next():
                break
        while pending and len(live) < runtime.CAMERA_LIVE_TARGET:
            left = deadline - runtime.time.monotonic()
            if left <= 0:
                break
            done, _ = runtime.wait(
                list(pending), timeout=min(left, 1.0),
                return_when=runtime.FIRST_COMPLETED,
            )
            for future in done:
                link = pending.pop(future)
                try:
                    picture = future.result()
                except Exception:  # noqa: BLE001 - a broken camera is not an error
                    picture = None
                runtime._camera_live_remember(link, picture is not None)
                if picture is not None:
                    live.add(link)
                if len(live) < runtime.CAMERA_LIVE_TARGET:
                    ask_next()
    finally:
        for future in pending:
            future.cancel()
        # The ones still thinking are not worth a wait: the next build asks
        # about them again.
        pool.shutdown(wait=False)
    return live
