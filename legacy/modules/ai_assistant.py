"""AI assistant backend. Supports OpenAI, Google Gemini and a local Ollama server.

All calls are blocking network requests, so process_query() must be called from
a background thread (CommandProcessor does this), never from the Qt UI thread.
"""

try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False

try:
    from google import genai
    from google.genai import types as genai_types
    GOOGLE_AVAILABLE = True
except ImportError:
    GOOGLE_AVAILABLE = False

import requests


SYSTEM_PROMPT = (
    "You are Richard, a helpful smart mirror assistant. "
    "Answer directly and naturally in one or two short sentences, "
    "because your reply is read aloud and shown on a mirror. "
    "Do not say 'The AI says' or 'Here is the response'."
)

DEFAULT_MODELS = {
    'openai': 'gpt-4o-mini',
    'google': 'gemini-2.5-flash',
    'ollama': 'llama3',
}


class AIAssistant:
    def __init__(self, config):
        """Initialize AI Assistant / AI Assistant shuru karein"""
        self.config = config
        ai_cfg = config.get('ai', {})
        self.provider = ai_cfg.get('provider', 'openai')
        self.api_key = ai_cfg.get('api_key', '') or ''
        self.model_name = ai_cfg.get('model') or DEFAULT_MODELS.get(self.provider, '')
        self.ollama_url = ai_cfg.get('api_url', 'http://localhost:11434/api/generate')
        self.client = None

        if self.provider == 'ollama':
            # No key needed; availability is checked per request.
            self.client = True
            print(f"✅ Ollama backend selected ({self.model_name} at {self.ollama_url})")
            return

        if not self._has_api_key():
            print(f"⚠️ No API key for AI provider '{self.provider}' - AI Assistant disabled")
            return

        if self.provider == 'google':
            if not GOOGLE_AVAILABLE:
                print("⚠️ Google GenAI SDK not available - run: pip install google-genai")
                return
            try:
                self.client = genai.Client(api_key=self.api_key)
                print(f"✅ Google Gemini Initialized ({self.model_name})")
            except Exception as e:
                print(f"Google AI error: {e}")

        elif self.provider == 'openai':
            if not OPENAI_AVAILABLE:
                print("⚠️ OpenAI SDK not available - run: pip install openai")
                return
            try:
                self.client = OpenAI(api_key=self.api_key)
                print(f"✅ OpenAI Initialized ({self.model_name})")
            except Exception as e:
                print(f"AI Assistant initialization error: {e}")
        else:
            print(f"⚠️ Unknown AI provider '{self.provider}' (use openai, google or ollama)")

    def _has_api_key(self):
        return bool(self.api_key) and not self.api_key.startswith('YOUR_')

    @property
    def available(self):
        return self.client is not None

    def process_query(self, query, extra_context=None):
        """Process a user query (blocking). / User ka sawal hal karein"""
        if not self.client:
            return "AI Assistant not configured. Please add your API key."

        system_prompt = SYSTEM_PROMPT
        if extra_context:
            system_prompt = f"{SYSTEM_PROMPT}\n\nContext: {extra_context}"

        try:
            if self.provider == 'google':
                response = self.client.models.generate_content(
                    model=self.model_name,
                    contents=query,
                    config=genai_types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        max_output_tokens=200,
                        temperature=0.4,
                    ),
                )
                return (response.text or "").strip() or "I didn't get a response."

            if self.provider == 'openai':
                response = self.client.chat.completions.create(
                    model=self.model_name,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": query},
                    ],
                    max_tokens=200,
                    temperature=0.4,
                )
                return (response.choices[0].message.content or "").strip()

            if self.provider == 'ollama':
                payload = {
                    "model": self.model_name,
                    "system": system_prompt,
                    "prompt": query,
                    "stream": False,
                    "options": {"temperature": 0.2, "num_predict": 200},
                }
                try:
                    response = requests.post(self.ollama_url, json=payload, timeout=60)
                    response.raise_for_status()
                    data = response.json()
                    return (data.get("response") or "").strip() or "I didn't get a response."
                except requests.RequestException as e:
                    return f"Ollama connection error: {e}"

            return "AI provider not supported."
        except Exception as e:
            return f"Error: {e}"
