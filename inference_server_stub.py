# inference_server_stub.py
import socket
import struct
import threading

AUDIO_PORT = 50007
CTRL_PORT = 50008

# current_preset will be modified by control connection
current_preset = "american_accent"
preset_lock = threading.Lock()

def process_frame(pcm_bytes):
    # For the prototype: do nothing — pass-through.
    # Later you'll replace this with real model inference.
    with preset_lock:
        preset = current_preset
    # optionally, you can vary behavior by preset for testing; for now we pass through
    return pcm_bytes

def handle_audio_client(conn, addr):
    print("Audio client connected:", addr)
    try:
        while True:
            hdr = conn.recv(4)
            if not hdr:
                break
            (length,) = struct.unpack('<I', hdr)
            data = b''
            while len(data) < length:
                chunk = conn.recv(length - len(data))
                if not chunk:
                    break
                data += chunk
            if not data:
                break
            out = process_frame(data)
            conn.sendall(struct.pack('<I', len(out)))
            conn.sendall(out)
    except Exception as e:
        print("Audio client error:", e)
    finally:
        conn.close()
        print("Audio client disconnected:", addr)

def handle_ctrl_client(conn, addr):
    global current_preset
    print("Control client connected:", addr)
    try:
        data = conn.recv(1024).decode('utf-8').strip()
        print("Control message:", data)
        if data.startswith("SET_PRESET:"):
            _, p = data.split(":", 1)
            with preset_lock:
                current_preset = p.strip()
            conn.sendall(b"OK")
            print("Preset changed to:", current_preset)
        else:
            conn.sendall(b"UNKNOWN")
    except Exception as e:
        print("Control client error:", e)
    finally:
        conn.close()

def audio_server():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('127.0.0.1', AUDIO_PORT))
    s.listen(1)
    print("Audio server listening on", AUDIO_PORT)
    try:
        while True:
            conn, addr = s.accept()
            t = threading.Thread(target=handle_audio_client, args=(conn, addr), daemon=True)
            t.start()
    except KeyboardInterrupt:
        pass
    finally:
        s.close()

def ctrl_server():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('127.0.0.1', CTRL_PORT))
    s.listen(1)
    print("Control server listening on", CTRL_PORT)
    try:
        while True:
            conn, addr = s.accept()
            t = threading.Thread(target=handle_ctrl_client, args=(conn, addr), daemon=True)
            t.start()
    except KeyboardInterrupt:
        pass
    finally:
        s.close()

if __name__ == "__main__":
    threading.Thread(target=audio_server, daemon=True).start()
    threading.Thread(target=ctrl_server, daemon=True).start()
    print("Inference stub running. CTRL+C to stop.")
    try:
        while True:
            pass
    except KeyboardInterrupt:
        print("Shutting down.")
