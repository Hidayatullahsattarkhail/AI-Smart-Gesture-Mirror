from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt, QPoint, pyqtSignal
from PyQt6.QtGui import QPainter, QColor, QPen


class DraggableWidget(QWidget):
    """Base class for widgets that can be dragged with the virtual cursor."""

    # Emitted once when a drag finishes (not on every frame), with the final position.
    position_changed = pyqtSignal(int, int)
    drag_started = pyqtSignal()
    drag_ended = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setMouseTracking(True)

        self.is_dragging = False
        self.drag_offset = QPoint(0, 0)
        self.original_position = QPoint(0, 0)

        self.is_resizing = False
        self.resize_edge = None
        self.resize_margin = 20
        self.min_width = 200
        self.min_height = 100
        self.drag_start_pos = QPoint()
        self.original_size = self.size()

        self.setStyleSheet("""
            QWidget {
                background-color: rgba(0, 0, 0, 180);
                border-radius: 10px;
                border: 1px solid rgba(255, 255, 255, 30);
            }
            QWidget:hover {
                border: 1px solid rgba(255, 255, 255, 100);
            }
        """)

    # ------------------------------------------------------------ mouse (resize)
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._is_on_resize_edge(event.pos()):
            self.is_resizing = True
            self.drag_start_pos = event.globalPosition().toPoint()
            self.original_size = self.size()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pos = event.pos()
        if self.is_resizing:
            delta = event.globalPosition().toPoint() - self.drag_start_pos
            new_width, new_height = self.width(), self.height()
            if self.resize_edge in ('right', 'bottom_right'):
                new_width = max(self.min_width, self.original_size.width() + delta.x())
            if self.resize_edge in ('bottom', 'bottom_right'):
                new_height = max(self.min_height, self.original_size.height() + delta.y())
            self.resize(new_width, new_height)
            event.accept()
        elif not self.is_dragging:
            edge = self._get_resize_edge(pos)
            cursors = {
                'bottom_right': Qt.CursorShape.SizeFDiagCursor,
                'right': Qt.CursorShape.SizeHorCursor,
                'bottom': Qt.CursorShape.SizeVerCursor,
            }
            self.setCursor(cursors.get(edge, Qt.CursorShape.ArrowCursor))
            self.resize_edge = edge
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.is_resizing:
            self.is_resizing = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def _get_resize_edge(self, pos):
        w, h, m = self.width(), self.height(), self.resize_margin
        on_right = w - m <= pos.x() <= w
        on_bottom = h - m <= pos.y() <= h
        if on_right and on_bottom:
            return 'bottom_right'
        if on_right:
            return 'right'
        if on_bottom:
            return 'bottom'
        return None

    def _is_on_resize_edge(self, pos):
        return self._get_resize_edge(pos) is not None

    # ------------------------------------------------------------ position
    def set_position(self, x, y):
        self.move(int(x), int(y))
        self.original_position = QPoint(int(x), int(y))

    def get_position(self):
        return self.pos()

    # ------------------------------------------------------------ gesture drag
    def start_drag(self, cursor_x, cursor_y):
        if not self.is_dragging:
            self.is_dragging = True
            widget_pos = self.pos()
            self.drag_offset = QPoint(cursor_x - widget_pos.x(), cursor_y - widget_pos.y())
            self.drag_started.emit()
            self.update()

    def update_drag(self, cursor_x, cursor_y):
        if not self.is_dragging:
            return
        new_x = cursor_x - self.drag_offset.x()
        new_y = cursor_y - self.drag_offset.y()

        parent = self.parentWidget()
        if parent:
            new_x = max(0, min(new_x, parent.width() - self.width()))
            new_y = max(0, min(new_y, parent.height() - self.height()))

        self.move(new_x, new_y)

    def end_drag(self):
        if self.is_dragging:
            self.is_dragging = False
            self.drag_ended.emit()
            pos = self.pos()
            if pos != self.original_position:
                self.original_position = pos
                self.position_changed.emit(pos.x(), pos.y())
            self.update()

    def contains_point(self, x, y):
        """True if (x, y) in parent coordinates is inside this *visible* widget."""
        if not self.isVisible():
            return False
        return self.geometry().contains(int(x), int(y))

    # ------------------------------------------------------------ paint
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Resize handle
        painter.setPen(QPen(QColor(255, 255, 255, 100), 2))
        w, h = self.width(), self.height()
        painter.drawLine(w - 15, h - 5, w - 5, h - 15)
        painter.drawLine(w - 10, h - 5, w - 5, h - 10)

        # Glow while dragging
        if self.is_dragging:
            painter.setPen(QPen(QColor(255, 255, 255, 160), 2))
            painter.drawRoundedRect(1, 1, w - 2, h - 2, 10, 10)
