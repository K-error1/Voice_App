# devices_list.py
import sounddevice as sd

devices = sd.query_devices()
for idx, dev in enumerate(devices):
    print(idx, "|", dev['name'], "| in:", dev['max_input_channels'], "out:", dev['max_output_channels'])

print("\nDefault devices (input_index, output_index):", sd.default.device)
print("Default samplerate:", sd.query_devices(sd.default.device[0])['default_samplerate'])
