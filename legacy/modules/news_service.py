import threading
import time

import requests
from PyQt6.QtCore import QObject, pyqtSignal


class NewsService(QObject):
    """Fetches headlines from NewsAPI without blocking the UI thread.

    get_headlines() returns the cached list immediately and starts a
    background refresh if the cache is stale. The `updated` signal fires
    with the new list when the refresh completes.
    """

    updated = pyqtSignal(list)

    def __init__(self, config):
        super().__init__()
        self.config = config
        news_cfg = config.get('news', {})
        self.api_key = news_cfg.get('api_key', '')
        self.source = news_cfg.get('source', 'bbc-news')
        self.update_interval = news_cfg.get('update_interval_min', 30) * 60
        self.last_update = 0
        self.cached_headlines = []
        self._lock = threading.Lock()
        self._fetching = False

    # ------------------------------------------------------------------ API
    def get_headlines(self):
        """Non-blocking: return cached headlines and refresh if stale."""
        self.refresh()
        return self.cached_headlines or ["Loading news..."]

    def refresh(self, force=False):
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
        return not self.cached_headlines or (time.time() - self.last_update) > self.update_interval

    def _fetch_worker(self):
        try:
            self._fetch_news()
        finally:
            with self._lock:
                self._fetching = False
        self.updated.emit(list(self.cached_headlines))

    def _has_api_key(self):
        return bool(self.api_key) and not self.api_key.startswith('YOUR_')

    def _fetch_news(self):
        """Fetch news headlines from API (blocking)."""
        if not self._has_api_key():
            self.cached_headlines = ["API Key Required - Configure in config.json"]
            self.last_update = time.time()
            return

        try:
            url = "https://newsapi.org/v2/top-headlines"
            params = {'sources': self.source, 'apiKey': self.api_key}
            response = requests.get(url, params=params, timeout=5)
            if response.status_code == 200:
                data = response.json()
                headlines = [a.get('title') for a in data.get('articles', [])[:10] if a.get('title')]
                self.cached_headlines = headlines or ["No news available"]
            else:
                print(f"News service HTTP {response.status_code}: {response.text[:120]}")
                self.cached_headlines = ["News API Error"]
        except Exception as e:
            print(f"News service error: {e}")
            self.cached_headlines = ["News service offline"]
        self.last_update = time.time()
