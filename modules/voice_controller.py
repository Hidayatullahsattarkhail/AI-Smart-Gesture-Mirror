import json
import os
import queue
import shutil
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import requests

try:
    import pyaudio
    PYAUDIO_AVAILABLE = True
except ImportError:
    PYAUDIO_AVAILABLE = False

try:
    from vosk import Model, KaldiRecognizer, SetLogLevel
    VOSK_AVAILABLE = True
except ImportError:
    VOSK_AVAILABLE = False

try:
    import pyttsx3
    TTS_AVAILABLE = True
except ImportError:
    TTS_AVAILABLE = False


class VoiceController:
    """Offline speech recognition (VOSK) + text-to-speech (pyttsx3).

    Heavy work (model download/load, microphone open) happens on the listener
    thread so the UI appears immediately. TTS runs on a single worker thread
    fed by a queue, and the microphone input is ignored while the mirror is
    speaking so it does not hear itself.
    """

    DEFAULT_MODEL = "vosk-model-small-en-us-0.15"
    MODEL_URL = "https://alphacephei.com/vosk/models/{name}.zip"
    COMMAND_WAIT_SECONDS = 8      # how long "Hey Mirror" alone stays armed
    POST_SPEECH_MUTE_SECONDS = 0.4  # ignore mic briefly after TTS finishes

    def __init__(self, callback, config):
        self.callback = callback
        self.config = config
        voice_cfg = config.get('voice', {})

        # Audio configuration / Audio ki settings
        self.sample_rate = 16000
        self.chunk_size = 4000
        self.model_name = voice_cfg.get('model', self.DEFAULT_MODEL)

        configured = voice_cfg.get('wake_word', 'hey mirror').lower().strip()
        # Common VOSK mis-hearings of "hey mirror" are accepted too.
        self.wake_words = [configured] + [w for w in (
            'hey mirror', 'hi mirror', 'high mirror', 'hello mirror', 'a mirror', 'mirror'
        ) if w != configured]

        # Recognition state
        self.model = None
        self.recognizer = None
        self.running = False
        self.thread = None
        self.waiting_for_command = False
        self.waiting_since = 0.0

        # TTS state
        self.tts_queue = queue.Queue()
        self.tts_thread = None
        self.is_speaking = False
        self.speech_end_time = 0.0

        if not VOSK_AVAILABLE:
            print("VOSK not installed. Voice control disabled. (pip install vosk)")
        if not PYAUDIO_AVAILABLE:
            print("PyAudio not installed. Voice control disabled. (pip install pyaudio)")
        if not TTS_AVAILABLE:
            print("pyttsx3 not installed. Text-to-speech disabled. (pip install pyttsx3)")

    # ------------------------------------------------------------ lifecycle
    @property
    def recognition_available(self):
        return VOSK_AVAILABLE and PYAUDIO_AVAILABLE

    def start(self):
        """Start TTS worker and the listening thread (model loads in the background)."""
        if TTS_AVAILABLE and self.tts_thread is None:
            self.tts_thread = threading.Thread(target=self._tts_worker, daemon=True, name="TTSWorker")
            self.tts_thread.start()

        if not self.recognition_available:
            return

        self.running = True
        self.thread = threading.Thread(target=self._listen_loop, daemon=True, name="VoiceListener")
        self.thread.start()

    def stop(self):
        """Stop listening and speaking."""
        self.running = False
        if self.thread:
            self.thread.join(timeout=3)
        self.tts_queue.put(None)
        if self.tts_thread:
            self.tts_thread.join(timeout=3)

    # ------------------------------------------------------------ TTS
    def speak(self, text):
        """Queue text to be spoken (never blocks)."""
        if TTS_AVAILABLE and text:
            self.tts_queue.put(str(text))

    def _tts_worker(self):
        try:
            engine = pyttsx3.init()
            engine.setProperty('rate', 150)
        except Exception as e:
            print(f"TTS initialization failed: {e}")
            return

        while True:
            text = self.tts_queue.get()
            if text is None:
                break
            self.is_speaking = True
            try:
                engine.say(text)
                engine.runAndWait()
            except Exception as e:
                print(f"TTS error: {e}")
            finally:
                self.is_speaking = False
                self.speech_end_time = time.time()

    def _mic_muted(self):
        return self.is_speaking or (time.time() - self.speech_end_time) < self.POST_SPEECH_MUTE_SECONDS

    # ------------------------------------------------------------ VOSK model
    def _initialize_vosk(self):
        """Load the VOSK model, downloading it first if necessary."""
        model_path = Path(self.model_name)
        if not model_path.exists():
            print(f"Downloading {self.model_name} (about 40 MB)...")
            if not self._download_model(self.model_name):
                return False

        try:
            print("Loading VOSK model... (Please wait)")
            try:
                SetLogLevel(-1)  # quiet Kaldi's console spam
            except Exception:
                pass
            self.model = Model(str(model_path))
            self.recognizer = KaldiRecognizer(self.model, self.sample_rate)
            print("✅ VOSK Model Loaded Successfully")
            return True
        except Exception as e:
            print(f"Failed to load VOSK model: {e}")
            return False

    def _download_model(self, model_name):
        """Download and extract a VOSK model into the working directory."""
        url = self.MODEL_URL.format(name=model_name)
        tmp_dir = tempfile.mkdtemp(prefix="vosk_dl_")
        zip_path = os.path.join(tmp_dir, f"{model_name}.zip")
        try:
            with requests.get(url, stream=True, timeout=30) as response:
                response.raise_for_status()
                total = int(response.headers.get('content-length', 0))
                done = 0
                last_pct = -1
                with open(zip_path, 'wb') as f:
                    for chunk in response.iter_content(chunk_size=65536):
                        if not chunk:
                            continue
                        f.write(chunk)
                        done += len(chunk)
                        if total:
                            pct = done * 100 // total
                            if pct // 10 != last_pct // 10:
                                print(f"  ...{pct}%")
                                last_pct = pct

            if not zipfile.is_zipfile(zip_path):
                print("Downloaded file is not a valid zip; aborting.")
                return False

            print("Extracting model...")
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                # Refuse archives that try to escape the target directory.
                for member in zip_ref.namelist():
                    if member.startswith('/') or '..' in Path(member).parts:
                        print(f"Unsafe path in archive: {member}; aborting.")
                        return False
                zip_ref.extractall(tmp_dir)

            extracted = Path(tmp_dir) / model_name
            if not extracted.is_dir():
                print("Archive did not contain the expected model folder; aborting.")
                return False
            shutil.move(str(extracted), model_name)
            print("✅ Model downloaded")
            return True
        except Exception as e:
            print(f"Error downloading model: {e}")
            return False
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    # ------------------------------------------------------------ listening
    def _listen_loop(self):
        """Main listening loop using PyAudio and VOSK (runs on its own thread)."""
        if not self._initialize_vosk():
            print("Voice control disabled (no model).")
            return
        if not self.running:
            return

        p = pyaudio.PyAudio()
        try:
            stream = p.open(format=pyaudio.paInt16, channels=1, rate=self.sample_rate,
                            input=True, frames_per_buffer=self.chunk_size)
        except Exception as e:
            print(f"Could not open microphone: {e}")
            p.terminate()
            return

        print("🎤 Voice listening active... (say 'Hey Mirror')")
        needs_reset = False

        while self.running:
            try:
                data = stream.read(self.chunk_size, exception_on_overflow=False)

                # Don't listen to our own voice.
                if self._mic_muted():
                    needs_reset = True
                    continue
                if needs_reset:
                    self.recognizer.Reset()
                    needs_reset = False

                if self.recognizer.AcceptWaveform(data):
                    result = json.loads(self.recognizer.Result())
                    text = result.get('text', '').lower().strip()
                    if text:
                        print(f"Heard: {text}")
                        self._process_command(text)
            except Exception as e:
                print(f"Error in listen loop: {e}")
                time.sleep(1)

        try:
            stream.stop_stream()
            stream.close()
        finally:
            p.terminate()

    def _process_command(self, text):
        """Handle wake word detection and dispatch commands."""
        # 1. A bare "Hey Mirror" was said recently: this utterance is the command.
        if self.waiting_for_command:
            if time.time() - self.waiting_since <= self.COMMAND_WAIT_SECONDS:
                self.waiting_for_command = False
                self.callback('voice_command', {'text': text})
                return
            self.waiting_for_command = False  # timed out; fall through

        # 2. Wake word detection
        for ww in self.wake_words:
            if ww in text:
                command = text.replace(ww, '', 1).strip(' ,.')
                print(f"DEBUG: Wake word '{ww}' detected. Command: '{command}'")
                if command:
                    self.callback('voice_command', {'text': command})
                else:
                    self.speak("Yes? How can I help?")
                    self.waiting_for_command = True
                    self.waiting_since = time.time()
                return
