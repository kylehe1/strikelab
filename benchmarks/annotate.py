"""Loopback-only point review for an existing ankle packet."""

import argparse
import csv
from datetime import date
import hashlib
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import re
from shutil import copyfileobj
import webbrowser

PACKET = Path("outputs/pose/ankle-review/packet")
PACKETS = {
    "04": (PACKET, 8765),
    "05": (PACKET.parent/"paired-01/05/packet", 8766),
    "09": (PACKET.parent/"paired-01/09/packet", 8767),
}
UI = Path(__file__).with_name("ankles")
HEADER = ("frame pts base crop_x crop_y zoom left_state left_x left_y left_uncertainty_px "
          "right_state right_x right_y right_uncertainty_px quality notes reviewer prior_exposure").split()
OPTIONS = dict(states=["raised", "planted", "transitioning", "unknown"],
               quality=["clear", "partial", "blurred", "occluded", "ambiguous", "unknown"],
               exposure=["none", "written findings", "overlays", "both", "unknown"])


def packet_data(packet):
    template = (packet/"ankles.csv").read_bytes()
    header, *rows = csv.reader(io.StringIO(template.decode("utf-8-sig")))
    if header != HEADER or not rows or len(set(r[0] for r in rows)) != len(rows):
        raise ValueError("Unexpected template")
    digest = hashlib.sha256(template)
    assets = {"/motion.apng": packet/"motion.apng"}
    frames = []
    for row in rows:
        if len(row) != len(header) or not row[0].isascii() or not row[0].isdigit():
            raise ValueError("Invalid frame row")
        name = row[0]
        native = packet/f"{name}.png"
        crop = packet/f"{name}-feet.png"
        assets["/"+native.name] = native
        if crop.is_file():
            assets["/"+crop.name] = crop
        frames.append(dict(frame=name, x=int(row[3]), y=int(row[4]), zoom=int(row[5]),
                           crop=crop.is_file()))
    for file in assets.values():
        if file.is_symlink() or not file.is_file():
            raise ValueError("Invalid packet media")
        with file.open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    config = dict(key=digest.hexdigest(), frames=frames, **OPTIONS)
    return rows, config, assets


def number(value, limit):
    if type(value) not in (float, int) or not 0 <= value <= limit:
        raise ValueError("Invalid native measurement")
    return value


def export(folder, rows, key, data, *, kick="04"):
    reviewer = data["reviewer"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", reviewer):
        raise ValueError("Invalid reviewer ID")
    day = date.fromisoformat(data["day"]).isoformat()
    exposure = data["exposure"]
    if exposure not in OPTIONS["exposure"] or (kick == "04" and reviewer.lower() == "kyle" and exposure != "both"):
        raise ValueError("Check prior exposure")
    if data["key"] != key or len(data["answers"]) != len(rows):
        raise ValueError("Packet mismatch")
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(HEADER)
    for original, answer in zip(rows, data["answers"]):
        row = original[:6]
        if answer["frame"] != original[0] or answer["quality"] not in OPTIONS["quality"]:
            raise ValueError("Incomplete frame")
        notes = []
        for side in ("left", "right"):
            point = answer[side]
            if point["state"] not in OPTIONS["states"]:
                raise ValueError("Missing state")
            row.append(point["state"])
            if point.get("unresolved") is True:
                if any(point.get(k) is not None for k in ("x", "y", "radius")):
                    raise ValueError("Unresolved point has measurements")
                row.extend([""]*3)
                notes.append(side+" unresolvable")
            else:
                row.extend([number(point["x"], 1919), number(point["y"], 1079),
                            number(point["radius"], 1920)])
        note = answer["notes"]
        if not isinstance(note, str):
            raise ValueError("Invalid notes")
        if note:
            notes.append(note)
        writer.writerow(row + [answer["quality"], " | ".join(notes), f"{reviewer} {day}", exposure])
    # Exclusive creation also protects against another window saving at the same time.
    prefix = "ankles" if kick == "04" else f"ankles-{kick}"
    for n in range(1, 10001):
        suffix = "" if n == 1 else f"-{n}"
        target = folder/f"{prefix}-{reviewer}-{day}{suffix}.csv"
        try:
            with target.open("x", encoding="utf-8", newline="") as file:
                file.write(output.getvalue())
            return target
        except FileExistsError:
            continue
    raise ValueError("Export limit reached")


def serve(packet, output, port=8765, *, kick="04"):
    rows, config, assets = packet_data(packet)
    config["kick"] = kick
    if kick != "04":
        config["key"] = kick + "-" + config["key"]
    assets["/review.js"] = UI/"review.js"
    page = (UI/"index.html").read_text(encoding="utf-8")
    page = page.replace("{{kick}}", kick).replace("{{packet}}", escape(json.dumps(config))).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, obj):
            data = json.dumps(obj).encode()
            self.headers_for(status, "application/json", len(data))
            self.wfile.write(data)

        def headers_for(self, status, mime, size):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; "
                             "base-uri 'none'; form-action 'none'; object-src 'none'")
            self.end_headers()

        def allowed(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if not self.allowed():
                return self.send_error(403)
            if self.path == "/":
                self.headers_for(200, "text/html; charset=utf-8", len(page))
                return self.wfile.write(page)
            file = assets.get(self.path)
            if not file:
                return self.send_error(404)
            mime = {".js": "text/javascript",
                    ".png": "image/png", ".apng": "image/apng"}[file.suffix]
            with file.open("rb") as src:
                self.headers_for(200, mime, file.stat().st_size)
                copyfileobj(src, self.wfile)

        def do_POST(self):
            if (not self.allowed() or self.path != "/finish"
                    or self.headers.get("Origin") != "http://"+self.headers["Host"]
                    or self.headers.get_content_type() != "application/json"):
                return self.send_error(403)
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 65536:
                    raise ValueError
                data = json.loads(self.rfile.read(size))
                target = export(output, rows, config["key"], data, kick=kick)
            except (ValueError, KeyError, TypeError, OverflowError):
                return self.reply(400, {"error": "Check the reviewer and complete every frame."})
            except OSError:
                return self.reply(500, {"error": "Cannot write CSV. Check disk space and permissions."})
            self.reply(201, {"path": str(target.resolve())})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kick", choices=PACKETS, default="04")
    kick = parser.parse_args().kick
    packet, port = PACKETS[kick]
    with serve(packet, packet.parent, port, kick=kick) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Ankle review · {url} · Ctrl+C to stop", flush=True)
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
