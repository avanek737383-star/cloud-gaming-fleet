import binascii
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pc-agent"))


def test_catalog_systems():
    catalog = json.load(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8"))
    ids = [s["id"] for s in catalog["systems"]]
    assert ids == ["dolphin", "cemu", "azahar", "epic", "android",
                   "android-legacy", "desktop"], ids
    for system in catalog["systems"]:
        assert system["games"], system["id"]


def test_dsu_packet_shape():
    import agent

    class FakeSock:
        def __init__(self):
            self.sent = []

        def sendto(self, packet, addr):
            self.sent.append((packet, addr))

    dsu = agent.DSU.__new__(agent.DSU)
    dsu.sock = FakeSock()
    dsu.clients = {("127.0.0.1", 50000): 9999999999}
    dsu.counter = 0
    import threading
    dsu.lock = threading.Lock()
    dsu.send_motion(0.0, 0.0, 1.0, 10.0, 20.0, 30.0)
    packet, _ = dsu.sock.sent[0]
    assert len(packet) == 100, len(packet)
    assert packet[:4] == b"DSUS"
    version, length = struct.unpack("<HH", packet[4:8])
    assert version == 1001 and length == 84
    crc_stored = struct.unpack("<I", packet[8:12])[0]
    zeroed = packet[:8] + b"\x00\x00\x00\x00" + packet[12:]
    assert binascii.crc32(zeroed) & 0xFFFFFFFF == crc_stored
    assert struct.unpack("<I", packet[16:20])[0] == 0x100002
    accel = struct.unpack("<fff", packet[76:88])
    gyro = struct.unpack("<fff", packet[88:100])
    assert accel == (0.0, 0.0, 1.0) and gyro == (10.0, 20.0, 30.0)


def test_launch_specs_cover_catalog():
    import agent
    catalog = json.load(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8"))
    for system in catalog["systems"]:
        assert system["id"] in agent.LAUNCH, system["id"]


def test_hub_action_buttons_full_width():
    html = open(os.path.join(ROOT, "hub", "index.html"), encoding="utf-8").read()
    # Portrait: the four action buttons stack one per line, full width.
    assert ".row { display: grid; grid-template-columns: 1fr;" in html
    assert ".row > button, .row > a.btn { width: 100%;" in html
    # Landscape: the same four buttons become a 2x2 grid.
    assert "@media (orientation: landscape)" in html
    assert ".row { grid-template-columns: 1fr 1fr; }" in html
    for label in ("Open stream", "Gyro:", "Calibrate gyro", "Stop game"):
        assert label in html, label


def test_hub_game_buttons_centered_and_auto_theme():
    html = open(os.path.join(ROOT, "hub", "index.html"), encoding="utf-8").read()
    # Game buttons stretch to fill their card with the label centered.
    assert ".games { display: grid; grid-template-columns: 1fr;" in html
    assert "width: 100%; text-align: center; }" in html
    # Automatic light/dark follows the phone appearance.
    assert "color-scheme: light dark;" in html
    assert "@media (prefers-color-scheme: light)" in html
    assert 'media="(prefers-color-scheme: light)"' in html
    assert 'media="(prefers-color-scheme: dark)"' in html
    # No hard-coded dark page background left outside the variables.
    assert "background: var(--bg); color: var(--text);" in html


if __name__ == "__main__":
    test_catalog_systems()
    test_dsu_packet_shape()
    test_launch_specs_cover_catalog()
    test_hub_action_buttons_full_width()
    test_hub_game_buttons_centered_and_auto_theme()
    print("5/5 pass")
