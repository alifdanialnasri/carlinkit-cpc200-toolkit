# Song info and turn-by-turn directions

The dongle can forward what the phone is playing and the next navigation turn, so a head unit can
show them in its own widgets without opening the CarPlay / Android Auto screen. It arrives as
MediaData messages (type `0x2A`): a uint32 **kind**, then the data.

| Kind | Data |
|---|---|
| 1 | JSON, song info (and sometimes `Navi…` keys) |
| 3 | album cover, JPEG image bytes |
| 100 | JSON, call status (seen, not decoded yet) |
| 200 | JSON, turn-by-turn directions |
| 201 | PNG, picture of the next turn arrow (Android Auto) |

JSON payloads may have trailing `\0` bytes; strip them before parsing.

## Turning it on

Send `"DashboardInfo":7` in the start-up BoxSettings (see [protocol.md](protocol.md#start-up-sequence)).

- **Android Auto** song info arrived on both tested dongles.
- **CarPlay** song info and directions arrived **only on the dongle with 2025.10 firmware**. The
  dongle with 2024.01 firmware sent nothing for CarPlay with the exact same start-up, and its
  AutoKit app reported it as already up to date. If CarPlay song info never shows, check the
  firmware version (message `0xCC`) before debugging your code.

## Song info (kind 1)

Each message carries only the fields that changed, so merge it into what you already have.

| Key | Meaning |
|---|---|
| `MediaSongName` | title |
| `MediaArtistName` | artist |
| `MediaAlbumName` | album |
| `MediaAPPName` | app playing (e.g. Spotify) |
| `MediaSongDuration` | length, ms |
| `MediaSongPlayTime` | position, ms |
| `MediaPlayStatus` | 1 playing, 0 paused |
| `MediaLyrics` | see quirk below |

**Quirk:** after skipping a track, some firmware sends the new title as `MediaLyrics` (together
with `MediaArtistName`) instead of `MediaSongName`. Treat `MediaLyrics` as the title when it comes
with an artist and no `MediaSongName`.

When the title changes, drop the old cover: the new cover (kind 3) arrives a moment later, and
not every song has one.

## Directions (kind 200)

A flat JSON object. Keys seen:

| Key | Meaning |
|---|---|
| `NaviManeuverType` | what to do next (code, see below) |
| `NaviTurnSide` | 1 left, 2 right |
| `NaviTurnAngle` | angle of the turn |
| `NaviRoadName` | road to turn onto. **Can appear twice in the same object**; a normal JSON parser keeps the last one, which is fine |
| `NaviDistanceToDestination` | metres |
| `NaviTimeToDestination` | seconds |
| `NaviDestinationName` | destination |
| `NaviAPPName` | navigation app |
| `NaviStatus` | guidance status |
| `NaviOrderType` | order / type of the instruction |

Like song info, each message may carry only some keys: merge them. Command **506** means a route
started and **507** means it ended; clear the directions on 507.

Some firmware nests the values inside another object or leaves off the `Navi` prefix; flattening
the JSON and adding the prefix where it is missing handles both.

### Which apps send directions

| App | CarPlay | Android Auto |
|---|---|---|
| Google Maps | yes | yes |
| Apple Maps | not tested | — |
| Waze | **no** (nothing at all arrived) | not tested |

### Maneuver codes

These follow Apple's CarPlay route-guidance codes as far as we can tell. They have not been
checked one by one on the road, so treat the table as a best guess and use `NaviTurnSide` to
decide left or right when unsure. Corrections welcome.

| Code | Meaning |
|---|---|
| 0, 3, 5 | continue straight |
| 1, 20 | turn left |
| 2, 21 | turn right |
| 4, 18, 26 | U-turn |
| 6 | enter roundabout |
| 7 | exit roundabout |
| 8, 22, 23 | take the exit |
| 9 | take the ramp |
| 10, 12, 24, 25, 27 | arrive |
| 11 | head to the route |
| 13 / 14 | keep left / keep right |
| 15 / 16 | board / leave ferry |
| 19 | U-turn at roundabout |

Android Auto also sends the turn as a picture (kind 201); showing that picture is simpler and
always matches what the phone shows.

## Try it

```
python tools/connect.py --dashboard 7
```

prints every MediaData message as it arrives. Start a route and play music on the phone.
