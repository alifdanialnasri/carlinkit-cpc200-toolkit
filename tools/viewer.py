"""CarPlay / Android Auto viewer for a Carlinkit dongle on Windows.

Shows the phone's car screen in a window, plays its audio, sends mouse
clicks/drags as touches, and streams the PC microphone when the phone asks
for it (voice assistant, calls).

    python viewer.py                       # 1280x720 window
    python viewer.py --width 800 --height 480

Keys:  Esc = quit,  R = search for phone again,  Backspace = back,
       Home = home,  F = request key frame
"""
import argparse
import queue
import struct
import threading
import time

import av
import numpy as np
import pygame
import sounddevice as sd

from connect import CMD, CMD_NAME, PHONE, T, Dongle

AUDIO_FORMATS = {  # decodeType -> (sample rate, channels), 16-bit PCM
    1: (44100, 2), 2: (44100, 2), 3: (8000, 1), 4: (48000, 2),
    5: (16000, 1), 6: (24000, 1), 7: (16000, 2),
}
AUDIO_CMDS = {
    1: "OutputStart", 2: "OutputStop", 3: "InputConfig", 4: "PhonecallStart",
    5: "PhonecallStop", 6: "NaviStart", 7: "NaviStop", 8: "SiriStart",
    9: "SiriStop", 10: "MediaStart", 11: "MediaStop", 12: "AlertStart", 13: "AlertStop",
}
TOUCH_DOWN, TOUCH_MOVE, TOUCH_UP = 14, 15, 16


class PcmStream:
    """One output stream per audio format; buffered so USB timing jitter doesn't click."""

    def __init__(self, rate, channels):
        self.buf = bytearray()
        self.lock = threading.Lock()
        self.max_bytes = rate * channels * 2  # cap at ~1 s to avoid drifting latency
        self.stream = sd.RawOutputStream(samplerate=rate, channels=channels, dtype="int16",
                                         callback=self._callback, latency="low")
        self.stream.start()

    def _callback(self, out, frames, time_info, status):
        n = len(out)
        with self.lock:
            chunk = bytes(self.buf[:n])
            del self.buf[:n]
        out[:len(chunk)] = chunk
        if len(chunk) < n:
            out[len(chunk):] = b"\0" * (n - len(chunk))

    def write(self, data):
        with self.lock:
            self.buf += data
            if len(self.buf) > self.max_bytes:
                del self.buf[:len(self.buf) - self.max_bytes]

    def close(self):
        self.stream.stop()
        self.stream.close()


class ViewerDongle(Dongle):
    def __init__(self, args):
        super().__init__(args)
        self.codec = av.CodecContext.create("h264", "r")
        self.frame_lock = threading.Lock()
        self.latest_frame = None          # numpy RGB array, written by USB thread
        self.status = "Waiting for phone..."
        self.audio = {}                   # decodeType -> PcmStream
        self.mic_stream = None
        self.decode_errors = 0

    # ---------- dongle -> PC ----------
    def handle(self, msg_type, p):
        name = T.get(msg_type)
        if name == "VideoData":
            self.on_video(p)
        elif name == "AudioData":
            self.on_audio(p)
        else:
            if name == "Plugged":
                phone = struct.unpack_from("<I", p)[0]
                self.status = f"{PHONE.get(phone, phone)} connected, waiting for video..."
                self.send_command("frame")
            elif name == "Unplugged":
                self.status = "Phone disconnected. Waiting for phone..."
                with self.frame_lock:
                    self.latest_frame = None
                self.stop_mic()
            elif name == "WifiDeviceName":
                self.wifi_name = p.rstrip(b"\0").decode("utf-8", "replace")
            elif name == "Command":
                code = struct.unpack_from("<I", p)[0]
                if code == CMD["startRecordAudio"]:
                    self.start_mic()
                elif code == CMD["stopRecordAudio"]:
                    self.stop_mic()
                elif code == CMD["scanningDevice"]:
                    self.status = "Dongle is looking for your phone..."
                elif code == CMD["deviceNotFound"]:
                    self.status = "Phone not found. Turn on Bluetooth/Wi-Fi on the phone."
                elif code in (CMD["btConnected"], CMD["wifiConnected"]):
                    self.status = f"{CMD_NAME[code]}..."
            super().handle(msg_type, p)

    def on_video(self, p):
        self.video_frames += 1
        if self.video_frames == 1:
            w, h = struct.unpack_from("<II", p, 0)
            print(f"{time.strftime('%H:%M:%S')} <- first video frame {w}x{h}")
            self.status = "Video started..."
        data = p[20:]
        if self.video:
            self.video.write(data)
        try:
            for frame in self.codec.decode(av.Packet(data)):
                rgb = frame.to_ndarray(format="rgb24")
                with self.frame_lock:
                    self.latest_frame = rgb
        except av.error.FFmpegError:
            self.decode_errors += 1
            if self.decode_errors % 30 == 1:
                self.send_command("frame")  # ask the phone for a fresh key frame

    def on_audio(self, p):
        if len(p) < 12:
            return
        decode_type, volume, audio_type = struct.unpack_from("<IfI", p)
        body = p[12:]
        if len(body) == 1:
            print(f"{time.strftime('%H:%M:%S')} <- Audio {AUDIO_CMDS.get(body[0], body[0])}")
            return
        if len(body) == 4:  # volume ramp duration, ignore
            return
        fmt = AUDIO_FORMATS.get(decode_type)
        if not fmt:
            return
        stream = self.audio.get(decode_type)
        if stream is None:
            stream = self.audio[decode_type] = PcmStream(*fmt)
        stream.write(body)

    # ---------- PC mic -> dongle ----------
    def start_mic(self):
        if self.mic_stream:
            return
        print("  mic ON")
        mic_header = struct.pack("<IfI", 5, 0.0, 3)  # 16 kHz mono, audioType 3 = mic

        def cb(indata, frames, time_info, status):
            try:
                self.send("AudioData", mic_header + bytes(indata))
            except Exception:
                pass

        self.mic_stream = sd.RawInputStream(samplerate=16000, channels=1, dtype="int16",
                                            blocksize=320, callback=cb)
        self.mic_stream.start()

    def stop_mic(self):
        if self.mic_stream:
            print("  mic OFF")
            self.mic_stream.stop()
            self.mic_stream.close()
            self.mic_stream = None

    # ---------- PC -> dongle input ----------
    def touch(self, action, x, y):
        xi = max(0, min(10000, int(x * 10000)))
        yi = max(0, min(10000, int(y * 10000)))
        try:
            self.send("Touch", struct.pack("<IIII", action, xi, yi, 0))
        except Exception as e:
            print("touch send failed:", e)

    def shutdown(self):
        self.running = False
        self.stop_mic()
        for s in self.audio.values():
            s.close()
        if self.video:
            self.video.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--dpi", type=int, default=160)
    ap.add_argument("--name", default="PC-CarPlay")
    ap.add_argument("--wifi", choices=["5", "2.4"], default="5")
    ap.add_argument("--save", help="also save raw H.264 to this file")
    args = ap.parse_args()

    dongle = ViewerDongle(args)
    threading.Thread(target=dongle.read_loop, daemon=True).start()
    dongle.handshake()
    threading.Thread(target=dongle.heartbeat_loop, daemon=True).start()

    pygame.init()
    screen = pygame.display.set_mode((args.width, args.height))
    pygame.display.set_caption("Carlinkit PC viewer")
    font = pygame.font.SysFont("segoeui", 26)
    clock = pygame.time.Clock()
    pressed = False
    keymap = {pygame.K_BACKSPACE: "back", pygame.K_HOME: "home", pygame.K_f: "frame",
              pygame.K_r: "wifiConnect"}  # R = make the dongle search for the phone again

    def norm(pos):
        return pos[0] / args.width, pos[1] / args.height

    while dongle.running:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or (ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE):
                dongle.running = False
            elif ev.type == pygame.KEYDOWN and ev.key in keymap:
                dongle.send_command(keymap[ev.key])
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                pressed = True
                dongle.touch(TOUCH_DOWN, *norm(ev.pos))
            elif ev.type == pygame.MOUSEMOTION and pressed:
                dongle.touch(TOUCH_MOVE, *norm(ev.pos))
            elif ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and pressed:
                pressed = False
                dongle.touch(TOUCH_UP, *norm(ev.pos))

        with dongle.frame_lock:
            frame = dongle.latest_frame
        if frame is not None:
            h, w = frame.shape[:2]
            surf = pygame.image.frombuffer(frame.tobytes(), (w, h), "RGB")
            if (w, h) != (args.width, args.height):
                surf = pygame.transform.smoothscale(surf, (args.width, args.height))
            screen.blit(surf, (0, 0))
        else:
            screen.fill((18, 18, 22))
            lines = [dongle.status,
                     f"Dongle Wi-Fi / Bluetooth: {getattr(dongle, 'wifi_name', '...')}",
                     "R reconnect phone · Esc quit · Backspace back · Home home"]
            for i, line in enumerate(lines):
                img = font.render(line, True, (230, 230, 230) if i == 0 else (140, 140, 150))
                screen.blit(img, (40, args.height // 2 - 50 + i * 40))
        pygame.display.flip()
        clock.tick(60)

    dongle.shutdown()
    pygame.quit()
    print("Stopped.")


if __name__ == "__main__":
    main()
