# USB protocol

How a host (head unit, PC) talks to the dongle over USB. Worked out by watching the traffic
and by reading how the official AutoKit app behaves, then checked against real dongles with
[`tools/connect.py`](../tools/connect.py). Nothing here comes from Carlinkit documentation, so
treat it as "known to work on the dongles in the [README](../README.md#tested-with)", not as a spec.

## USB

| | |
|---|---|
| Vendor ID | `0x1314` |
| Product ID | `0x1520` or `0x1521` (both seen) |
| Interface | 0, one bulk OUT and one bulk IN endpoint |

## Message format

Every message, both directions, is a 16-byte little-endian header followed by the payload:

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | magic `0x55AA55AA` |
| 4 | 4 | payload length in bytes |
| 8 | 4 | message type |
| 12 | 4 | message type XOR `0xFFFFFFFF` (bitwise NOT) |

Read the 16-byte header first, then exactly `length` bytes of payload. Reading in arbitrary
chunks works too but makes resynchronising after an error harder.

## Message types

| Type | Name | Direction | Payload |
|---|---|---|---|
| `0x01` | Open | host → dongle (dongle echoes it) | 7 × uint32: width, height, fps, format (5), packetMax (49152), iBoxVersion (2), phoneWorkMode (2) |
| `0x02` | Plugged | dongle → host | uint32 phone type (see below), a phone has connected |
| `0x03` | Phase | dongle → host | uint32. `7` then `8` seen while a session starts; `8` = video is about to flow |
| `0x04` | Unplugged | dongle → host | phone disconnected |
| `0x05` | Touch | host → dongle | 4 × uint32: action (14 down, 15 move, 16 up), x, y (0–10000), 0 |
| `0x06` | Video | dongle → host | 20-byte header (uint32 width, height, then 12 bytes) + H.264 Annex-B access unit |
| `0x07` | Audio | both | see [Audio](#audio) |
| `0x08` | Command | both | uint32 command code, see [Commands](#commands) |
| `0x0D` | Bluetooth name | dongle → host | text |
| `0x0E` | Wi-Fi name | dongle → host | text (e.g. `AutoKit-XXXX`) |
| `0x19` | BoxSettings | both | JSON, see [BoxSettings](#boxsettings) |
| `0x2A` | MediaData | dongle → host | uint32 kind + data, see [media-and-navigation.md](media-and-navigation.md) |
| `0x99` | SendFile | host → dongle | writes a file on the dongle, see below |
| `0xAA` | HeartBeat | host → dongle | empty. **Send every 2 s** or the dongle resets after about 9 s |
| `0xCC` | Version | dongle → host | firmware version text, e.g. `2025.10.15.1127CAY` |

Phone types (Plugged payload): 1 Android mirror, 3 CarPlay, 4 iPhone mirror, 5 Android Auto, 6 HiCar.
Plugged is sometimes missed if the host starts late; the `MDLinkType` field of a later BoxSettings
message (`"CarPlay"`, `"AndroidAuto"`) says the same thing.

### SendFile

```
uint32 name_length (including the trailing \0)
name bytes, \0-terminated ASCII
uint32 content_length
content bytes
```

## Start-up sequence

This is what works reliably:

1. SendFile `/tmp/screen_dpi` = uint32 dpi (160)
2. Open (width, height, fps, 5, 49152, 2, 2)
3. SendFile `/tmp/night_mode` = uint32 0/1
4. SendFile `/tmp/hand_drive_mode` = uint32 0 (left-hand drive) / 1 (right-hand drive)
5. SendFile `/tmp/charge_mode` = uint32 1
6. SendFile `/etc/box_name` = up to 16 ASCII bytes
7. BoxSettings JSON, for example
   `{"mediaDelay":300,"syncTime":<unix time>,"androidAutoSizeW":1280,"androidAutoSizeH":720,"DashboardInfo":7}`
8. Commands: 1000 (Wi-Fi on), 25 (5 GHz) or 24 (2.4 GHz), 7 (use the host's mic), 23 (audio over USB)
9. about 1 s later: command 1002 (connect to the phone)
10. HeartBeat every 2 s from now on

Then wait for Plugged, Phase 8 and Video. Sending command 12 after Plugged makes the phone send
a key frame straight away, so the picture appears sooner.

## BoxSettings

Host → dongle keys that have a visible effect:

| Key | Effect |
|---|---|
| `androidAutoSizeW`, `androidAutoSizeH` | Android Auto video size. Use **800×480** or **1280×720**; see the note below |
| `DashboardInfo` | `7` makes the dongle forward song info and turn-by-turn directions for CarPlay as well, see [media-and-navigation.md](media-and-navigation.md) |
| `WiFiChannel` | Wi-Fi channel the dongle uses for the phone, e.g. `36` for 5 GHz. **Not yet confirmed** to change the channel on a dongle stuck on 2.4 GHz; see [wifi-and-lag.md](wifi-and-lag.md) |
| `mediaDelay` | ms, audio buffering in the dongle |
| `syncTime` | Unix time, sets the dongle's clock |

Dongle → host BoxSettings carries status such as `WiFiChannel`, `ChannelList` (the channels it can
use), `MDLinkType` and `MDModel` (connected phone), `boxType`, `productType`, `hwVersion`.

**Android Auto size.** Android Auto only accepts standard sizes. A dongle on 2024 firmware sent
Phase 7 and then Unplugged after about 5 s when asked for 1920×1080; 1280×720 and 800×480 worked.
The dongle always sends the full 16:9 picture at the requested size; it does not crop for you.

**CarPlay size.** CarPlay uses the Open width and height directly (1024×600 came back as
1024×600). Over wireless CarPlay an iPhone sent about 30 fps even when 60 was asked for.

## Commands

| Code | Meaning |
|---|---|
| 1 / 2 | phone wants the host mic on / off (dongle → host) |
| 5 | voice assistant (Siri / Google Assistant) |
| 7 | use the host's mic |
| 12 | request a key frame |
| 16 / 17 | night mode on / off |
| 23 | send audio to the host over USB (22 is the opposite; untested) |
| 24 / 25 | Wi-Fi 2.4 GHz / 5 GHz |
| 106 | back |
| 200 | home |
| 201 / 202 | play / pause |
| 204 / 205 | next / previous track |
| 300 / 301 | answer / reject call |
| 506 / 507 | route guidance started / ended (dongle → host) |
| 1000 | Wi-Fi on |
| 1002 | connect to the phone |
| 1003 / 1004 / 1005 | scanning / phone found / phone not found (dongle → host) |
| 1006 | connecting to the phone failed |
| 1007 / 1008 | Bluetooth connected / disconnected |
| 1009 / 1010 | Wi-Fi connected / disconnected |

## Audio

Payload: uint32 decodeType, float32 volume, uint32 audioType, then data.

- Data of **1 byte** is an audio event: 1 output start, 2 output stop, 3 input config,
  4/5 phone call start/stop, 6/7 navigation prompt start/stop, 8/9 Siri start/stop,
  10/11 media start/stop, 12/13 alert start/stop.
- Data of **4 bytes** is a volume ramp duration.
- Anything longer is 16-bit little-endian PCM. decodeType gives the format:

| decodeType | Rate | Channels |
|---|---|---|
| 1, 2 | 44100 | 2 |
| 3 | 8000 | 1 |
| 4 | 48000 | 2 |
| 5 | 16000 | 1 |
| 6 | 24000 | 1 |
| 7 | 16000 | 2 |

Music arrived as 15–16 packets a second, about 67 ms apart. Buffer about 60 ms before you start
playing, and only re-buffer when the audio output actually runs dry; re-buffering whenever the
queue is momentarily empty causes audible stutter.

Microphone (host → dongle): same header with decodeType 5 (16 kHz mono), volume 0, audioType 3,
then PCM. Start when the dongle sends command 1, stop on command 2.
