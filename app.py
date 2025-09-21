# app.py
import os
import tkinter as tk
from tkinter import filedialog, messagebox
from backend_openai import OpenAIVoiceChanger

# -------------------------
# 1. Setup OpenAI Model Loader (file conversion)
# -------------------------
# This GUI will use OpenAI for converting audio files (file -> file).
# Make sure OPENAI_API_KEY is set in the environment before running the app.

class VoiceChangerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Voice Changer (OpenAI)")
        self.root.geometry("420x220")
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            messagebox.showwarning(
                "API key missing",
                "OPENAI_API_KEY is not set in environment. File conversion will fail until you set it."
            )
        self.vc = OpenAIVoiceChanger(api_key=api_key)

        self.input_file = None
        self.output_file = None
        self.current_preset = tk.StringVar(value="female")

        self.create_widgets()

    def create_widgets(self):
        frm = tk.Frame(self.root, padx=12, pady=12)
        frm.pack(fill="both", expand=True)

        tk.Label(frm, text="Input audio:").grid(row=0, column=0, sticky="w")
        self.input_label = tk.Label(frm, text="No file selected", anchor="w")
        self.input_label.grid(row=0, column=1, sticky="ew", padx=(8,0))
        tk.Button(frm, text="Browse", command=self.load_file).grid(row=0, column=2, padx=6)

        tk.Label(frm, text="Preset:").grid(row=1, column=0, sticky="w", pady=(8,0))
        presets = ["female", "american_accent"]
        preset_menu = tk.OptionMenu(frm, self.current_preset, *presets)
        preset_menu.grid(row=1, column=1, sticky="w", padx=(8,0), pady=(8,0))

        tk.Button(frm, text="Convert Voice (file)", command=self.convert_voice).grid(row=2, column=0, columnspan=3, pady=(12,0), sticky="ew")

        self.status_label = tk.Label(frm, text="Status: Idle", anchor="w")
        self.status_label.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(12,0))

        # layout stretch
        frm.columnconfigure(1, weight=1)

    def load_file(self):
        file_path = filedialog.askopenfilename(filetypes=[("Audio Files", "*.wav *.mp3 *.m4a *.flac")])
        if file_path:
            self.input_file = file_path
            self.input_label.config(text=os.path.basename(file_path))

    def convert_voice(self):
        if not self.input_file:
            messagebox.showerror("No input", "Choose an input audio file first.")
            return

        preset = self.current_preset.get()
        base, ext = os.path.splitext(os.path.basename(self.input_file))
        out_name = f"{base}_converted_{preset}.wav"
        out_path = os.path.join(os.path.dirname(self.input_file), out_name)

        try:
            self.status_label.config(text="Status: Converting...")
            self.root.update_idletasks()
            # synchronous file-to-file conversion via OpenAI wrapper
            self.vc.convert_file(self.input_file, out_path, voice=preset)
            self.status_label.config(text=f"Status: Done — saved: {out_name}")
            messagebox.showinfo("Conversion complete", f"Saved: {out_path}")
        except Exception as e:
            self.status_label.config(text="Status: Error")
            messagebox.showerror("Conversion failed", str(e))


if __name__ == "__main__":
    root = tk.Tk()
    app = VoiceChangerApp(root)
    root.mainloop()
