import csv
from http.client import HTTPConnection
import os
from pathlib import Path
import subprocess
from threading import Thread

import pytest

from benchmarks import annotate


def inputs():
    rows = [[str(i), str(i*10), "1/2400", "620", "320", "2"] + [""]*12 for i in range(10)]
    answers = [dict(frame=row[0], quality="partial", notes='right, "blurred"\ncheck',
                    left=dict(state="planted", x=0, y=0, radius=0),
                    right=dict(state="unknown", unresolved=True)) for row in rows]
    return rows, dict(key="packet", reviewer="Test", day="2026-12-19",
                      exposure="unknown", answers=answers)


def test_csv_round_trip(tmp_path):
    rows, data = inputs()
    one = annotate.export(tmp_path, rows, "packet", data)
    original = one.read_bytes()
    two = annotate.export(tmp_path, rows, "packet", data)
    assert one != two and original == one.read_bytes() == two.read_bytes()
    with one.open(newline="") as file:
        header, *body = csv.reader(file)
    assert header == annotate.HEADER
    assert [r[:6] for r in body] == [r[:6] for r in rows]
    for r in body:
        assert r[6:14] == ["planted", "0", "0", "0", "unknown", "", "", ""]
        assert r[14:] == ["partial", 'right unresolvable | right, "blurred"\ncheck',
                          "Test 2026-12-19", "unknown"]


@pytest.mark.parametrize("case", ["traversal", "exposure", "id", "count", "order",
                                  "empty", "state", "quality", "nan", "bounds", "unresolved"])
def test_no_invalid_exports(tmp_path, case):
    rows, data = inputs()
    first = data["answers"][0]
    if case == "traversal":
        data["reviewer"] = "../packet/ankles"
    elif case == "exposure":
        data.update(reviewer="Kyle", exposure="none")
    elif case == "id":
        data["key"] = "other"
    elif case == "count":
        data["answers"].pop()
    elif case == "order":
        data["answers"].reverse()
    elif case == "empty":
        first["right"] = {"state": "unknown"}
    elif case == "state":
        first["left"]["state"] = ""
    elif case == "quality":
        first["quality"] = ""
    elif case == "nan":
        first["left"]["x"] = float("nan")
    elif case == "bounds":
        first["left"]["y"] = 1080
    else:
        first["right"]["radius"] = 5
    with pytest.raises((ValueError, KeyError)):
        annotate.export(tmp_path, rows, "packet", data)
    assert not list(tmp_path.iterdir())


@pytest.fixture
def local_server(tmp_path):
    packet = tmp_path/"packet"
    packet.mkdir()
    rows, _ = inputs()
    with (packet/"ankles.csv").open("w", newline="") as file:
        csv.writer(file).writerows([annotate.HEADER, *rows])
    for name in ["motion.apng", *(f"{r[0]}.png" for r in rows)]:
        (packet/name).write_bytes(b"fixture")
    before = annotate.packet_data(packet)[1]["key"]
    (packet/"0.png").write_bytes(b"changed")
    assert annotate.packet_data(packet)[1]["key"] != before
    with annotate.serve(packet, tmp_path, 0) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield server
        finally:
            server.shutdown()


def test_loopback_routes(local_server):
    assert local_server.server_address[0] == "127.0.0.1"
    conn = HTTPConnection(*local_server.server_address, timeout=5)
    for method, path, headers, expected in [
        ("GET", "/", {}, 200), ("GET", "/packet", {}, 404), ("GET", "/0.png", {}, 200),
        ("GET", "/../README.md", {}, 404), ("GET", "/ankles.csv", {}, 404),
        ("GET", "/", {"Host": "other"}, 403),
        ("POST", "/finish", {"Origin": "https://other"}, 403),
    ]:
        conn.request(method, path, headers=headers)
        response = conn.getresponse()
        assert response.status == expected
        response.read()
    conn.close()


@pytest.mark.skipif(not os.getenv("ANKLE_TEST_CHROME"), reason="opt-in local packet and Chrome")
@pytest.mark.parametrize("kick", ["04", "05", "09"])
def test_packet_in_browser(tmp_path, monkeypatch, kick):
    """Dedicated temporary Chrome profile, static test bundle and export location."""
    ui = tmp_path/"ui"
    ui.mkdir()
    (ui/"index.html").write_bytes((annotate.UI/"index.html").read_bytes())
    script = (annotate.UI/"review.js").read_text()
    (ui/"review.js").write_text(script+"\n"+Path(__file__).with_name("ankle_browser.js").read_text())
    monkeypatch.setattr(annotate, "UI", ui)
    packet, _ = annotate.PACKETS[kick]
    if not packet.is_dir():
        pytest.skip("Review packet unavailable")
    with annotate.serve(packet, tmp_path, 0, kick=kick) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            run = subprocess.run([os.environ["ANKLE_TEST_CHROME"], "--headless",
                                  "--user-data-dir="+str(tmp_path/"profile"),
                                  "--no-first-run", "--disable-background-networking",
                                  "--window-size=1280,800", "--force-device-scale-factor=2",
                                  "--virtual-time-budget=60000", "--dump-dom",
                                  f"http://127.0.0.1:{server.server_port}/"],
                                 capture_output=True, text=True, timeout=90, check=True)
        finally:
            server.shutdown()
    assert "REVIEW_PASS" in run.stdout, run.stdout[-1200:]
    prefix = "ankles" if kick == "04" else f"ankles-{kick}"
    exported, = tmp_path.glob(f"{prefix}-Tester-*.csv")
    with exported.open(newline="") as f, (packet/"ankles.csv").open(newline="") as template:
        output, original = list(csv.reader(f)), list(csv.reader(template))
    assert len(output) == len(original) and output[0] == original[0]
    assert [r[:6] for r in output] == [r[:6] for r in original]
    assert all(len(r) == 18 and r[16].startswith("Tester ") and r[17] == "unknown" for r in output[1:])
    assert output[1][15] == 'right, "blurred"'
    assert output[2][11:14] == [""]*3 and "right unresolvable" in output[2][15]


def test_kick_exports_are_separate(tmp_path):
    rows, data = inputs()
    data.update(reviewer="Kyle", exposure="none")
    assert len({port for _, port in annotate.PACKETS.values()}) == 3
    for kick in ("05", "09"):
        output = annotate.export(tmp_path, rows, "packet", data, kick=kick)
        assert output.name == f"ankles-{kick}-Kyle-2026-12-19.csv"
        with output.open() as f:
            assert next(csv.DictReader(f))["prior_exposure"] == "none"
