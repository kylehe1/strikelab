"""Download the leg-tracking files once, and check that they are the expected ones."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryFile
from urllib.request import urlopen
import zipfile

from .replay import RTM

ROOT = Path(__file__).resolve().parents[2]


def digest(file):
    return hashlib.file_digest(file, "sha256").hexdigest()


def ready(entry, path):
    if not path.is_file():
        return False
    with path.open("rb") as file:
        return digest(file) == entry["sha256"]


def fetch(manifest=RTM/"models.json", root=ROOT):
    for entry in json.loads(manifest.read_text()).values():
        path = root/entry["file"]
        if ready(entry, path):
            continue
        size = entry["archive"]["bytes"]
        print(f"Downloading a leg-tracking file ({size/1e6:.0f} MB)", flush=True)
        with TemporaryFile() as archive:
            with urlopen(entry["url"], timeout=60) as reply:
                while data := reply.read(2**20):
                    archive.write(data)
            archive.seek(0)
            if digest(archive) != entry["archive"]["sha256"]:
                raise SystemExit("The download was incomplete or changed. Try again.")
            path.parent.mkdir(parents=True, exist_ok=True)
            draft = path.with_suffix(".part")
            with zipfile.ZipFile(archive) as files:
                draft.write_bytes(files.read(entry["entry"]))
        if not ready(entry, draft):
            draft.unlink()
            raise SystemExit("The downloaded file is not the expected one, so it was not kept.")
        draft.replace(path)


if __name__ == "__main__":
    try:
        fetch()
    except OSError as exc:
        raise SystemExit(f"Could not download the leg-tracking files. {exc}")
