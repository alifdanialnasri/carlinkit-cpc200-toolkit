"""Relay the Carlinkit dongle's USB link over TCP, so an Android app running in the emulator
can drive the real dongle (the emulator has no USB passthrough on Windows).

    python tools/usb_bridge.py            # listens on 127.0.0.1:5299
    # in the emulator, the app connects to 10.0.2.2:5299 instead of opening USB

Bytes are passed through untouched in both directions; the app does the start-up, heartbeats
and parsing exactly as it would over USB. Prints a one-line summary of each message type it sees
so you can follow along. One app connection at a time; when the app disconnects the bridge waits
for the next one.

Needs the WinUSB driver on the dongle (Zadig) and: pip install pyusb libusb-package
"""
import argparse
import socket
import struct
import sys
import threading
import time

import libusb_package
import usb.backend.libusb1
import usb.core
import usb.util

# Song titles can contain any Unicode; never let printing kill the relay thread.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

VID = 0x1314
PIDS = (0x1520, 0x1521)
MAGIC = 0x55AA55AA
NAMES = {0x01: "Open", 0x02: "Plugged", 0x03: "Phase", 0x04: "Unplugged", 0x05: "Touch", 0x06: "Video",
         0x07: "Audio", 0x08: "Command", 0x19: "BoxSettings", 0x2A: "MediaData", 0x99: "SendFile",
         0xAA: "HeartBeat", 0xCC: "Version"}
QUIET = {0x05, 0x06, 0x07, 0xAA}


def open_adapter():
    backend = usb.backend.libusb1.get_backend(find_library=libusb_package.find_library)
    deadline = time.time() + 30
    while time.time() < deadline:
        for pid in PIDS:
            dev = usb.core.find(idVendor=VID, idProduct=pid, backend=backend)
            if dev:
                try:
                    dev.set_configuration()
                except usb.core.USBError as e:
                    print("set_configuration:", e)
                intf = dev.get_active_configuration()[(0, 0)]
                usb.util.claim_interface(dev, intf.bInterfaceNumber)
                out = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
                inp = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)
                print(f"Adapter {VID:04x}:{pid:04x} open")
                return dev, inp, out
        time.sleep(0.3)
    sys.exit("Adapter not found (plugged in? WinUSB driver installed?)")


class Tap:
    """Follows the byte stream in one direction and prints message types (not payloads)."""

    def __init__(self, label):
        self.label = label
        self.buf = bytearray()

    def feed(self, data):
        self.buf += data
        while len(self.buf) >= 16:
            magic, length, mtype, _ = struct.unpack_from("<IIII", self.buf)
            if magic != MAGIC:
                del self.buf[0]
                continue
            if len(self.buf) < 16 + length:
                return
            payload = bytes(self.buf[16:16 + length])
            del self.buf[:16 + length]
            if mtype in QUIET:
                continue
            name = NAMES.get(mtype, f"0x{mtype:02x}")
            if mtype == 0x2A and len(payload) >= 4:
                kind = struct.unpack_from("<I", payload)[0]
                body = "image" if kind in (3, 201) else payload[4:].rstrip(b"\0").decode("utf-8", "replace")[:160]
                print(f"{time.strftime('%H:%M:%S')} {self.label} {name} kind {kind}: {body}")
            elif mtype == 0x08 and len(payload) >= 4:
                print(f"{time.strftime('%H:%M:%S')} {self.label} Command {struct.unpack_from('<I', payload)[0]}")
            else:
                print(f"{time.strftime('%H:%M:%S')} {self.label} {name} ({length} bytes)")


def close_adapter(dev):
    try:
        usb.util.dispose_resources(dev)
    except Exception:
        pass


def serve(port):
    dev, ep_in, ep_out = open_adapter()
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", port))
    srv.listen(1)
    print(f"Waiting for the app on 127.0.0.1:{port} (emulator address 10.0.2.2:{port})")
    while True:
        conn, addr = srv.accept()
        if dev is None:
            # The adapter restarts (and re-enumerates) after a USB error or a dropped session.
            dev, ep_in, ep_out = open_adapter()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        print(f"App connected from {addr}")
        alive = threading.Event()
        alive.set()
        down, up = Tap("<-"), Tap("->")

        def usb_to_app():
            # Same read pattern as connect.py: header, then exactly the payload.
            while alive.is_set():
                try:
                    hdr = bytes(ep_in.read(16, timeout=1000))
                except usb.core.USBTimeoutError:
                    continue
                except usb.core.USBError as e:
                    print("USB read error:", e)
                    alive.clear()
                    break
                if len(hdr) != 16 or struct.unpack_from("<I", hdr)[0] != MAGIC:
                    continue
                length = struct.unpack_from("<I", hdr, 4)[0]
                body = b""
                try:
                    while len(body) < length:
                        body += bytes(ep_in.read(length - len(body), timeout=2000))
                except usb.core.USBError as e:
                    print("USB read error (payload):", e)
                    continue
                data = hdr + body
                try:
                    down.feed(data)
                except Exception as e:
                    print("log error (ignored):", e)
                try:
                    conn.sendall(data)
                except OSError:
                    alive.clear()

        t = threading.Thread(target=usb_to_app, daemon=True)
        try:
            while alive.is_set():
                data = conn.recv(256 * 1024)
                if not data:
                    break
                try:
                    up.feed(data)
                except Exception as e:
                    print("log error (ignored):", e)
                ep_out.write(data, timeout=2000)
                if not t.is_alive() and not t.ident:
                    t.start()
            usb_failed = not alive.is_set()
        except usb.core.USBError as e:
            print("USB write error:", e)
            usb_failed = True
        except OSError as e:
            print("app link error:", e)
            usb_failed = not alive.is_set()
        else:
            usb_failed = not alive.is_set()
        alive.clear()
        if t.ident:
            t.join(2)
        conn.close()
        if usb_failed:
            close_adapter(dev)
            dev = None
            time.sleep(1)
        print("App disconnected; waiting for the next connection")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=5299)
    serve(ap.parse_args().port)
