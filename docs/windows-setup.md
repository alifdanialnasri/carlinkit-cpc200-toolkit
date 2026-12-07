# Using the dongle from a Windows PC

The tools talk to the dongle directly over USB with libusb, so Windows needs the generic
**WinUSB** driver bound to it.

## 1. Install the WinUSB driver (Zadig)

1. Plug the dongle into the PC and wait about 20 seconds for it to boot.
2. Download Zadig from the official site, <https://zadig.akeo.ie>, and run it.
3. *Options → List All Devices*.
4. Pick the device with USB ID **1314 1520** (or **1314 1521**). Check the ID, not just the name.
5. Driver: **WinUSB**, then *Install Driver* / *Replace Driver*.

Only the dongle is affected; it goes back to normal in a car. To undo it on the PC, uninstall the
device in Device Manager with "delete the driver" ticked.

## 2. Python

Python 3.10 or newer, then from the repository folder:

```
pip install -r requirements.txt
```

`connect.py`, `measure.py`, `identify.py` and `usb_bridge.py` only need `pyusb` and
`libusb-package`. `viewer.py` also needs `av`, `numpy`, `pygame` and `sounddevice`.

## 3. Try it

```
python tools/identify.py    # firmware version and model info of every connected dongle
python tools/connect.py     # start a session and print every message
python tools/viewer.py      # show CarPlay / Android Auto in a window, mouse = touch
```

Then connect your phone to the dongle the same way you would in the car. The first time, pair it
over Bluetooth with the dongle's name (`AutoKit-XXXX` or `AutoBox-XXXX`).

Only one program can use the dongle at a time; close one before starting another.

## Testing an Android app with the real dongle in the emulator

The Android emulator on Windows has no USB passthrough. `usb_bridge.py` relays the dongle over TCP:

```
python tools/usb_bridge.py          # listens on 127.0.0.1:5299
```

Inside the emulator the PC is `10.0.2.2`, so the app connects to `10.0.2.2:5299` and sends and
receives exactly the bytes it would over USB. Your app needs a small "TCP instead of USB" switch
for this.
