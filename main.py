# main.py
import sounddevice as sd
import numpy as np
import queue
import socket
import struct
import threading
import time

# --- CONFIG ---
SAMPLE_RATE = 48000
CHANNELS = 1
FRAME_MS = 20
FRAME_SAMPLES = int(SAMPLE_RATE * FRAME_MS / 1000)  # e.g. 960 samples for 20 ms at 48k
BYTES_PER_SAMPLE = 2
AUDIO_PORT = 50007
CTRL_PORT = 50008
VB_CABLE_DEVICE_NAME_PART = "CABLE"  # change if your VB device name differs

# --- Queues ---
to_send_q = queue.Queue(maxsize=256)
to_play_q = queue.Queue(maxsize=1024)
shutdown = threading.Event()
current_preset = "american_accent"

# --- helper to find output device (VB cable) ---
def find_output_device():
    devices = sd.query_devices()
    for idx, dev in enumerate(devices):
        name = dev['name']
        if VB_CABLE_DEVICE_NAME_PART.lower() in name.lower() and dev['max_output_channels'] > 0:
            return idx, name
    return None, None

# capture callback
def capture_callback(indata, frames, time_info, status):
    if status:
        # you can log status
        pass
    # convert float32 -> int16 bytes
    arr = (indata[:,0] * 32767.0).astype(np.int16)
    to_send_q.put(arr.tobytes())

# playback callback
def playback_callback(outdata, frames, time_info, status):
    try:
        data = to_play_q.get_nowait()
    except queue.Empty:
        # silence
        outdata[:] = np.zeros((frames, CHANNELS), dtype=np.float32)
        return
    # data is int16 bytes
    arr = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32767.0
    if CHANNELS == 1:
        outdata[:,0] = arr
    else:
        outdata[:] = arr.reshape(-1, CHANNELS)

# inference client thread
class InferenceClient(threading.Thread):
    def __init__(self, host='127.0.0.1', port=AUDIO_PORT):
        super().__init__(daemon=True)
        self.host = host
        self.port = port
        self.sock = None

    def connect(self):
        try:
            self.sock = socket.create_connection((self.host, self.port), timeout=2)
            print("Connected to inference server")
        except Exception as e:
            print("Could not connect to inference server:", e)
            self.sock = None

    def send_frame(self, frame_bytes):
        if not self.sock:
            self.connect()
            if not self.sock:
                return None
        try:
            self.sock.sendall(struct.pack('<I', len(frame_bytes)))
            self.sock.sendall(frame_bytes)
            hdr = self._recv_n(4)
            if not hdr:
                self.sock.close()
                self.sock = None
                return None
            (length,) = struct.unpack('<I', hdr)
            resp = self._recv_n(length)
            return resp
        except Exception as e:
            print("Network error (audio):", e)
            try:
                if self.sock:
                    self.sock.close()
            except:
                pass
            self.sock = None
            return None

    def _recv_n(self, n):
        data = b''
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                return None
            data += chunk
        return data

    def run(self):
        while not shutdown.is_set():
            try:
                frame = to_send_q.get(timeout=0.1)
            except queue.Empty:
                continue
            resp = self.send_frame(frame)
            if resp:
                try:
                    to_play_q.put(resp, block=False)
                except queue.Full:
                    pass
            else:
                # on failure return silence same length
                try:
                    to_play_q.put(b'\x00' * len(frame), block=False)
                except queue.Full:
                    pass

    def send_cmd(self, cmd):
        try:
            with socket.create_connection(('127.0.0.1', CTRL_PORT), timeout=1) as s:
                s.sendall(cmd.encode('utf-8'))
                resp = s.recv(1024)
                return resp
        except Exception as e:
            print("Control socket error:", e)
            return None

def main():
    out_idx, out_name = find_output_device()
    if out_idx is None:
        print("Could not auto-find VB-Cable. Run devices_list.py and set the device index manually.")
        out_idx = int(input("Enter output device index (from devices_list.py): "))

    client = InferenceClient()
    client.start()

    in_stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=CHANNELS,
                               blocksize=FRAME_SAMPLES, dtype='float32',
                               callback=capture_callback)
    out_stream = sd.OutputStream(samplerate=SAMPLE_RATE, channels=CHANNELS,
                                 blocksize=FRAME_SAMPLES, dtype='float32',
                                 callback=playback_callback, device=out_idx)
    in_stream.start()
    out_stream.start()
    print("Audio streams started. Type ENTER to toggle preset. Type 'q' + ENTER to quit.")

    global current_preset
    try:
        while True:
            cmd = input().strip().lower()
            if cmd == 'q':
                break
            # toggle
            current_preset = 'female_voice' if current_preset == 'american_accent' else 'american_accent'
            print("Switching preset to:", current_preset)
            resp = client.send_cmd(f"SET_PRESET:{current_preset}")
            print("Server response:", resp)
    except KeyboardInterrupt:
        pass
    finally:
        print("Stopping...")
        shutdown.set()
        in_stream.stop()
        out_stream.stop()
        time.sleep(0.2)

if __name__ == "__main__":
    main()
