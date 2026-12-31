from hashlib import sha256
import json
import zipfile

import pytest

from strikelab import models


def test_fetch_keeps_only_the_expected_file(tmp_path, capsys):
    archive = tmp_path/"pose.zip"
    with zipfile.ZipFile(archive, "w") as files:
        files.writestr("a/end2end.onnx", b"model")
    data = archive.read_bytes()
    entry = dict(url=archive.as_uri(), entry="a/end2end.onnx", file="models/pose.onnx",
                 sha256=sha256(b"model").hexdigest(),
                 archive=dict(bytes=len(data), sha256=sha256(data).hexdigest()))
    manifest = tmp_path/"models.json"

    def fetch(**changes):
        manifest.write_text(json.dumps(dict(pose=entry | changes)))
        models.fetch(manifest, tmp_path)

    target = tmp_path/"models/pose.onnx"
    for wrong in (dict(sha256="0"*64), dict(archive=dict(bytes=1, sha256="0"*64))):
        with pytest.raises(SystemExit):
            fetch(**wrong)
        assert not target.exists() and not list(tmp_path.glob("models/*"))
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(b"damaged")
    fetch()
    assert target.read_bytes() == b"model"
    capsys.readouterr()
    fetch()
    assert capsys.readouterr().out == ""
