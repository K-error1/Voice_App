# backend_openai.py
"""
OpenAI backend wrapper for file-to-file voice conversion.

This file implements a simple file conversion using the OpenAI audio REST client.
It expects OPENAI_API_KEY to be set in the environment (or pass api_key when constructing).
"""

import os
import io
import time
from typing import Optional

# Install the official OpenAI Python package (instructions below).
try:
    import openai
except Exception as e:
    raise RuntimeError("openai package not installed. Run: pip install openai") from e

# NOTE: Model and endpoint choices may differ depending on OpenAI's current API.
# This code uses a generic file-based speech/tts approach and may require adjustments
# depending on the Realtime or TTS model names available to your account.

class OpenAIVoiceChanger:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY not provided")
        openai.api_key = self.api_key

    def convert_file(self, input_path: str, output_path: str, voice: str = "female"):
        """
        Convert an audio file to another voice using OpenAI audio TTS/voice API.
        This is a file-to-file flow: we read input audio, send it to OpenAI if the service
        supports direct voice conversion or we use a two-step (ASR -> TTS) approach.

        IMPORTANT: Depending on the OpenAI capabilities on your account, you may need to adapt
        this function to:
          - call a dedicated voice-conversion model endpoint (if available), OR
          - transcribe input (speech-to-text) then synthesize using TTS with target voice.
        """

        # Simple two-step approach (safe fallback): STT -> TTS
        # 1) Transcribe input audio to text
        with open(input_path, "rb") as f:
            audio_bytes = f.read()

        # Step 1: speech-to-text (transcription)
        # Use openai.Audio.transcriptions.create or similar depending on package version
        # (This example uses the typical pattern; adjust if your openai client differs.)
        try:
            transcription = openai.Audio.transcriptions.create(
                file=io.BytesIO(audio_bytes),
                model="gpt-4o-transcribe"  # placeholder - replace with available STT model
            )
            text = transcription["text"]
        except Exception as e:
            # If direct transcription call is unavailable, raise a helpful error
            raise RuntimeError("Transcription failed. Check your OpenAI model availability and API key.") from e

        # Step 2: synthesize the text using a TTS model/voice
        # Many accounts have separate TTS endpoints; adjust model/params to what's available
        try:
            # This is illustrative. Replace model/parameters with whichever TTS endpoint you have.
            tts_resp = openai.audio.speech.create(
                model="gpt-4o-mini-tts",  # placeholder TTS model name
                voice=voice,
                input=text
            )
            # The returned object may provide binary content or a streaming interface.
            # Here we try to handle a simple bytes response.
            audio_bytes_out = tts_resp.read() if hasattr(tts_resp, "read") else tts_resp
            # If tts_resp is a dict with 'audio' key:
            if isinstance(audio_bytes_out, dict) and "audio" in audio_bytes_out:
                audio_bytes_out = audio_bytes_out["audio"]
        except Exception as e:
            raise RuntimeError("TTS generation failed. Check model/voice availability.") from e

        # Write returned bytes to file
        if isinstance(audio_bytes_out, (bytes, bytearray)):
            with open(output_path, "wb") as out_f:
                out_f.write(audio_bytes_out)
        else:
            # If returned as a stream-like object
            try:
                with open(output_path, "wb") as out_f:
                    # tts_resp might be a streaming response with .iter_content or .read
                    if hasattr(tts_resp, "iter_bytes"):
                        for chunk in tts_resp.iter_bytes():
                            out_f.write(chunk)
                    elif hasattr(tts_resp, "read"):
                        out_f.write(tts_resp.read())
                    else:
                        raise RuntimeError("Unknown response type from TTS.")
            except Exception as e:
                raise RuntimeError("Failed saving TTS output.") from e
