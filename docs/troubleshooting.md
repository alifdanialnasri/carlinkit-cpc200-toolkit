# Troubleshooting

## The dongle resets every few seconds

The host must send a HeartBeat (`0xAA`, empty) every 2 seconds. Without it the dongle reboots
after about 9 seconds. Also make sure the code that reads messages never stops because of one bad
message: if reading stops, the dongle resets too.

## Windows: "USB device not recognized" and the dongle keeps reconnecting

One dongle (2024 firmware, USB ID 1314:1521) did this on a Windows laptop (Device Manager:
code 10, `0xC000000E`), while the same dongle worked in the car and a newer one worked on the
same laptop. Things to try: a different USB port, a USB 2.0 port or hub, a powered hub, a
different cable. It may simply not work with some PCs.

## No song info or directions with CarPlay (but Android Auto shows them)

- Send `"DashboardInfo":7` in BoxSettings at start-up.
- Check the firmware version (message `0xCC`, or `python tools/identify.py`). A dongle on
  2024.01 firmware sent no CarPlay song info or directions at all; one on 2025.10 did.
- Waze sends no directions; try Google Maps.

See [media-and-navigation.md](media-and-navigation.md).

## Android Auto connects, then disconnects after about 5 seconds

Usually an unsupported video size. Use `androidAutoSizeW`/`androidAutoSizeH` of **1280×720** or
**800×480**. 1920×1080 failed on 2024 firmware (Phase 7, then Unplugged). Also keep the size
within what the head unit's video decoder can handle; many older head-unit chips top out at
1920×1088.

## Android Auto has black bars or looks cropped

The dongle sends the whole 16:9 picture at the size you asked for. On a screen with a different
shape you either fit it (bars) or zoom it (crop); the dongle will not do it for you.

## Wireless CarPlay / Android Auto stutters

See [wifi-and-lag.md](wifi-and-lag.md). Most common cause found so far: the iPhone's Personal
Hotspot being on at the same time.

## Audio stutters ("stuck stuck")

If the picture is fine but sound breaks up, it is usually the player, not the dongle: music
arrives as a steady 15–16 packets a second. Keep about 60 ms buffered and only re-buffer when the
audio output has actually run dry, not every time your queue is briefly empty.
