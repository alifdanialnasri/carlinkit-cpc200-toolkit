"""Read-only: for every Carlinkit adapter on USB, send the normal Open and print what it reports."""
import json, struct, sys, time
import libusb_package, usb.backend.libusb1, usb.core, usb.util
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
MAGIC = 0x55AA55AA
def hdr(t, n): return struct.pack("<IIII", MAGIC, n, t, (~t) & 0xFFFFFFFF)
be = usb.backend.libusb1.get_backend(find_library=libusb_package.find_library)
devs = [d for pid in (0x1520, 0x1521) for d in usb.core.find(find_all=True, idVendor=0x1314, idProduct=pid, backend=be)]
print(f"{len(devs)} adapter(s) found")
for d in devs:
    print(f"\n=== bus {d.bus} address {d.address} pid {d.idProduct:04x} ===")
    try:
        try: d.set_configuration()
        except usb.core.USBError: pass
        intf = d.get_active_configuration()[(0, 0)]
        usb.util.claim_interface(d, intf.bInterfaceNumber)
        out = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
        inp = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)
        p = struct.pack("<7I", 1280, 720, 30, 5, 49152, 2, 2)
        out.write(hdr(0x01, len(p)) + p, timeout=2000)
        end = time.time() + 5
        while time.time() < end:
            try: h = bytes(inp.read(16, timeout=800))
            except usb.core.USBTimeoutError:
                out.write(hdr(0xAA, 0), timeout=1000); continue
            if len(h) != 16: continue
            _, n, t, _ = struct.unpack("<IIII", h)
            body = bytes(inp.read(n, timeout=2000)) if n else b""
            txt = body.rstrip(b"\0").decode("utf-8", "replace")
            if t == 0xCC: print("firmware:", txt)
            elif t in (0x0D, 0x0E): print("name:", txt)
            elif t == 0x19:
                try:
                    j = json.loads(txt)
                    keep = {k: j[k] for k in ("uuid", "MFD", "boxType", "productType", "hwVersion", "OemName") if k in j}
                    if keep: print("box:", keep)
                except Exception: pass
        usb.util.release_interface(d, intf.bInterfaceNumber)
        usb.util.dispose_resources(d)
    except Exception as e:
        print("error:", e)
