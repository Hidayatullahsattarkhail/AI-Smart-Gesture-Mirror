from PyQt6.QtWidgets import QLabel, QVBoxLayout
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont
from ui.draggable_widget import DraggableWidget


class NewsWidget(DraggableWidget):
    def __init__(self, news_service, parent=None):
        super().__init__(parent)
        self.news_service = news_service
        self.setFixedSize(450, 120)

        layout = QVBoxLayout()
        layout.setContentsMargins(20, 15, 20, 15)
        layout.setSpacing(8)

        self.headlines = []
        self.current_index = 0

        # Header
        header = QLabel("TODAY'S BIG NEWS")
        header.setAlignment(Qt.AlignmentFlag.AlignLeft)
        header.setStyleSheet("color: #FFD700; font-size: 11pt; font-weight: bold; letter-spacing: 2px;")
        layout.addWidget(header)

        # News label
        self.news_label = QLabel("Loading News...")
        self.news_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.news_label.setFont(QFont("Helvetica", 13))
        self.news_label.setStyleSheet("color: white; background: transparent; padding-top: 5px;")
        self.news_label.setWordWrap(True)
        self.news_label.setMaximumHeight(70)
        layout.addWidget(self.news_label)

        self.setLayout(layout)

        # Rotate headlines every 10 seconds. Data refresh is driven by the
        # service (background thread) and UIManager's periodic refresh.
        self.scroll_timer = QTimer(self)
        self.scroll_timer.timeout.connect(self.scroll_news)
        self.scroll_timer.start(10000)

        self.news_service.updated.connect(self._set_headlines)
        self.fetch_news()

    def fetch_news(self):
        """Render cached headlines and ask the service to refresh if stale (non-blocking)."""
        self._set_headlines(self.news_service.get_headlines())

    def _set_headlines(self, headlines):
        headlines = list(headlines) if headlines else ["No news available"]
        if headlines == self.headlines:
            return  # Nothing changed; keep rotating where we were.
        self.headlines = headlines
        self.current_index = 0
        self.scroll_news()

    def scroll_news(self):
        """Show the next headline."""
        if self.headlines:
            self.news_label.setText(self.headlines[self.current_index])
            self.current_index = (self.current_index + 1) % len(self.headlines)
