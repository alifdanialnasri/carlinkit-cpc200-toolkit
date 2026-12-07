"""Measure what the phone actually sends through the dongle: frames per second, data rate,
and the longest gap in video and audio for every second.

Use it to tell Wi-Fi / phone problems (gaps here) from head-unit or app problems (no gaps
here, but the picture still stutters on the car screen).

    python measure.py                         # 1024x600, ask for 60 fps, measure 60 s
    python measure.py --fps 30 --seconds 120
    python measure.py --width 800 --height 480

Start it, then connect the phone (CarPlay or Android Auto) and play music so audio is measured
too. Measuring starts at the first video frame.

Needs the WinUSB driver on the dongle (see docs/windows-setup.md) and:
    pip install pyusb libusb-package
"""
import argparse
import json
import struct
import sys
import threading
import time

import libusb_package
import usb.backend.libusb1
import usb.core
import usb.util

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

MAGIC = 0x55AA55AA
VIDEO, AUDIO, PLUGGED, UNPLUGGED, BOX_SETTINGS = 0x06, 0x07, 0x02, 0x04, 0x19


def hdr(t, n):
    return struct.pack("<IIII", MAGIC, n, t, (~t) & 0xFFFFFFFF)


def ints(*v):
    return struct.pack("<%dI" % len(v), *v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=1024)
    ap.add_argument("--height", type=int, default=600)
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--wifi", choices=["5", "2.4"], default="5")
    ap.add_argument("--wait", type=int, default=300, help="seconds to wait for the dongle to appear")
    a = ap.parse_args()

    be = usb.backend.libusb1.get_backend(find_library=libusb_package.find_library)
    d = None
    deadline = time.time() + a.wait
    while d is None and time.time() < deadline:
        d = (usb.core.find(idVendor=0x1314, idProduct=0x1520, backend=be)
             or usb.core.find(idVendor=0x1314, idProduct=0x1521, backend=be))
        if d is None:
            time.sleep(0.3)
    if d is None:
        sys.exit("Dongle not found (plugged in? WinUSB driver installed?)")
    try:
        d.set_configuration()
    except usb.core.USBError:
        pass
    intf = d.get_active_configuration()[(0, 0)]
    usb.util.claim_interface(d, intf.bInterfaceNumber)
    out = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
    inp = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)
    lock = threading.Lock()

    def send(t, p=b""):
        with lock:
            out.write(hdr(t, len(p)) + p, timeout=2000)

    def file(path, content):
        name = path.encode() + b"\0"
        send(0x99, struct.pack("<I", len(name)) + name + struct.pack("<I", len(content)) + content)

    def cmd(c):
        send(0x08, ints(c))

    # Same start-up a head-unit app does.
    file("/tmp/screen_dpi", ints(160))
    send(0x01, ints(a.width, a.height, a.fps, 5, 49152, 2, 2))
    file("/tmp/night_mode", ints(0))
    file("/tmp/hand_drive_mode", ints(0))
    file("/tmp/charge_mode", ints(1))
    file("/etc/box_name", b"measure")
    aa = (800, 480) if a.width <= 850 or a.height <= 500 else (1280, 720)
    send(BOX_SETTINGS, json.dumps({"mediaDelay": 300, "syncTime": int(time.time()),
                                   "androidAutoSizeW": aa[0], "androidAutoSizeH": aa[1],
                                   "DashboardInfo": 7}).encode())
    for c in (1000, 25 if a.wifi == "5" else 24, 7, 23):
        cmd(c)
    time.sleep(1)
    cmd(1002)

    def heartbeat():
        while True:
            time.sleep(2)
            try:
                send(0xAA)
            except Exception:
                return
    threading.Thread(target=heartbeat, daemon=True).start()
    print(f"Started (asked {a.width}x{a.height} @ {a.fps} fps). Connect your phone and play music.", flush=True)

    rows = []
    sec = None
    vf = vb = af = 0
    vgap = agap = 0.0
    lv = la = None
    size = None
    first_video = None
    errors = 0
    end = time.time() + 180  # give up if no video within 3 minutes
    while time.time() < end:
        try:
            h = bytes(inp.read(16, timeout=1000))
        except usb.core.USBTimeoutError:
            continue
        except usb.core.USBError as e:
            print("USB error:", e, flush=True)
            errors += 1
            if errors > 20:
                break
            time.sleep(0.2)
            continue
        if len(h) != 16 or struct.unpack_from("<I", h)[0] != MAGIC:
            continue
        n, t = struct.unpack_from("<II", h, 4)
        body = b""
        try:
            while len(body) < n:
                body += bytes(inp.read(n - len(body), timeout=2000))
        except usb.core.USBError as e:
            print("USB error in body:", e, flush=True)
            continue
        now = time.time()
        if t == VIDEO:
            if first_video is None:
                first_video = now
                end = now + a.seconds
                sec = int(now)
                print("Video started, measuring...", flush=True)
            size = struct.unpack_from("<II", body)
            vf += 1
            vb += n
            if lv:
                vgap = max(vgap, now - lv)
            lv = now
        elif t == AUDIO and n > 16:  # PCM, not an audio command
            af += 1
            if la:
                agap = max(agap, now - la)
            la = now
        elif t == BOX_SETTINGS:
            try:
                j = json.loads(body.rstrip(b"\0"))
                if "WiFiChannel" in j:
                    print("Dongle Wi-Fi channel:", j["WiFiChannel"], flush=True)
                if j.get("MDLinkType"):
                    print("Phone:", j.get("MDLinkType"), flush=True)
            except Exception:
                pass
        elif t == PLUGGED:
            print("Phone connected", flush=True)
            cmd(12)  # ask for a key frame
        elif t == UNPLUGGED:
            print("Phone disconnected", flush=True)
        if first_video and int(now) != sec:
            rows.append((vf, vb * 8 / 1e6, vgap * 1000, af, agap * 1000))
            vf = vb = af = 0
            vgap = agap = 0.0
            sec = int(now)

    if not rows:
        sys.exit("No video arrived")
    print(f"Video size {size[0]}x{size[1]}")
    print("sec  video_fps  Mbit/s  max_video_gap_ms  audio_pkts  max_audio_gap_ms")
    for i, r in enumerate(rows):
        print(f"{i:3d}  {r[0]:9d}  {r[1]:6.1f}  {r[2]:16.0f}  {r[3]:10d}  {r[4]:16.0f}")
    v = [r[0] for r in rows]
    g = [r[2] for r in rows]
    ag = [r[4] for r in rows]
    print(f"\nSUMMARY: avg {sum(v) / len(v):.1f} fps, min {min(v)} fps, "
          f"avg {sum(r[1] for r in rows) / len(rows):.1f} Mbit/s, "
          f"video gaps >150 ms in {sum(1 for x in g if x > 150)}/{len(g)} s (worst {max(g):.0f} ms), "
          f"audio gaps >100 ms in {sum(1 for x in ag if x > 100)}/{len(ag)} s (worst {max(ag):.0f} ms)")


if __name__ == "__main__":
    main()
