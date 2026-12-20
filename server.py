"""Loopback-only engineering workbench. No public upload or printer API."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import argparse
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid

from engine import acquire_worker, write_json

HERE = Path(__file__).resolve().parent
ARTIFACTS = {"report.json", "request.json", "view.json", "selected.stl", "oriented.stl", "result.3mf",
             "volume.msh", "fields.npz", "slice-command.json", "slicer.log", "worker.log", "paths.json"}
JOB_ID = re.compile(r"^[a-f0-9]{32}$")
MAX_UPLOAD = 32 * 1024 * 1024
TOKEN = secrets.token_urlsafe(32)
LOCK = threading.Lock()
ACTIVE = None


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def stop_owned(proc):
    if proc.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW, timeout=20)
        else:
            proc.terminate()
        proc.wait(timeout=20)


def dispatch(job):
    global ACTIVE
    with LOCK:
        if ACTIVE is not None:
            raise ValueError("Another job is running; wait or cancel it before starting a new one")
        scratch = job / "tmp"; scratch.mkdir(exist_ok=True)
        env = dict(os.environ, TEMP=str(scratch), TMP=str(scratch), OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2")
        log = (job / "worker.log").open("w", encoding="utf-8")
        try:
            proc = subprocess.Popen([sys.executable, str(HERE / "engine.py"), str(job)], cwd=HERE,
                                    stdout=log, stderr=subprocess.STDOUT, env=env,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            log.close()
            raise
        ACTIVE = (job, proc)
    def finish():
        global ACTIVE
        try:
            proc.wait(timeout=1200)
            with LOCK:
                status = read_json(job / "status.json")
                if status.get("state") in ("queued", "running"):
                    write_json(job / "status.json", {**status, "state": "failed", "error": f"Worker exited before completion ({proc.returncode})"})
        except subprocess.TimeoutExpired:
            with LOCK:
                stop_owned(proc)
                if read_json(job / "status.json").get("state") not in ("cancelled", "interrupted", "complete"):
                    write_json(job / "status.json", {"id": job.name, "state": "failed", "error": "Worker exceeded the 20-minute limit"})
        finally:
            log.close()
            with LOCK:
                if ACTIVE and ACTIVE[0] == job:
                    ACTIVE = None
    threading.Thread(target=finish, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    server_version = "PrintEngineering/0.1"

    def log_message(self, *_):
        pass  # Do not log customer filenames, arbitrary URLs or payloads.

    def reply(self, value, status=200):
        self.send_data(json.dumps(value, allow_nan=False).encode(), "application/json", status)

    def send_data(self, data, mime, status=200, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def trusted(self, token=True, navigation=False):
        authority = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") != authority:
            raise PermissionError("Use the loopback address shown by the launcher")
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + authority:
            raise PermissionError("Cross-origin requests are not allowed")
        if not navigation and self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
            raise PermissionError("Cross-site requests are not allowed")
        if token and not secrets.compare_digest(self.headers.get("X-Engineering-Token", ""), TOKEN):
            raise PermissionError("Reload the dashboard to refresh its session")

    def body(self, limit):
        raw = self.headers.get("Content-Length", "")
        if not raw.isdigit() or not 0 < int(raw) <= limit or self.headers.get("Transfer-Encoding"):
            raise ValueError("Missing or oversized request body")
        self.connection.settimeout(30)
        data = self.rfile.read(int(raw))
        if len(data) != int(raw):
            raise ValueError("Incomplete upload")
        return data

    def job_path(self, value):
        if not JOB_ID.fullmatch(value):
            raise ValueError("Invalid job ID")
        path = self.server.storage / value
        if not path.is_dir():
            raise FileNotFoundError("Job not found")
        return path

    def do_GET(self):
        try:
            route = urlsplit(self.path).path
            self.trusted(token=route.startswith("/api/") and route != "/api/session",
                         navigation=route == "/" and self.headers.get("Sec-Fetch-Mode") == "navigate")
            if route == "/api/session":
                return self.reply({"token": TOKEN, "version": "0.1.0"})
            if route == "/api/jobs":
                jobs = sorted(self.server.storage.glob("*/status.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:100]
                items=[]
                for path in jobs:
                    request=read_json(path.parent / "request.json")
                    items.append({**read_json(path), "studyLabel":str(request.get("studyLabel",request.get("action","Model")))[:100]})
                return self.reply(items)
            pieces = route.strip("/").split("/")
            if len(pieces) == 4 and pieces[:2] == ["api", "jobs"]:
                job = self.job_path(pieces[2]); artifact = pieces[3]
                if artifact == "status.json":
                    return self.reply(read_json(job / artifact))
                if artifact not in ARTIFACTS:
                    raise FileNotFoundError("Artifact unavailable")
                path = job / artifact
                mime = "application/json" if path.suffix == ".json" else "application/octet-stream"
                return self.send_data(path.read_bytes(), mime, filename=artifact if mime != "application/json" else None)
            static = {"/": "index.html", "/app.js": "app.js", "/styles.css": "styles.css",
                      "/region-selection.mjs": "region-selection.mjs"}
            if route not in static:
                raise FileNotFoundError("Not found")
            path = HERE / "web" / static[route]
            mime = "text/javascript" if path.suffix in (".js", ".mjs") else mimetypes.guess_type(path)[0] or "text/plain"
            return self.send_data(path.read_bytes(), mime)
        except Exception as exc:
            self.failure(exc)

    def do_POST(self):
        try:
            self.trusted()
            parsed = urlsplit(self.path); query = parse_qs(parsed.query)
            if parsed.path == "/api/shutdown":
                self.reply({"state":"stopping"})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if parsed.path == "/api/cancel":
                with LOCK:
                    active = ACTIVE
                    if active:
                        job, proc = active
                        stop_owned(proc)
                        write_json(job / "status.json", {"id": job.name, "state": "cancelled", "completedAt": time.time()})
                return self.reply({"cancelled": bool(active)})
            if shutil.disk_usage(self.server.storage).free < 1024**3:
                raise ValueError("Less than 1 GiB free; free space before starting a job")
            with LOCK:
                if ACTIVE is not None:
                    raise ValueError("Another job is running")
            if parsed.path == "/api/upload":
                fmt = query.get("format", [""])[0]; unit = query.get("unit", ["mm"])[0]
                if fmt not in ("stl", "obj") or unit not in ("mm", "cm", "inch"):
                    raise ValueError("Use STL or OBJ and explicit units")
                content = self.body(MAX_UPLOAD)
                request = {"action": "inspect", "format": fmt, "unit": unit, "component": 0}
            elif parsed.path == "/api/run":
                request = json.loads(self.body(32768))
                if not isinstance(request, dict) or request.get("action") not in ("inspect", "analyze", "nonplanar"):
                    raise ValueError("Unknown job action")
                source_job = self.job_path(request.pop("sourceJob", ""))
                source_request = read_json(source_job / "request.json")
                fmt = source_request["format"]
                request.update(format=fmt, unit=source_request.get("unit", "mm"))
                content = (source_job / ("source." + fmt)).read_bytes()
            else:
                raise FileNotFoundError("Not found")
            job = self.server.storage / uuid.uuid4().hex; job.mkdir()
            (job / ("source." + fmt)).write_bytes(content)
            write_json(job / "request.json", request)
            write_json(job / "status.json", {"id": job.name, "state": "queued", "createdAt": time.time(), "action": request["action"]})
            try:
                dispatch(job)
            except Exception:
                write_json(job / "status.json", {"id": job.name, "state": "failed", "error": "Worker could not start; retry from this source"})
                raise
            self.reply({"id": job.name}, 202)
        except Exception as exc:
            self.failure(exc)

    def failure(self, exc):
        code = 403 if isinstance(exc, PermissionError) else 404 if isinstance(exc, FileNotFoundError) else 400 if isinstance(exc, (ValueError, KeyError)) else 500
        message = str(exc)[:300] if code != 500 else "Local operation failed; check available disk space and worker logs"
        try:
            self.reply({"error": message}, code)
        except (BrokenPipeError, ConnectionResetError):
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=3851)
    parser.add_argument("--storage", type=Path, default=Path("jobs"))
    args = parser.parse_args()
    args.storage.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.storage = args.storage.resolve()
    try:
        startup_lock = acquire_worker(server.storage)
    except ValueError:
        startup_lock = None  # A CLI worker may legitimately still own a job.
    if startup_lock:
        for status_file in server.storage.glob("*/status.json"):
            status = read_json(status_file)
            if status.get("state") in ("running", "queued"):
                write_json(status_file, {**status, "state": "interrupted", "error": "Previous server stopped; rerun from retained source"})
        startup_lock.close()
    print(f"Print Engineering Lab: http://127.0.0.1:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        with LOCK:
            if ACTIVE:
                job, proc = ACTIVE; stop_owned(proc)
                write_json(job / "status.json", {"id": job.name, "state": "interrupted", "error": "Server stopped"})
