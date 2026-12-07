# carlinkit-cpc200-toolkit

Unofficial notes and tools for **Carlinkit CPC200** (tested on **CPC200-CCPA**) wireless CarPlay / Android Auto dongles
(sold as AutoKit / AutoBox, USB ID `1314:1520` / `1314:1521`): how to drive one from your own
software, get song info and turn-by-turn directions out of it, and find out why wireless
CarPlay lags.

> Not affiliated with Carlinkit, Apple or Google. CarPlay is a trademark of Apple Inc. and
> Android Auto a trademark of Google LLC.

## What's here

**Docs**

- [USB protocol](docs/protocol.md): message format, start-up sequence, commands, audio formats,
  the settings that matter (and the Android Auto size limits).
- [Song info and directions](docs/media-and-navigation.md): getting now-playing and
  turn-by-turn data out of the dongle for your own widgets, the JSON fields, and which
  firmware and apps send them.
- [Wireless lag](docs/wifi-and-lag.md): how to tell Wi-Fi, phone and head-unit lag apart, with
  measurements (spoiler: the iPhone's Personal Hotspot).
- [Windows setup](docs/windows-setup.md): WinUSB driver with Zadig, Python setup, testing an
  Android app with the real dongle in the emulator.
- [Troubleshooting](docs/troubleshooting.md)

**Tools** (Python, Windows tested; Linux should work with libusb)

| Script | What it does |
|---|---|
| [`identify.py`](tools/identify.py) | Firmware version and model info of every connected dongle |
| [`connect.py`](tools/connect.py) | Minimal client: start-up, heartbeat, prints every message. `--dashboard 7` shows song info and directions |
| [`viewer.py`](tools/viewer.py) | CarPlay / Android Auto in a window on the PC: video, audio, mouse as touch, PC mic |
| [`measure.py`](tools/measure.py) | Per-second frame rate, data rate and gaps, to diagnose lag |
| [`usb_bridge.py`](tools/usb_bridge.py) | Relays the dongle over TCP so an app in the Android emulator can use it |

## Quick start (Windows)

1. Bind the WinUSB driver to the dongle with [Zadig](https://zadig.akeo.ie) (USB ID `1314 1520` or `1314 1521`).
   Details in [windows-setup.md](docs/windows-setup.md).
2. `pip install -r requirements.txt`
3. `python tools/viewer.py`, then connect your phone to the dongle.

## Tested with

| Model | Wi-Fi name | Firmware | USB ID | Notes |
|---|---|---|---|---|
| CPC200-CCPA | AutoKit-XXXX | 2025.10.15.1127CAY | 1314:1520 | CarPlay + Android Auto song info and directions; 5 GHz |
| CPC200-CCPA | AutoBox-XXXX | 2024.01.19.1541CAY | 1314:1521 | Android Auto song info only, no CarPlay song info or directions; 2.4 GHz; would not work on one Windows laptop |

Phones: iPhone 16 (wireless CarPlay), Android phones on Android Auto.
Head unit: 1024×600 Android 9 unit with a MediaTek MT8163.

Results from other dongles, firmware versions and phones are very welcome; please open an issue
with the output of `python tools/identify.py` (remove serial numbers first).

## Related projects

Other open-source work on these dongles, worth a look:
[node-carplay](https://github.com/rhysmorgan134/node-CarPlay) and its forks.
This repo adds the song-info / directions details, firmware differences, lag measurements and the
Windows tools.

## License

[MIT](LICENSE)
