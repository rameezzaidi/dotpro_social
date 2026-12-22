"""Video handling: duration, poster image and conversion of non-web formats to MP4 with ffmpeg.
Works without ffmpeg too: browser-friendly files (mp4, webm, ogv) just play, other formats become download cards."""
import os
import shutil
import subprocess
import threading

from django.conf import settings
from django.core.files import File
from django.db import close_old_connections, transaction

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def available():
    return bool(FFMPEG)


def probe(path):
    """(duration seconds, width, height) or (0, 0, 0)."""
    if not FFPROBE:
        return 0.0, 0, 0
    try:
        out = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "default=nw=1", path],
                             capture_output=True, text=True, timeout=30).stdout
        kv = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        return float(kv.get("duration", 0) or 0), int(kv.get("width", 0) or 0), int(kv.get("height", 0) or 0)
    except Exception:
        return 0.0, 0, 0


def _poster(src, dst):
    try:
        for ss in ("0.8", "0"):
            subprocess.run([FFMPEG, "-y", "-ss", ss, "-i", src, "-frames:v", "1", "-vf", "scale='min(720,iw)':-2", "-q:v", "4", dst], capture_output=True, timeout=60)
            if os.path.exists(dst) and os.path.getsize(dst) > 0:
                return True
    except Exception:
        pass
    return False


def _transcode(src, dst):
    try:
        r = subprocess.run([FFMPEG, "-y", "-i", src, "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
                            "-vf", "scale='min(1280,iw)':-2", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", dst], capture_output=True, timeout=1800)
        return r.returncode == 0 and os.path.exists(dst) and os.path.getsize(dst) > 0
    except Exception:
        return False


def process(media_id):
    """Fill duration and poster; convert non-web video to MP4. Safe to run in a thread."""
    from .media import WEB_VIDEO
    from .models import PostMedia

    close_old_connections()
    try:
        m = PostMedia.objects.get(pk=media_id)
    except PostMedia.DoesNotExist:
        return
    try:
        path = m.file.path
        if m.ext not in WEB_VIDEO:
            out = os.path.splitext(path)[0] + "_web.mp4"
            if _transcode(path, out):
                old = m.file.name
                with open(out, "rb") as fh:
                    m.file.save(os.path.splitext(os.path.basename(old))[0] + ".mp4", File(fh), save=False)
                m.ext, m.name = "mp4", os.path.splitext(m.name)[0][:130] + ".mp4"
                try:
                    os.remove(path)
                except OSError:
                    pass
                os.remove(out)
                path = m.file.path
                m.size = os.path.getsize(path)
            else:
                m.status = "failed"
        dur, _w, _h = probe(path)
        m.duration = dur
        pst = os.path.splitext(path)[0] + "_poster.jpg"
        if _poster(path, pst):
            with open(pst, "rb") as fh:
                m.poster.save(os.path.basename(pst), File(fh), save=False)
            os.remove(pst)
        if m.status == "processing":
            m.status = "ready"
        m.save()
    except Exception:
        PostMedia.objects.filter(pk=media_id).update(status="failed" if m.ext not in WEB_VIDEO else "ready")
    finally:
        close_old_connections()


def schedule(m):
    """Called right after upload. Without ffmpeg nothing happens (file stays as uploaded)."""
    from .media import WEB_VIDEO

    if not FFMPEG:
        if m.ext not in WEB_VIDEO:
            type(m).objects.filter(pk=m.pk).update(status="failed")
            m.status = "failed"
        return
    if m.ext not in WEB_VIDEO:
        type(m).objects.filter(pk=m.pk).update(status="processing")
        m.status = "processing"
    if getattr(settings, "VIDEO_PROCESS_ASYNC", True):
        transaction.on_commit(lambda: threading.Thread(target=process, args=(m.pk,), daemon=True).start())
    else:
        process(m.pk)
