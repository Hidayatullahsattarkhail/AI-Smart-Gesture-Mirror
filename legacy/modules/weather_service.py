import threading
import time

import requests
from PyQt6.QtCore import QObject, pyqtSignal


UNIT_SYMBOLS = {'metric': '°C', 'imperial': '°F', 'standard': 'K'}


class WeatherService(QObject):
    """Fetches weather from OpenWeatherMap without blocking the UI thread.

    get_current_weather() always returns immediately with cached data and,
    if the cache is stale, kicks off a background refresh. When the refresh
    finishes the `updated` signal fires with the new data so widgets can
    repaint. fetch_now() is the blocking variant for code that already runs
    off the UI thread (e.g. the command processor).
    """

    updated = pyqtSignal(dict)

    def __init__(self, config):
        super().__init__()
        self.config = config
        weather_cfg = config.get('weather', {})
        self.api_key = weather_cfg.get('api_key', '')
        self.city = weather_cfg.get('city', 'New York')
        self.units = weather_cfg.get('units', 'metric')
        self.unit_symbol = UNIT_SYMBOLS.get(self.units, '°')
        self.update_interval = weather_cfg.get('update_interval_min', 10) * 60
        self.last_update = 0
        self.cached_data = None
        self._lock = threading.Lock()
        self._fetching = False

    # ------------------------------------------------------------------ API
    def get_current_weather(self):
        """Non-blocking: return cached data (or a placeholder) and refresh if stale."""
        self.refresh()
        return self.cached_data or self._placeholder('Loading...')

    def fetch_now(self):
        """Blocking fetch. Only call this from a background thread."""
        if self._is_stale():
            self._fetch_weather()
        return self.cached_data or self._placeholder('Unavailable')

    def refresh(self, force=False):
        """Start a background fetch if the cache is stale (or force=True)."""
        if not force and not self._is_stale():
            return
        with self._lock:
            if self._fetching:
                return
            self._fetching = True
        threading.Thread(target=self._fetch_worker, daemon=True).start()

    # Kept for backwards compatibility with older callers.
    def update(self):
        self.refresh()

    # ------------------------------------------------------------ internals
    def _is_stale(self):
        return self.cached_data is None or (time.time() - self.last_update) > self.update_interval

    def _fetch_worker(self):
        try:
            self._fetch_weather()
        finally:
            with self._lock:
                self._fetching = False
        if self.cached_data:
            self.updated.emit(self.cached_data)

    def _placeholder(self, condition):
        return {'temp': '--', 'condition': condition, 'city': self.city, 'unit': self.unit_symbol}

    def _has_api_key(self):
        return bool(self.api_key) and not self.api_key.startswith('YOUR_')

    def _fetch_weather(self):
        """Fetch weather data from API (blocking)."""
        if not self._has_api_key():
            self.cached_data = self._placeholder('API Key Required')
            self.last_update = time.time()
            return

        try:
            url = "https://api.openweathermap.org/data/2.5/weather"
            params = {'q': self.city, 'appid': self.api_key, 'units': self.units}
            response = requests.get(url, params=params, timeout=5)
            if response.status_code == 200:
                data = response.json()
                self.cached_data = {
                    'temp': int(round(data['main']['temp'])),
                    'condition': data['weather'][0]['description'].title(),
                    'city': data.get('name', self.city),
                    'unit': self.unit_symbol,
                }
            else:
                print(f"Weather service HTTP {response.status_code}: {response.text[:120]}")
                self.cached_data = self._placeholder('Error')
        except Exception as e:
            print(f"Weather service error: {e}")
            self.cached_data = self._placeholder('Offline')
        self.last_update = time.time()
