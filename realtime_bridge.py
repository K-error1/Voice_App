# realtime_bridge.py
"""
RealtimeBridge - mic -> OpenAI Realtime WebSocket -> VB-Cable output

Usage:
    bridge = RealtimeBridge(preset="female")
    bridge.start()          # non-blocking
    bridge.reconfigure("american_accent")
    bridge.stop()
Notes:
 - Requires OPENAI_API_KEY in the environment.
 - Requires a virtual audio device (e.g., VB-Cable) installed and visible to sounddevice.
 - This prototype sends raw 16-bit PCM frames base64-encoded. If your OpenAI account expects
   Opus frames or different event names, switch to Opus encoding or adjust event names.
"""

import os
import asyncio
import base64
import json
import sounddevice as sd
import numpy as np
import websockets
import threading
import queue
import time
from typing import Optional

OPENAI_KEY = os.environ.get("OPENAI_API_KEY")
if not OPENAI_KEY:
    raise RuntimeError("Set OPENAI_API_KEY in environment before using RealtimeBridge")

# Adjust model name / URL per OpenAI docs / account
REALTIME_WS_URL = "wss://api.openai.com/v1/realtime?model=gpt-realtime-1"

SAMPLE_RATE = 48000
CHANNELS = 1
FRAME_MS = 20
FRAME_SAMPLES = int(SAMPLE_RATE * FRAME_MS / 1000)


def find_vb_cable_output() -> Optional[int]:
    """Return sounddevice index for a VB-Cable-like output device, or None."""
    try:
        devices = sd.query_devices()
    except Exception:
        return None
    for i, d in enumerate(devices):
        name = d.get("name", "").lower()
        if "cable" in name or "vb-audio" in name:
            if d.get("max_output_channels", 0) > 0:
                return i
    return None


class RealtimeBridge:
    def __init__(self, preset: str = "female"):
        self.preset = preset
        self.mic_q: "queue.Queue[bytes]" = queue.Queue(maxsize=512)
        self.out_q: "queue.Queue[bytes]" = queue.Queue(maxsize=512)
        self._stop_flag = threading.Event()

        self._ws_loop: Optional[asyncio.AbstractEventLoop] = None
        self._ws_thread: Optional[threading.Thread] = None
        self._play_thread: Optional[threading.Thread] = None
        self._in_stream: Optional[sd.InputStream] = None
        self._out_device_index: Optional[int] = None

    # ----- audio callbacks -----
    def _mic_cb(self, indata, frames, time_info, status):
        # indata is float32 in [-1,1], mono
        if status:
            # optionally log status
            pass
        pcm16 = (indata[:, 0] * 32767.0).astype(np.int16).tobytes()
        try:
            self.mic_q.put_nowait(pcm16)
        except queue.Full:
            # drop frames if queue full
            pass

    def _playback_loop(self, out_device_index: int):
        stream = sd.OutputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            blocksize=FRAME_SAMPLES,
            device=out_device_index,
        )
        stream.start()
        try:
            while not self._stop_flag.is_set():
                try:
                    pcm_bytes = self.out_q.get(timeout=0.1)
                except queue.Empty:
                    # write short silence
                    stream.write(np.zeros((FRAME_SAMPLES,), dtype=np.float32))
                    continue
                arr = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32767.0
                # if arr length not exactly FRAME_SAMPLES, pad or chunk accordingly
                if arr.shape[0] < FRAME_SAMPLES:
                    pad = np.zeros(FRAME_SAMPLES - arr.shape[0], dtype=np.float32)
                    arr = np.concatenate([arr, pad])
                stream.write(arr)
        finally:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    # ----- websocket coroutines -----
    async def _ws_send_loop(self, ws: websockets.WebSocketClientProtocol):
        try:
            while not self._stop_flag.is_set():
                try:
                    pcm = self.mic_q.get(timeout=0.1)
                except queue.Empty:
                    await asyncio.sleep(0.01)
                    continue
                b64 = base64.b64encode(pcm).decode("ascii")
                evt = {"type": "input_audio_buffer.append", "audio": b64}
                await ws.send(json.dumps(evt))
                # throttle a little
                await asyncio.sleep(FRAME_MS / 1000.0)
            # commit when stopping
            try:
                await ws.send(json.dumps({"type": "input_audio_buffer.commit"}))
            except Exception:
                pass
        except Exception as e:
            print("ws_send error:", e)

    async def _ws_recv_loop(self, ws: websockets.WebSocketClientProtocol):
        try:
            async for message in ws:
                # server might send binary (opus) or JSON; handle JSON text messages
                if isinstance(message, (bytes, bytearray)):
                    # if server responds with raw PCM/opus in binary frames, push directly
                    try:
                        self.out_q.put_nowait(bytes(message))
                    except queue.Full:
                        pass
                    continue
                try:
                    msg = json.loads(message)
                except Exception:
                    continue
                t = msg.get("type")
                # adjust according to actual event names from OpenAI
                if t in ("response.audio.buffer.append", "response.output_audio.buffer.append", "output_audio.buffer.append"):
                    b64 = msg.get("audio") or msg.get("data")
                    if b64:
                        pcm = base64.b64decode(b64)
                        try:
                            self.out_q.put_nowait(pcm)
                        except queue.Full:
                            pass
                elif t in ("response.completed", "response.output_audio.buffer.commit"):
                    # end of response chunk
                    pass
        except Exception as e:
            print("ws_recv error:", e)

    async def _ws_main(self):
        headers = [("Authorization", f"Bearer {OPENAI_KEY}")]
        try:
            async with websockets.connect(REALTIME_WS_URL, extra_headers=headers, max_size=None) as ws:
                # initial session configuration
                try:
                    cfg = {"type": "session.configure", "voice": self.preset}
                    await ws.send(json.dumps(cfg))
                except Exception:
                    pass
                send_task = asyncio.create_task(self._ws_send_loop(ws))
                recv_task = asyncio.create_task(self._ws_recv_loop(ws))
                done, pending = await asyncio.wait([send_task, recv_task], return_when=asyncio.FIRST_EXCEPTION)
                for p in pending:
                    p.cancel()
        except Exception as e:
            print("ws_main connection error:", e)

    # ----- control API -----
    def start(self) -> None:
        if self._ws_thread and self._ws_thread.is_alive():
            # already running
            return

        out_idx = find_vb_cable_output()
        if out_idx is None:
            raise RuntimeError("VB-Cable output not found. Install VB-Cable and retry.")
        self._out_device_index = out_idx

        # clear flags & queues
        self._stop_flag.clear()
        with self.mic_q.mutex:
            self.mic_q.queue.clear()
        with self.out_q.mutex:
            self.out_q.queue.clear()

        # start playback thread
        self._play_thread = threading.Thread(target=self._playback_loop, args=(self._out_device_index,), daemon=True)
        self._play_thread.start()

        # start mic input
        self._in_stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=FRAME_SAMPLES, callback=self._mic_cb
        )
        self._in_stream.start()

        # start websocket thread (own asyncio loop)
        def _run_loop():
            self._ws_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._ws_loop)
            try:
                self._ws_loop.run_until_complete(self._ws_main())
            finally:
                # cleanup
                pending = asyncio.all_tasks(loop=self._ws_loop)
                for task in pending:
                    task.cancel()
                try:
                    self._ws_loop.run_until_complete(self._ws_loop.shutdown_asyncgens())
                except Exception:
                    pass
                self._ws_loop.close()

        self._ws_thread = threading.Thread(target=_run_loop, daemon=True)
        self._ws_thread.start()
        # give the threads a moment to spin up
        time.sleep(0.05)

    def reconfigure(self, new_preset: str) -> None:
        # update preset and attempt to tell the server (best-effort)
        self.pre
