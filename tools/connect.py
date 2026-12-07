"""Connect a Carlinkit / AutoKit dongle (USB 1314:1520 or 1314:1521) to this PC.

Does the same start-up handshake the AutoKit Android app does, keeps the
dongle alive with heartbeats, and prints every message the dongle sends.

Needs the WinUSB driver bound to the dongle (Zadig) and:
    pip install pyusb libusb-package

Usage:
    python connect.py                 # handshake + log messages
    python connect.py --save out.h264 # also save the raw CarPlay video stream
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

# Song titles etc. can contain any Unicode; never let printing crash the USB thread.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

VID = 0x1314
PIDS = (0x1520, 0x1521)
MAGIC = 0x55AA55AA

# Message types (dongle protocol, as used by AutoKit's BoxProtocol)
T = {
    0x01: "Open", 0x02: "Plugged", 0x03: "Phase", 0x04: "Unplugged",
    0x05: "Touch", 0x06: "VideoData", 0x07: "AudioData", 0x08: "Command",
    0x09: "LogoType", 0x0A: "BluetoothAddress", 0x0C: "BluetoothPIN",
    0x0D: "BluetoothDeviceName", 0x0E: "WifiDeviceName", 0x0F: "DisconnectPhone",
    0x12: "BluetoothPairedList", 0x14: "ManufacturerInfo", 0x15: "CloseDongle",
    0x17: "MultiTouch", 0x18: "HiCarLink", 0x19: "BoxSettings",
    0x2A: "MediaData", 0x99: "SendFile", 0xAA: "HeartBeat", 0xCC: "SoftwareVersion",
}
TYPE = {v: k for k, v in T.items()}

CMD = {
    "startRecordAudio": 1, "stopRecordAudio": 2, "requestHostUI": 3, "siri": 5,
    "mic": 7, "frame": 12, "boxMic": 15, "enableNightMode": 16, "disableNightMode": 17,
    "audioTransferOn": 22, "audioTransferOff": 23, "wifi24g": 24, "wifi5g": 25,
    "left": 100, "right": 101, "selectDown": 104, "selectUp": 105, "back": 106,
    "down": 114, "home": 200, "play": 201, "pause": 202, "next": 204, "prev": 205,
    "requestVideoFocus": 500, "releaseVideoFocus": 501,
    "wifiEnable": 1000, "autoConnectEnable": 1001, "wifiConnect": 1002,
    "scanningDevice": 1003, "deviceFound": 1004, "deviceNotFound": 1005,
    "connectDeviceFailed": 1006, "btConnected": 1007, "btDisconnected": 1008,
    "wifiConnected": 1009, "wifiDisconnected": 1010, "btPairStart": 1011,
    "wifiPair": 1012,
}
CMD_NAME = {v: k for k, v in CMD.items()}
PHONE = {1: "AndroidMirror", 3: "CarPlay", 4: "iPhoneMirror", 5: "AndroidAuto", 6: "HiCar"}


def header(msg_type, length):
    return struct.pack("<IIII", MAGIC, length, msg_type, (~msg_type) & 0xFFFFFFFF)


class Dongle:
    def __init__(self, args):
        self.args = args
        backend = usb.backend.libusb1.get_backend(find_library=libusb_package.find_library)
        self.dev = None
        deadline = time.time() + 30
        while self.dev is None and time.time() < deadline:
            for pid in PIDS:
                self.dev = usb.core.find(idVendor=VID, idProduct=pid, backend=backend)
                if self.dev:
                    break
            if self.dev is None:
                time.sleep(0.2)
        if self.dev is None:
            sys.exit("Dongle not found (is it plugged in, and is the WinUSB driver installed?)")
        print(f"Found dongle {VID:04x}:{self.dev.idProduct:04x}")
        try:
            self.dev.set_configuration()
        except usb.core.USBError as e:
            print("set_configuration:", e)
        cfg = self.dev.get_active_configuration()
        intf = cfg[(0, 0)]
        usb.util.claim_interface(self.dev, intf.bInterfaceNumber)
        self.ep_out = usb.util.find_descriptor(
            intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
        self.ep_in = usb.util.find_descriptor(
            intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)
        print(f"Endpoints: OUT 0x{self.ep_out.bEndpointAddress:02x}  IN 0x{self.ep_in.bEndpointAddress:02x}")
        self.lock = threading.Lock()
        self.running = True
        self.video = open(args.save, "wb") if args.save else None
        self.video_frames = 0

    # ---------- sending ----------
    def send(self, type_name, payload=b""):
        msg_type = TYPE[type_name]
        with self.lock:
            self.ep_out.write(header(msg_type, len(payload)) + payload, timeout=2000)

    def send_command(self, name):
        print(f"  -> Command {name}")
        self.send("Command", struct.pack("<I", CMD[name]))

    def send_file(self, path, content):
        name = path.encode("ascii") + b"\0"
        payload = struct.pack("<I", len(name)) + name + struct.pack("<I", len(content)) + content
        print(f"  -> SendFile {path} = {content if len(content) < 40 else str(len(content)) + ' bytes'}")
        self.send("SendFile", payload)

    def send_number(self, path, n):
        self.send_file(path, struct.pack("<I", n))

    def send_open(self):
        a = self.args
        # width, height, fps, format, packetMax, iBoxVersion, phoneWorkMode
        payload = struct.pack("<7I", a.width, a.height, a.fps, 5, 49152, 2, 2)
        print(f"  -> Open {a.width}x{a.height}@{a.fps}")
        self.send("Open", payload)

    def handshake(self):
        a = self.args
        print("Sending handshake...")
        self.send_number("/tmp/screen_dpi", a.dpi)
        self.send_open()
        self.send_number("/tmp/night_mode", 0)
        self.send_number("/tmp/hand_drive_mode", 0)   # 0 = left-hand drive
        self.send_number("/tmp/charge_mode", 1)
        self.send_file("/etc/box_name", a.name.encode("ascii")[:16])
        settings = {"mediaDelay": 300, "syncTime": int(time.time()),
                    "androidAutoSizeW": a.width, "androidAutoSizeH": a.height}
        if a.dashboard:
            settings["DashboardInfo"] = a.dashboard
        print(f"  -> BoxSettings {settings}")
        self.send("BoxSettings", json.dumps(settings).encode())
        self.send_command("wifiEnable")
        self.send_command("wifi5g" if a.wifi == "5" else "wifi24g")
        self.send_command("mic")
        self.send_command("audioTransferOff")
        time.sleep(1)
        self.send_command("wifiConnect")

    def heartbeat_loop(self):
        while self.running:
            try:
                self.send("HeartBeat")
            except usb.core.USBError as e:
                print("heartbeat failed:", e)
                self.running = False
                return
            time.sleep(2)

    # ---------- receiving ----------
    def read_loop(self):
        while self.running:
            try:
                hdr = bytes(self.ep_in.read(16, timeout=1000))
            except usb.core.USBTimeoutError:
                continue
            except usb.core.USBError as e:
                print("read failed:", e)
                self.running = False
                return
            if len(hdr) != 16:
                print(f"short header ({len(hdr)} bytes): {hdr.hex()}")
                continue
            magic, length, msg_type, check = struct.unpack("<IIII", hdr)
            if magic != MAGIC:
                print(f"bad magic: {hdr.hex()}")
                continue
            payload = b""
            if length:
                payload = bytes(self.ep_in.read(length, timeout=2000))
            try:
                self.handle(msg_type, payload)
            except Exception as e:  # a bad message must never stop reading, or the dongle resets
                print(f"error handling {T.get(msg_type, hex(msg_type))}: {e!r}")

    def handle(self, msg_type, p):
        name = T.get(msg_type, f"0x{msg_type:02x}")
        ts = time.strftime("%H:%M:%S")
        if name == "VideoData":
            self.video_frames += 1
            if self.video:
                self.video.write(p[20:])
            if self.video_frames == 1 or self.video_frames % 100 == 0:
                w, h = struct.unpack_from("<II", p, 0)
                print(f"{ts} <- VideoData {w}x{h}, {self.video_frames} frames so far")
            return
        if name == "AudioData":
            if len(p) == 13:  # audio command, not PCM
                print(f"{ts} <- AudioData command {p[12]}")
            return
        if name == "HeartBeat":
            return
        if name == "Command":
            code = struct.unpack_from("<I", p)[0]
            print(f"{ts} <- Command {CMD_NAME.get(code, code)}")
        elif name == "Plugged":
            phone = struct.unpack_from("<I", p)[0]
            print(f"{ts} <- Plugged: {PHONE.get(phone, phone)} phone connected")
        elif name == "Unplugged":
            print(f"{ts} <- Unplugged: phone disconnected")
        elif name == "Phase":
            print(f"{ts} <- Phase {struct.unpack_from('<I', p)[0]}")
        elif name == "Open":
            vals = struct.unpack_from("<7I", p) if len(p) >= 28 else p.hex()
            print(f"{ts} <- Open (dongle echo) {vals}")
        elif name == "MediaData":
            kind = struct.unpack_from("<I", p)[0] if len(p) >= 4 else -1
            if kind == 3:
                print(f"{ts} <- MediaData: album cover image, {len(p) - 4} bytes")
            elif kind == 201:
                print(f"{ts} <- MediaData kind 201: turn icon image, {len(p) - 4} bytes")
            elif kind != 1:
                print(f"{ts} <- MediaData kind {kind}: {p[4:].rstrip(b'\0').decode('utf-8', 'replace')}")
            else:
                print(f"{ts} <- MediaData: {p[4:].rstrip(b'\\0').decode('utf-8', 'replace')}")
        elif name in ("SoftwareVersion", "WifiDeviceName", "BluetoothDeviceName",
                      "BluetoothAddress", "BluetoothPIN", "BluetoothPairedList",
                      "ManufacturerInfo", "BoxSettings", "MediaData"):
            text = p.rstrip(b"\0").decode("utf-8", "replace")
            print(f"{ts} <- {name}: {text}")
        else:
            print(f"{ts} <- {name} ({len(p)} bytes) {p[:32].hex()}")

    def run(self):
        reader = threading.Thread(target=self.read_loop, daemon=True)
        reader.start()
        self.handshake()
        threading.Thread(target=self.heartbeat_loop, daemon=True).start()
        print("Connected. Heartbeat running. Ctrl+C to stop.\n")
        try:
            while self.running:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        self.running = False
        if self.video:
            self.video.close()
        print("Stopped.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--dpi", type=int, default=160)
    ap.add_argument("--name", default="PC-CarPlay", help="box name (max 16 chars)")
    ap.add_argument("--wifi", choices=["5", "2.4"], default="5")
    ap.add_argument("--dashboard", type=int, default=0, help="BoxSettings DashboardInfo bits (7 = all)")
    ap.add_argument("--save", help="save raw H.264 video to this file")
    Dongle(ap.parse_args()).run()


if __name__ == "__main__":
    main()
