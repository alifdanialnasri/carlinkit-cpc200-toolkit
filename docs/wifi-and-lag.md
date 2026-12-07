# Wireless lag: finding the cause

"CarPlay is laggy" can come from three places. Find out which before changing anything:

1. **The Wi-Fi link between phone and dongle**: frames arrive late or in bursts.
2. **The phone**: it sends fewer frames than you asked for, or pauses the picture.
3. **The head unit / app**: frames arrive fine but are decoded or shown late.

[`tools/measure.py`](../tools/measure.py) answers 1 and 2: it connects the dongle to a PC, starts
a session like a head unit would, and prints, for every second, how many video frames arrived,
the data rate and the longest gap. If the gaps are small here but the car screen still stutters,
the problem is 3.

```
python tools/measure.py --seconds 60
```

Connect the phone and **play music** while it runs, so audio is measured too.

## Example: iPhone 16, wireless CarPlay, 5 GHz (channel 36), 1024×600

| | Personal Hotspot **on** | Personal Hotspot **off**, music playing |
|---|---|---|
| Average frame rate | 30 fps | 30 fps |
| Seconds with a 150–400 ms freeze | **15 of 60** | **2 of 60** |
| Worst run | a 300+ ms freeze every second for 7 s | — |
| Data rate | 1–7 Mbit/s | 1–10 Mbit/s |
| Audio | (no music playing) | steady, packets about 67 ms apart |

What this shows:

- **An iPhone sharing its Personal Hotspot stutters on wireless CarPlay.** The phone has one Wi-Fi
  radio; serving a hotspot (for example to give the head unit internet) and the CarPlay link at
  the same time causes regular freezes of about a third of a second. Turning the hotspot off took
  the freezes from 15 seconds out of 60 to 2. Give the head unit internet some other way, or
  accept some stutter.
- **Bandwidth is not the problem.** The stream used 1–10 Mbit/s; 5 GHz Wi-Fi has far more.
- **The phone decides the frame rate.** 60 fps was requested; the iPhone sent 30.
- With the hotspot off, two longer video pauses (2–3.5 s) still showed up **while audio kept
  arriving normally**, so the Wi-Fi link was up and the phone itself paused the picture. Why it
  does that is not known yet.

## 2.4 GHz vs 5 GHz

The dongle tells you which channel it is on in a BoxSettings message (`WiFiChannel`, plus
`ChannelList` with the channels it supports). Channels 1–14 are 2.4 GHz; 36 and up are 5 GHz.

- **5 GHz** has more room and less interference, but gets through metal and the dashboard worse.
  Where the dongle sits matters more.
- **2.4 GHz** reaches further but shares the band with Bluetooth and every other device in the car
  and around it.

Command 25 asks for 5 GHz and 24 for 2.4 GHz at start-up. A dongle that stays on 2.4 GHz even
though `ChannelList` includes 36 can be sent BoxSettings `{"WiFiChannel":36}` followed by command
25. This has **not been confirmed** to work yet; please report back if you try it.

## Checklist

- Personal Hotspot off on the iPhone (or a different internet source for the head unit).
- Phone not auto-joining other Wi-Fi networks nearby.
- Dongle not buried behind metal; a short USB extension can help.
- Ask for 30 fps if the phone only sends 30 anyway; it saves the head unit work.
- Run `measure.py` once at home to know what "normal" looks like for your phone and dongle.
