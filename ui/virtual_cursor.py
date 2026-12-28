from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter, QColor, QPen, QBrush


class VirtualCursor(QWidget):
    """Small overlay widget that is moved around instead of repainting the
    whole screen on every camera frame. It never receives mouse events and
    must be kept above the other widgets with raise_()."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

        self.cursor_size = 40
        self.cursor_color = QColor(0, 255, 255, 200)     # Cyan
        self.cursor_outline = QColor(255, 255, 255, 255)  # White
        self.is_pinching = False

        # Big enough for the enlarged pinch state plus crosshair.
        self._box = int(self.cursor_size * 1.5) + 12
        self.setFixedSize(self._box, self._box)
        self.hide()

    def set_position(self, x, y):
        """Centre the cursor on (x, y) in parent coordinates."""
        self.move(int(x) - self._box // 2, int(y) - self._box // 2)

    def set_pinching(self, pinching):
        if self.is_pinching != pinching:
            self.is_pinching = pinching
            self.update()

    def show_cursor(self):
        if not self.isVisible():
            self.show()
            self.raise_()

    def hide_cursor(self):
        self.hide()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = cy = self._box // 2

        if self.is_pinching:
            size = int(self.cursor_size * 1.5)
            outline_color = QColor(255, 0, 0, 255)
            fill_color = QColor(255, 100, 100, 255)
        else:
            size = self.cursor_size
            outline_color = self.cursor_outline
            fill_color = self.cursor_color

        # Outer ring
        painter.setPen(QPen(outline_color, 4))
        painter.setBrush(QBrush(outline_color))
        painter.drawEllipse(cx - size // 2, cy - size // 2, size, size)

        # Inner disc
        painter.setPen(QPen(fill_color, 2))
        painter.setBrush(QBrush(fill_color))
        inner = size - 8
        painter.drawEllipse(cx - inner // 2, cy - inner // 2, inner, inner)

        # Centre dot
        painter.setBrush(QBrush(outline_color))
        dot = 8 if self.is_pinching else 6
        painter.drawEllipse(cx - dot // 2, cy - dot // 2, dot, dot)

        # Crosshair when not pinching
        if not self.is_pinching:
            painter.setPen(QPen(self.cursor_outline, 2))
            L = 15
            painter.drawLine(cx - L, cy, cx + L, cy)
            painter.drawLine(cx, cy - L, cx, cy + L)
