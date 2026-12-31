"""Colours, style sheet and the drawn icons."""
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF

BG, SIDE, PANEL, RAISED, LINE, EDGE = "#131519", "#181b20", "#1c1f25", "#282c34", "#3b414c", "#262a32"
TEXT, DIM, FAINT, ACCENT, INK = "#ebe9e4", "#a6abb5", "#717783", "#f2b35d", "#1b1408"
BAD, GOOD, SOFT, SOFT_TEXT = "#f58a7c", "#7fcf9a", "#43361f", "#ffe3b8"

QSS = f"""
* {{ font-size: 13px; }}
QWidget {{ color: {TEXT}; }}
QMainWindow, QDialog, QMessageBox {{ background: {BG}; }}
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-size: 21px; font-weight: 600; }}
QLabel[role="head"] {{ font-size: 14px; font-weight: 600; }}
QLabel[role="big"] {{ font-size: 16px; font-weight: 600; }}
QLabel[role="dim"] {{ color: {DIM}; }}
QLabel[role="bad"] {{ color: {BAD}; }}
QLabel[role="good"] {{ color: {GOOD}; }}
QLabel[role="warn"] {{ color: {ACCENT}; }}
QLabel[role="note"] {{ color: {DIM}; font-size: 12px; }}
QLabel[role="code"] {{ background: {BG}; border: 1px solid {EDGE}; border-radius: 6px; padding: 8px; font-family: monospace; font-size: 12px; }}
QFrame[role="panel"] {{ background: {PANEL}; border: 1px solid {EDGE}; border-radius: 10px; }}
QFrame[role="banner"] {{ background: #33291a; border: 1px solid #5c4726; border-radius: 10px; }}
QFrame[role="record"] {{ background: {BG}; border: 2px dashed {LINE}; border-radius: 8px; }}
QFrame[role="record"]:focus, QLabel[role="record"]:focus {{ border-color: {ACCENT}; }}
QLabel[role="record"] {{ background: {BG}; border: 2px dashed {LINE}; border-radius: 8px; color: {DIM}; }}
QFrame[role="record"][on="true"] {{ border: 2px solid {BAD}; }}
QFrame#side {{ background: {SIDE}; border: none; border-right: 1px solid {EDGE}; }}
QFrame#foot {{ background: {SIDE}; border: none; border-top: 1px solid {EDGE}; }}
QScrollArea, QScrollArea > QWidget > QWidget#scrolled {{ background: transparent; border: none; }}
QPushButton, QToolButton {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 7px; padding: 5px 12px; }}
QPushButton:hover, QToolButton:hover {{ background: #323741; border-color: #4a515e; }}
QPushButton:pressed, QToolButton:pressed {{ background: {LINE}; }}
QPushButton:focus, QToolButton:focus {{ border: 1px solid {ACCENT}; }}
QPushButton:checked, QToolButton:checked {{ background: {SOFT}; border-color: {ACCENT}; color: {SOFT_TEXT}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {FAINT}; background: {PANEL}; border-color: {RAISED}; }}
QPushButton:checked:disabled, QToolButton:checked:disabled {{ border-color: {LINE}; background: {RAISED}; }}
QPushButton[role="main"] {{ background: {ACCENT}; color: {INK}; border-color: {ACCENT}; font-weight: 600; }}
QPushButton[role="main"]:hover {{ background: #ffc677; }}
QPushButton[role="main"]:pressed {{ background: #d99b48; }}
QPushButton[role="main"]:focus {{ border: 2px solid #ffffff; padding: 4px 11px; }}
QPushButton[role="main"]:disabled {{ background: {PANEL}; color: {FAINT}; border-color: {RAISED}; }}
QPushButton[role="flat"], QToolButton[role="flat"] {{ background: transparent; border-color: transparent; padding: 5px 8px; }}
QPushButton[role="flat"]:hover, QToolButton[role="flat"]:hover {{ background: {RAISED}; }}
QPushButton[role="flat"]:focus, QToolButton[role="flat"]:focus {{ border-color: {ACCENT}; }}
QPushButton[role="flat"]:disabled, QToolButton[role="flat"]:disabled {{ background: transparent; border-color: transparent; }}
QPushButton[role="seg"] {{ border-radius: 7px; padding: 5px 14px; background: transparent; border-color: transparent; color: {DIM}; }}
QPushButton[role="seg"]:hover {{ color: {TEXT}; background: {RAISED}; }}
QPushButton[role="seg"]:checked {{ background: {SOFT}; color: {SOFT_TEXT}; border-color: transparent; font-weight: 600; }}
QPushButton[role="seg"]:focus {{ border-color: {ACCENT}; }}
QFrame[role="segs"] {{ background: {BG}; border: 1px solid {EDGE}; border-radius: 9px; }}
QToolButton::menu-indicator, QPushButton::menu-indicator {{ image: none; width: 0; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit {{ background: {BG}; border: 1px solid {LINE}; border-radius: 7px;
    padding: 4px 8px; selection-background-color: {ACCENT}; selection-color: {INK}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {ACCENT}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{ color: {FAINT}; border-color: {RAISED}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url(@down@); width: 10px; height: 10px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    border: none; background: transparent; width: 16px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url(@up@); width: 8px; height: 8px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url(@down@); width: 8px; height: 8px; }}
QComboBox QAbstractItemView, QMenu {{ background: {PANEL}; border: 1px solid {LINE};
    selection-background-color: {SOFT}; selection-color: {SOFT_TEXT}; }}
QMenu {{ padding: 4px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 5px; }}
QMenu::item:selected {{ background: {SOFT}; }}
QMenu::item:disabled {{ color: {FAINT}; }}
QMenu::separator {{ height: 1px; background: {EDGE}; margin: 4px 8px; }}
QListWidget, QTreeWidget, QTableWidget {{ background: {BG}; border: 1px solid {EDGE}; border-radius: 8px;
    outline: none; gridline-color: {EDGE}; }}
QListWidget:focus, QTreeWidget:focus, QTableWidget:focus {{ border-color: {ACCENT}; }}
QListWidget::item, QTreeWidget::item {{ padding: 5px 8px; border-radius: 5px; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {RAISED}; }}
QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected {{ background: {SOFT}; color: {SOFT_TEXT}; }}
QListWidget:disabled, QTreeWidget:disabled, QTableWidget:disabled {{ color: {FAINT}; }}
QListWidget#nav {{ background: transparent; border: none; border-radius: 0; font-size: 14px; }}
QListWidget#nav::item {{ padding: 9px 10px; margin: 1px 8px; border-radius: 7px; border: 1px solid transparent; color: {DIM}; }}
QListWidget#nav::item:selected {{ color: {SOFT_TEXT}; }}
QListWidget#nav::item:selected:active:focus {{ border-color: {ACCENT}; }}
QListWidget#picks {{ background: transparent; border-color: transparent; }}
QListWidget#picks:focus {{ border-color: {ACCENT}; }}
QListWidget#picks::item {{ background: {RAISED}; margin: 2px; padding: 5px 10px; border-radius: 6px; }}
QListWidget#picks::item:hover {{ background: {LINE}; }}
QListWidget#picks::item:selected {{ background: {SOFT}; }}
QTableCornerButton::section {{ background: {PANEL}; border: none; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section:horizontal {{ text-align: left; }}
QHeaderView::section {{ background: {PANEL}; color: {DIM}; border: none; padding: 5px 8px; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {DIM}; padding: 6px 11px; border-bottom: 2px solid transparent; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom-color: {ACCENT}; }}
QTabBar::tab:focus {{ color: {ACCENT}; }}
QTabBar::tab:disabled {{ color: {FAINT}; }}
QSlider::groove:horizontal {{ height: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
QSlider::handle:horizontal:hover {{ background: #ffffff; }}
QSlider::handle:horizontal:focus {{ background: {ACCENT}; border: 2px solid #ffffff; width: 12px; height: 12px; margin: -6px 0; border-radius: 8px; }}
QSlider::sub-page:horizontal:disabled {{ background: {LINE}; }}
QSlider::handle:horizontal:disabled {{ background: #5a5e68; }}
QCheckBox {{ spacing: 8px; padding: 2px; border: 1px solid transparent; border-radius: 4px; }}
QCheckBox:focus {{ border-color: {ACCENT}; }}
QCheckBox:disabled {{ color: {FAINT}; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid #757b87; border-radius: 4px; background: {BG}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url(@tick@); }}
QCheckBox::indicator:checked:disabled {{ background: {FAINT}; border-color: {FAINT}; }}
QProgressBar {{ background: {BG}; border: 1px solid {LINE}; border-radius: 5px; height: 10px; text-align: center; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 5px; min-height: 24px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {LINE}; border-radius: 5px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE}; padding: 4px; }}
"""

# Line drawings on a 24 x 24 grid: a list of points is a line, 4 numbers + "r" a box, 3 numbers + "c" a circle.
ICONS = {
    "Lighting": [("c", 12, 10, 5.5), [(9.5, 18.5), (14.5, 18.5)], [(10.5, 21.5), (13.5, 21.5)], [(12, 1), (12, 2)],
                 [(3, 10), (4, 10)], [(20, 10), (21, 10)], [(5.6, 3.6), (6.2, 4.2)], [(18.4, 3.6), (17.8, 4.2)]],
    "Keys": [("r", 2, 5.5, 20, 13, 2.5), [(6, 10), (6.2, 10)], [(10, 10), (10.2, 10)], [(14, 10), (14.2, 10)],
             [(18, 10), (18.2, 10)], [(8, 14.5), (16, 14.5)]],
    "Macros": [("c", 5.5, 12, 2.8), [(11, 6), (21, 6)], [(11, 12), (21, 12)], [(11, 18), (21, 18)]],
    "Screen": [("r", 2.5, 4.5, 19, 12.5, 2.5), [(10.2, 8), (14.6, 10.75), (10.2, 13.5), (10.2, 8)], [(8, 20.5), (16, 20.5)]],
    "Live": [[(2, 12), (6, 12), (9, 4.5), (14, 19.5), (17, 12), (22, 12)]],
    "Games": [[(7.5, 7), (16.5, 7), (20, 9), (21.8, 15), (20.6, 18), (18, 17.6), (15.6, 14.6), (8.4, 14.6), (6, 17.6),
               (3.4, 18), (2.2, 15), (4, 9), (7.5, 7)], [(8.2, 9.2), (8.2, 12.2)], [(6.7, 10.7), (9.7, 10.7)],
              ("c", 15.8, 10.7, .9)],
    "Profiles": [[(12, 3), (21, 8), (12, 13), (3, 8), (12, 3)], [(3, 12.4), (12, 17.4), (21, 12.4)],
                 [(3, 16.6), (12, 21.6), (21, 16.6)]],
    "Settings": [[(3, 6), (21, 6)], [(3, 12), (21, 12)], [(3, 18), (21, 18)], ("d", 15.5, 6, 2.6), ("d", 8, 12, 2.6),
                 ("d", 14, 18, 2.6)],
    "undo": [[(8, 4), (3.5, 8.5), (8, 13)], [(4, 8.5), (15, 8.5), (19, 11), (20, 14.5), (18.6, 18), (15, 19.5), (9, 19.5)]],
    "redo": [[(16, 4), (20.5, 8.5), (16, 13)], [(20, 8.5), (9, 8.5), (5, 11), (4, 14.5), (5.4, 18), (9, 19.5), (15, 19.5)]],
    "select": [[(5, 3), (5, 18), (9, 14.5), (11.8, 20.5), (14.4, 19.3), (11.6, 13.4), (17, 13), (5, 3)]],
    "brush": [[(20.5, 3.5), (11, 13)], [(11, 13), (7.5, 13.5), (5.6, 16), (5, 19.5), (3, 20.8), (8, 20.9), (11, 19), (12, 16.2), (11, 13)]],
    "fill": [[(11, 3), (19.5, 11.5), (11.5, 19.5), (3.5, 11.5), (11, 4)], [(4, 12), (19, 12)], [(21, 16), (21.6, 19), (20.4, 19), (21, 16)]],
    "row": [("r", 2.5, 9, 5, 6, 1), ("r", 9.5, 9, 5, 6, 1), ("r", 16.5, 9, 5, 6, 1), [(3, 4.5), (21, 4.5)], [(3, 19.5), (21, 19.5)]],
    "gradient": [("r", 3, 4, 18, 16, 2.5), [(8, 4.5), (8, 19.5)], [(12, 4.5), (12, 19.5)], [(15, 4.5), (15, 19.5)],
                 [(17, 4.5), (17, 19.5)], [(19, 5), (19, 19)]],
    "pick": [[(14.5, 5.5), (18.5, 9.5)], [(13, 7), (17, 11)], [(14, 8), (5.5, 16.5), (4, 20), (7.5, 18.5), (16, 10)],
             [(16.5, 7.5), (19, 5)]],
    "erase": [[(9, 19.5), (4, 14.5), (14, 4.5), (20.5, 11), (12, 19.5), (9, 19.5)], [(8.8, 9.7), (15.3, 16.2)], [(9, 20.5), (21, 20.5)]],
    "play": [[(8, 5), (18.5, 12), (8, 19), (8, 5)]],
    "pause": [[(8.5, 5.5), (8.5, 18.5)], [(15.5, 5.5), (15.5, 18.5)]],
    "left": [[(5, 9), (3, 14.5), (8.5, 16)], [(3.4, 14.4), (7, 8), (13, 6), (18.5, 8.4), (21, 14)]],
    "right": [[(19, 9), (21, 14.5), (15.5, 16)], [(20.6, 14.4), (17, 8), (11, 6), (5.5, 8.4), (3, 14)]],
    "flip_h": [[(12, 3), (12, 21)], [(9, 6.5), (3, 17.5), (9, 17.5), (9, 6.5)], [(15, 6.5), (21, 17.5), (15, 17.5), (15, 6.5)]],
    "flip_v": [[(3, 12), (21, 12)], [(6.5, 9), (17.5, 3), (17.5, 9), (6.5, 9)], [(6.5, 15), (17.5, 21), (17.5, 15), (6.5, 15)]],
    "up": [[(6, 14.5), (12, 8.5), (18, 14.5)]],
    "down": [[(6, 9.5), (12, 15.5), (18, 9.5)]],
    "picture": [("r", 3, 4.5, 18, 15, 2.5), ("c", 8.2, 9.6, 1.6), [(3.5, 17), (9, 12.8), (12.5, 15.6), (16.5, 11), (20.6, 15.4)]],
}
_dir = None
_cache = {}


def draw(name, color=TEXT, size=20, ratio=2.0, width=1.7):
    pm = QPixmap(round(size * ratio), round(size * ratio))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size * ratio / 24, size * ratio / 24)
    p.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    for part in ICONS[name]:
        if isinstance(part, list):
            p.drawPolyline(QPolygonF([QPointF(*q) for q in part]))
        elif part[0] == "r":
            p.drawRoundedRect(QRectF(*part[1:5]), part[5], part[5])
        else:
            if part[0] == "d":      # a knob: covers the line under it
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
                p.setBrush(QColor("#000"))
                p.drawEllipse(QPointF(part[1], part[2]), part[3], part[3])
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(part[1], part[2]), part[3], part[3])
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def glyph(name):
    if name not in _cache:
        i = _cache[name] = QIcon()
        i.addPixmap(draw(name), QIcon.Mode.Normal, QIcon.State.Off)
        i.addPixmap(draw(name, SOFT_TEXT), QIcon.Mode.Normal, QIcon.State.On)
        i.addPixmap(draw(name, SOFT_TEXT), QIcon.Mode.Selected)
        i.addPixmap(draw(name, "#5d636e"), QIcon.Mode.Disabled)
    return _cache[name]


def _shape(name, points, color):
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(color), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPolyline(QPolygonF([QPointF(*q) for q in points]))
    p.end()
    path = Path(_dir.name) / f"{name}.png"
    pm.save(str(path))
    return path.as_posix()


def install(app):
    global _dir
    _dir = tempfile.TemporaryDirectory(prefix="f98-control-")   # style sheets need the arrows as files
    app.setStyle("Fusion")
    pal = QPalette()
    role = QPalette.ColorRole
    for r, c in ((role.Window, BG), (role.Base, BG), (role.Button, RAISED), (role.Text, TEXT), (role.WindowText, TEXT),
                 (role.ButtonText, TEXT), (role.Highlight, ACCENT), (role.HighlightedText, INK),
                 (role.PlaceholderText, "#868c98"), (role.ToolTipBase, RAISED), (role.ToolTipText, TEXT),
                 (role.AlternateBase, PANEL)):
        pal.setColor(r, QColor(c))
    app.setPalette(pal)
    qss = QSS
    for name, pts, c in (("down", [(6, 11), (16, 21), (26, 11)], DIM), ("up", [(6, 21), (16, 11), (26, 21)], DIM),
                         ("tick", [(6, 17), (13, 24), (26, 9)], INK)):
        qss = qss.replace(f"@{name}@", _shape(name, pts, c))
    app.setStyleSheet(qss)
    app.setWindowIcon(icon())


def icon(on=True):
    """The app's own icon: a keyboard with its little screen."""
    pm = QPixmap(128, 128)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(2, 2)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(RAISED))
    p.drawRoundedRect(QRectF(2, 10, 60, 44), 9, 9)
    p.setBrush(QColor(ACCENT if on else "#7d818b"))
    p.drawRoundedRect(QRectF(41, 17, 14, 9), 2.5, 2.5)
    for i, c in enumerate(("#f0796b", "#b58cf0", None, "#6fb7f2", "#7fcf9a", "#f2b35d")):
        if c:
            p.setBrush(QColor(c if on else "#5d636e"))
            p.drawRoundedRect(QRectF(9 + (i % 3) * 16, 17 + (i // 3) * 16, 14, 13 if i > 2 else 9), 3, 3)
    p.end()
    return QIcon(pm)


ICON_SIZE = QSize(18, 18)
