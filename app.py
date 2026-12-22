"""YT Sťahovač – sťahovanie videa a zvuku z YouTube, lokálne alebo na serveri."""
import base64
import hmac
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlparse

import yt_dlp
from yt_dlp.utils import DownloadCancelled

PORT = int(os.environ.get("YT_PORT") or os.environ.get("PORT") or "8765")
# Online režim: appka je na serveri a súbor posiela do prehliadača
ONLINE = os.environ.get("YT_ONLINE") == "1"
PASSWORD = os.environ.get("YT_PASSWORD", "")  # nepovinné, bez neho je appka verejná
KEEP_SECONDS = 3600  # ako dlho ostane hotový súbor na serveri
MAX_RUNNING = 2
OUT_DIR = Path(os.environ.get("YT_DIR") or Path.home() / "Downloads" / "YT Stahovac")
HERE = Path(__file__).resolve().parent
INDEX = HERE / "index.html"

ALLOWED_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com",
                 "music.youtube.com", "youtu.be"}
VIDEO_FORMATS = {"mp4", "mkv", "webm"}
AUDIO_FORMATS = {"mp3", "m4a", "opus", "flac", "wav"}
MP3_BITRATES = {"320", "256", "192", "128"}

# Program pre Windows nemá okno konzoly, preto sa vypne po zatvorení stránky
AUTO_EXIT = getattr(sys, "frozen", False) and sys.platform == "win32"
STATIC = {p.name: p for p in (HERE / "static").glob("*.woff2")}

JOBS = {}
TABS = set()
SERVER = None
JOBS_LOCK = threading.Lock()


class UserError(Exception):
    """Chyba, ktorej text sa má ukázať používateľovi."""


def find_ffmpeg():
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return None  # yt-dlp si ho nájde sám
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def base_options():
    opts = {"quiet": True, "no_warnings": True, "noprogress": True,
            "noplaylist": True, "color": "never"}
    if ffmpeg := find_ffmpeg():
        opts["ffmpeg_location"] = ffmpeg
    # YouTube vyžaduje JavaScript runtime; Deno sa inštaluje cez requirements.txt
    try:
        if getattr(sys, "frozen", False):  # hotový program má Deno pribalené
            path = str(HERE / ("deno.exe" if sys.platform == "win32" else "deno"))
        else:
            import deno
            path = deno.find_deno_bin()
        opts["js_runtimes"] = {"deno": {"path": path}}
    except Exception:
        pass
    return opts


def check_url(url):
    url = str(url or "").strip()
    if url and "://" not in url:
        url = "https://" + url
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or parts.hostname not in ALLOWED_HOSTS:
        raise UserError("Toto nevyzerá ako odkaz na YouTube video.")
    return url


def friendly_error(exc):
    text = re.sub(r"^ERROR:\s*", "", str(exc))
    low = text.lower()
    if "not a bot" in low:
        hint = "YouTube si žiada overenie, že nie si robot. Skús to neskôr alebo z inej siete."
    elif "private video" in low:
        hint = "Video je súkromné."
    elif "confirm your age" in low:
        hint = "Video má vekové obmedzenie a vyžaduje prihlásenie."
    elif "video unavailable" in low:
        hint = "Video nie je dostupné."
    elif "requested format is not available" in low:
        hint = "Tento formát video neponúka. Vyber iný."
    elif "http error 403" in low:
        hint = "YouTube sťahovanie odmietol. Reštartuj appku, pri štarte sa aktualizuje."
    elif "getaddrinfo" in low or "name resolution" in low:
        hint = "Nedá sa pripojiť na internet."
    else:
        hint = "Nepodarilo sa to."
    return f"{hint} ({text[:300]})"


def resolution(fmt):
    """Kratšia strana, aby aj zvislé Shorts mali správne označenie (1080p)."""
    sides = [s for s in (fmt.get("width"), fmt.get("height")) if s]
    return min(sides) if sides else None


def get_info(url):
    with yt_dlp.YoutubeDL(base_options()) as ydl:
        info = ydl.extract_info(check_url(url), download=False)
    if info.get("_type") == "playlist":
        raise UserError("Toto je playlist alebo kanál. Vlož odkaz na jedno video.")
    if info.get("is_live") or info.get("live_status") == "is_upcoming":
        raise UserError("Živé vysielanie sa dá stiahnuť až po skončení.")
    found = {}
    for f in info.get("formats") or []:
        res = resolution(f)
        if res and f.get("vcodec") != "none":
            found[res] = max(found.get(res, 0), f.get("fps") or 0)
    return {
        "title": info.get("title"), "author": info.get("uploader"),
        "duration": info.get("duration"), "thumbnail": info.get("thumbnail"),
        "resolutions": [{"value": r, "fps": round(found[r])}
                        for r in sorted(found, reverse=True)],
    }


def build_options(req):
    """Preloží voľby z formulára na nastavenia yt-dlp."""
    kind, fmt = req.get("kind"), req.get("format")
    if kind == "video" and fmt in VIDEO_FORMATS:
        try:
            res = int(req.get("resolution"))
        except (TypeError, ValueError):
            raise UserError("Vyber rozlíšenie.") from None
        opts = {"format_sort": [f"res:{res}", "fps"], "postprocessors": []}
        if fmt == "webm":
            opts["format"] = "bv*[ext=webm]+ba[ext=webm]/b[ext=webm]"
            opts["merge_output_format"] = "webm"
        else:
            opts["format"] = "bv*+ba/b"
            opts["merge_output_format"] = fmt
            opts["postprocessors"].append(
                {"key": "FFmpegVideoRemuxer", "preferedformat": fmt})
            if fmt == "mp4":  # H.264 + AAC prehrá takmer každé zariadenie
                opts["format_sort"] += ["vcodec:h264", "acodec:aac"]
        tag = f"{res}p"
    elif kind == "audio" and fmt in AUDIO_FORMATS:
        source = {"m4a": "ba[ext=m4a]/", "opus": "ba[acodec=opus]/"}.get(fmt, "")
        extract = {"key": "FFmpegExtractAudio", "preferredcodec": fmt}
        tag = "audio"
        if fmt == "mp3":
            rate = str(req.get("bitrate"))
            if rate not in MP3_BITRATES:
                raise UserError("Vyber kvalitu MP3.")
            extract["preferredquality"] = rate
            tag = f"{rate}kbps"
        opts = {"format": source + "ba/b", "postprocessors": [extract]}
    else:
        raise UserError("Neplatný formát.")
    opts["postprocessors"].append({"key": "FFmpegMetadata"})
    opts["outtmpl"] = f"%(title).150B [%(id)s] [{tag}].%(ext)s"
    opts["windowsfilenames"] = True
    return opts


def run_job(job, url, options):
    def check_cancel():
        if job["cancel"]:
            raise DownloadCancelled()

    def on_progress(d):
        check_cancel()
        if d["status"] != "downloading":
            return
        info = d.get("info_dict") or {}
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        percent = None
        if total:
            percent = min(100, 100 * d.get("downloaded_bytes", 0) / total)
        elif d.get("fragment_count"):
            percent = 100 * d.get("fragment_index", 0) / d["fragment_count"]
        job.update(stage="Sťahujem zvuk" if info.get("vcodec") == "none" else "Sťahujem video",
                   percent=percent, speed=d.get("speed"), eta=d.get("eta"))

    def on_postprocess(d):
        check_cancel()
        if d["status"] == "started":
            job.update(stage="Spracúvam súbor", percent=None, speed=None, eta=None)

    # Rozpracované súbory idú do dočasného priečinka, po zrušení nič nezostane
    out_dir = OUT_DIR / job["id"] if ONLINE else OUT_DIR
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="ytstahovac-", ignore_cleanup_errors=True) as tmp:
            opts = base_options() | options | {
                "paths": {"home": str(out_dir), "temp": tmp},
                "progress_hooks": [on_progress],
                "postprocessor_hooks": [on_postprocess],
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
        path = Path(info["requested_downloads"][0]["filepath"])
        job.update(status="done", file=path.name, size=path.stat().st_size,
                   resolution=resolution(info) if options.get("format_sort") else None)
    except DownloadCancelled:
        job.update(status="cancelled")
    except Exception as exc:
        job.update(status="error", error=friendly_error(exc))
    if ONLINE:
        if job["status"] != "done":
            shutil.rmtree(out_dir, ignore_errors=True)
        timer = threading.Timer(KEEP_SECONDS, forget_job, (job["id"],))
        timer.daemon = True
        timer.start()


def forget_job(job_id):
    JOBS.pop(job_id, None)
    shutil.rmtree(OUT_DIR / job_id, ignore_errors=True)


def start_job(req):
    url, options = check_url(req.get("url")), build_options(req)
    job = {"id": uuid.uuid4().hex, "status": "running", "stage": "Pripravujem",
           "percent": None, "speed": None, "eta": None, "cancel": False, "online": ONLINE}
    with JOBS_LOCK:
        running = sum(j["status"] == "running" for j in JOBS.values())
        if ONLINE and running >= MAX_RUNNING:
            raise UserError("Server práve sťahuje iné súbory. Počkaj, kým skončia.")
        JOBS[job["id"]] = job
    threading.Thread(target=run_job, args=(job, url, options), daemon=True).start()
    return job


def cancel_job(req):
    job = JOBS.get(req.get("id"))
    if not job:
        raise UserError("Sťahovanie sa nenašlo.")
    job["cancel"] = True
    return {"ok": True}


def open_folder(_req):
    if ONLINE:
        raise UserError("Priečinok sa dá otvoriť len v počítači.")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(OUT_DIR)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(OUT_DIR)])
    return {"ok": True}


def hello(req):
    TABS.add(str(req.get("tab")))
    return {"online": ONLINE}


def bye(req):
    TABS.discard(str(req.get("tab")))
    if AUTO_EXIT and not TABS:
        threading.Thread(target=exit_when_unused, daemon=True).start()
    return {"ok": True}


def exit_when_unused():
    """Počká na prípadné obnovenie stránky a na dokončenie sťahovania."""
    time.sleep(10)
    while any(j["status"] == "running" for j in JOBS.values()):
        time.sleep(1)
    if not TABS:
        stop_server()


def stop_server():
    for job in JOBS.values():
        job["cancel"] = True
    if SERVER:
        SERVER.shutdown()


def quit_app(_req):
    if ONLINE:
        raise UserError("Online verzia sa odtiaľto nedá vypnúť.")
    threading.Timer(0.5, stop_server).start()
    return {"ok": True}


ROUTES = {"/api/hello": hello, "/api/bye": bye, "/api/quit": quit_app,
          "/api/info": lambda req: get_info(req.get("url")),
          "/api/download": start_job, "/api/cancel": cancel_job,
          "/api/open": open_folder}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, ctype="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype if ctype.startswith("font/") else ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        """Overí prístup; pri odmietnutí rovno odošle odpoveď."""
        host, origin = self.headers.get("Host"), self.headers.get("Origin")
        if ONLINE:
            # Volania z cudzích webstránok odmietame, aby appku neovládali za používateľa
            if origin is not None and urlparse(origin).netloc != host:
                self.reply(403, {"error": "Zakázané"})
                return False
            return not PASSWORD or self.password_ok()
        hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
        if host in hosts and (origin is None or origin in {"http://" + h for h in hosts}):
            return True
        self.reply(403, {"error": "Zakázané"})
        return False

    def password_ok(self):
        scheme, _, value = (self.headers.get("Authorization") or "").partition(" ")
        if scheme.lower() == "basic":
            try:
                given = base64.b64decode(value).partition(b":")[2]
            except ValueError:
                given = b""
            if hmac.compare_digest(given, PASSWORD.encode()):
                return True
            time.sleep(1)  # spomalí hádanie hesla
        body = "Zadaj heslo.".encode()
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="YT Stahovac", charset="UTF-8"')
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return False

    def send_file(self, job_id):
        job = JOBS.get(job_id)
        path = OUT_DIR / job_id / job["file"] if job and job["status"] == "done" else None
        if not ONLINE or not path or not path.is_file():
            return self.reply(404, {"error": "Súbor už na serveri nie je."})
        with path.open("rb") as f:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(path.stat().st_size))
            self.send_header("Content-Disposition",
                             "attachment; filename*=UTF-8''" + quote(path.name, safe=""))
            self.end_headers()
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, {"app": "yt-stahovac"})
        if not self.allowed():
            return
        if self.path.startswith("/api/files/"):
            return self.send_file(self.path.removeprefix("/api/files/"))
        if font := STATIC.get(self.path.removeprefix("/static/")):
            return self.reply(200, font.read_bytes(), "font/woff2")
        if self.path == "/":
            return self.reply(200, INDEX.read_bytes(), "text/html")
        job = JOBS.get(self.path.removeprefix("/api/jobs/"))
        if job:
            return self.reply(200, job)
        self.reply(404, {"error": "Nenájdené"})

    def do_POST(self):
        if not self.allowed():
            return
        if self.headers.get("Content-Type") != "application/json":
            return self.reply(403, {"error": "Zakázané"})
        route = ROUTES.get(self.path)
        if not route:
            return self.reply(404, {"error": "Nenájdené"})
        try:
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            self.reply(200, route(req))
        except UserError as exc:
            self.reply(400, {"error": str(exc)})
        except Exception as exc:
            self.reply(500, {"error": friendly_error(exc)})


def main():
    global OUT_DIR, PORT, SERVER
    if ONLINE:
        OUT_DIR = Path(tempfile.mkdtemp(prefix="ytstahovac-online-"))
        print(f"YT Sťahovač beží online na porte {PORT}", flush=True)
        ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
    for PORT in range(PORT, PORT + 10):
        address = f"http://127.0.0.1:{PORT}"
        if already_running(address):  # druhé spustenie len otvorí bežiacu appku
            print(f"Appka už beží na {address}")
            return open_browser(address)
        try:
            SERVER = LocalServer(("127.0.0.1", PORT), Handler)
            break
        except OSError:
            continue
    else:
        sys.exit("Nenašiel sa voľný port. Reštartuj počítač a skús to znova.")
    print(f"YT Sťahovač beží na {address}\nSúbory sa ukladajú do: {OUT_DIR}\n"
          "Appku ukončíš tlačidlom Ukončiť na stránke alebo Ctrl+C.", flush=True)
    open_browser(address)
    try:
        SERVER.serve_forever()
    except KeyboardInterrupt:
        pass
    deadline = time.time() + 5  # zrušené sťahovania po sebe ešte upracú
    while time.time() < deadline and any(j["status"] == "running" for j in JOBS.values()):
        time.sleep(0.1)


class LocalServer(ThreadingHTTPServer):
    # Na Windowse by inak dva programy mohli zdieľať ten istý port
    allow_reuse_address = sys.platform != "win32"


def already_running(address):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(address + "/health", timeout=1) as res:
            return json.load(res).get("app") == "yt-stahovac"
    except (OSError, ValueError, AttributeError):
        return False


def open_browser(address):
    if not os.environ.get("YT_NO_BROWSER"):
        webbrowser.open(address)


if __name__ == "__main__":
    if AUTO_EXIT or sys.stdout is None:  # bez konzoly nie je kam vypisovať
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    else:  # konzola nemusí poznať slovenské znaky
        sys.stdout.reconfigure(errors="replace")
    main()
