"""Independent CIMC ZIP extraction API for an interactive Windows session."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import shutil
import subprocess
from threading import BoundedSemaphore
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parent
MAX_UPLOAD = 500 * 1024**2
MAX_EXPANDED = 8 * 1024**3
CHUNK = 1024**2
ACTIVE = {"queued", "extracting", "converting"}
CAD_SUFFIXES = {".slddrw", ".sldasm", ".sldprt"}
RULE_FILES = {
    "000A22G1G": "general_assembly_rules.json",
    "000A22G1E": "door_end_rules.json",
    "000A22G1S": "side_wall_rules.json",
    "000A22G1F": "front_end_rules.json",
    "000A22G1B": "bottom_frame_rules.json",
    "000A22G1R": "roof_panel_rules.json",
}
JOB_PATH = re.compile(r"/api/v1/jobs/([0-9a-f]{32})(/bundle)?")


def save_status(folder, job):
    target = folder / "job.json"
    temporary = folder / "job.tmp"
    temporary.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    temporary.replace(target)


def cad_path(entry):
    name = entry.filename
    if not entry.flag_bits & 0x800:
        # Some Pack and Go archives use UTF-8 names without setting the ZIP flag.
        try:
            name = name.encode("cp437").decode("utf-8")
        except UnicodeError:
            pass
    return PureWindowsPath(name)


def unpack_cad(source, destination):
    drawings = []
    names = set()
    with ZipFile(source) as archive:
        entries = archive.infolist()
        if len(entries) > 20000 or sum(item.file_size for item in entries) > MAX_EXPANDED:
            raise ValueError("ZIP exceeds the unpacking limits")
        for entry in entries:
            name = cad_path(entry)
            if entry.is_dir() or "__MACOSX" in name.parts or name.name.startswith("._"):
                continue
            if name.suffix.lower() not in CAD_SUFFIXES:
                continue
            if name.anchor or any(
                part in {".", ".."} or part.endswith((".", " "))
                or PureWindowsPath(part).is_reserved()
                or re.search(r'[<>:"|?*\x00-\x1f]', part)
                for part in name.parts
            ):
                raise ValueError(f"Unsafe ZIP path: {entry.filename}")
            folded = str(name).casefold()
            if folded in names:
                raise ValueError(f"Duplicate CAD path: {entry.filename}")
            names.add(folded)
            target = destination.joinpath(*name.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as reader, target.open("xb") as writer:
                shutil.copyfileobj(reader, writer, CHUNK)
            if name.suffix.lower() == ".slddrw":
                drawings.append(target)
    if not drawings:
        raise ValueError("ZIP contains no SolidWorks drawings (.SLDDRW)")
    return sorted(drawings)


def extract_drawing(drawing, output, log):
    rules = RULE_FILES.get(drawing.name.split("_", 1)[0].upper())
    command = [
        "powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", str(ROOT / "Run-SolidWorksExtraction.ps1"),
        "-DrawingPath", str(drawing), "-OutputDirectory", str(output),
    ]
    if rules:
        command.extend(["-RulesPath", str(ROOT / "rules" / rules)])
    with log.open("wb") as stream:
        result = subprocess.run(command, cwd=drawing.parent, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        with log.open("rb") as stream:
            stream.seek(-min(log.stat().st_size, 2048), os.SEEK_END)
            tail = stream.read()
        detail = tail.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"SolidWorks extraction exited with code {result.returncode}. {detail}".strip())
    api, spatial, pdf = (
        output / (drawing.stem + suffix) for suffix in ("_api.json", "_spatial.json", "_api.pdf")
    )
    data = json.loads(api.read_text(encoding="utf-8-sig"))
    spatial_data = json.loads(spatial.read_text(encoding="utf-8-sig"))
    source_hash = data.get("sourceSha256")
    if not source_hash or spatial_data.get("sourceSha256") != source_hash:
        raise ValueError("The API and spatial outputs do not share a drawing hash")
    with pdf.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise ValueError("SolidWorks output is not a PDF")
        stream.seek(0)
        data["pdfExport"]["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    api.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return api, spatial, pdf


def process_job(folder, job):
    source = folder / "source"
    try:
        job["status"] = "extracting"
        save_status(folder, job)
        drawings = unpack_cad(folder / "input.zip", source)
        job["files"] = [
            {"drawing": drawing.relative_to(source).as_posix(), "status": "queued"}
            for drawing in drawings
        ]
        job.update(status="converting", total=len(drawings))
        outputs = []
        for index, (drawing, item) in enumerate(zip(drawings, job["files"]), 1):
            item["status"] = "converting"
            item["log"] = f"{index}.log"
            save_status(folder, job)
            relative = drawing.relative_to(source).with_suffix("")
            try:
                files = extract_drawing(drawing, folder / "results" / relative, folder / item["log"])
                item["outputs"] = [(relative / file.name).as_posix() for file in files]
                outputs.extend(zip(files, item["outputs"]))
                item["status"] = "ready"
            except (OSError, ValueError, RuntimeError, KeyError) as error:
                item.update(status="failed", error=str(error))
            job["processed"] = index
            save_status(folder, job)
        ready = sum(item["status"] == "ready" for item in job["files"])
        if not ready:
            job.update(status="failed", error="No drawing produced a complete extraction")
            return
        job["status"] = "completed" if ready == job["total"] else "partial"
        with ZipFile(folder / "bundle.tmp", "w", compression=ZIP_DEFLATED, compresslevel=3) as archive:
            archive.writestr("manifest.json", json.dumps(job, ensure_ascii=False, indent=2))
            for file, name in outputs:
                archive.write(file, name)
        (folder / "bundle.tmp").replace(folder / "bundle.zip")
    except (OSError, BadZipFile, ValueError, RuntimeError) as error:
        job.update(status="failed", error=str(error))
    finally:
        save_status(folder, job)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(120)
        super().setup()

    def respond(self, status, data):
        payload = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        if urlsplit(self.path).path != "/api/v1/jobs":
            self.respond(404, {"error": "Route not found"})
            return
        if self.headers.get_content_type() != "application/zip":
            self.respond(415, {"error": "Use application/zip"})
            return
        length = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,9}", length) or not 0 < int(length) <= MAX_UPLOAD:
            self.respond(413, {"error": "Content-Length must be between 1 byte and 500 MiB"})
            return
        if not self.server.slots.acquire(blocking=False):
            self.respond(503, {"error": "Extraction queue is full"})
            return
        job_id = secrets.token_hex(16)
        folder = self.server.data / job_id
        path = f"/api/v1/jobs/{job_id}"
        job = {"id": job_id, "status": "queued", "statusUrl": path,
               "downloadUrl": path + "/bundle", "processed": 0, "total": 0, "files": []}
        try:
            folder.mkdir()
            with (folder / "input.zip").open("wb") as stream:
                remaining = int(length)
                while remaining:
                    chunk = self.rfile.read(min(CHUNK, remaining))
                    if not chunk:
                        raise EOFError("Upload ended before Content-Length")
                    stream.write(chunk)
                    remaining -= len(chunk)
            save_status(folder, job)
        except (OSError, EOFError):
            (folder / "input.zip").unlink(missing_ok=True)
            self.server.slots.release()
            self.respond(400, {"error": "Could not receive the complete upload"})
            return
        slots = self.server.slots
        task = self.server.worker.submit(process_job, folder, job)
        task.add_done_callback(lambda _: slots.release())
        self.respond(202, {"id": job_id, "status": "queued", "statusUrl": path})

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/v1/health":
            self.respond(200, {"status": "ok", "service": "cimc-cad"})
            return
        match = JOB_PATH.fullmatch(path)
        if not match:
            self.respond(404, {"error": "Route not found"})
            return
        folder = self.server.data / match[1]
        try:
            job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.respond(404, {"error": "Job not found"})
            return
        if not match[2]:
            self.respond(200, job)
            return
        if job["status"] not in {"completed", "partial"}:
            self.respond(409, {"error": "Bundle is unavailable", "status": job["status"]})
            return
        with (folder / "bundle.zip").open("rb") as stream:
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(os.fstat(stream.fileno()).st_size))
            self.send_header("Content-Disposition", f'attachment; filename="cimc-{match[1]}.zip"')
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            shutil.copyfileobj(stream, self.wfile, CHUNK)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8767, type=int)
    parser.add_argument("--data-dir", default=ROOT / "output" / "jobs", type=Path)
    args = parser.parse_args()
    data = args.data_dir.resolve()
    data.mkdir(parents=True, exist_ok=True)
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        server.data = data
        server.slots = BoundedSemaphore(4)
        for status in data.glob("*/job.json"):
            job = json.loads(status.read_text(encoding="utf-8"))
            if job["status"] in ACTIVE:
                job.update(status="failed", error="Service restarted during extraction")
                save_status(status.parent, job)
        with ThreadPoolExecutor(max_workers=1) as worker:
            server.worker = worker
            print(f"CIMC CAD API listening on {args.host}:{args.port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
