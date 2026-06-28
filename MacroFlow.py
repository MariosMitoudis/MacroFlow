"""
MacroFlow — Macro Sequencer
Requires: pip install pyautogui pynput PyQt6
"""

import os, sys, json, time, threading
os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")
os.environ.setdefault("QT_SCALE_FACTOR", "1")

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QListWidget, QPushButton, QLabel, QSpinBox, QDoubleSpinBox,
    QComboBox, QLineEdit, QGroupBox, QDialog, QDialogButtonBox,
    QFormLayout, QCheckBox, QMessageBox, QFileDialog, QFrame,
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject
from PyQt6.QtGui import QPainter, QPen, QColor , QIcon

try:
    import pyautogui, pynput
    pyautogui.FAILSAFE = False
    pyautogui.PAUSE = 0.01
    OK = True
except ImportError:
    OK = False

# ── Palette ────────────────────────────────────────────────────────────────────

C = {
    "bg": "#1a1b26", "surface": "#24283b", "border": "#414868",
    "accent": "#7aa2f7", "accent2": "#bb9af7", "text": "#c0caf5",
    "dim": "#565f89", "green": "#9ece6a", "red": "#f7768e", "yellow": "#e0af68",
}

STYLE = f"""
QMainWindow, QWidget {{ background:{C['bg']}; color:{C['text']}; font-family:'Segoe UI','Inter',sans-serif; font-size:13px; }}
QGroupBox {{ border:1px solid {C['border']}; border-radius:6px; margin-top:10px; padding:8px; font-weight:600; color:{C['accent']}; }}
QGroupBox::title {{ subcontrol-origin:margin; left:10px; padding:0 4px; }}
QListWidget {{ background:{C['surface']}; border:1px solid {C['border']}; border-radius:6px; padding:4px; outline:none; }}
QListWidget::item {{ padding:6px 8px; border-radius:4px; }}
QListWidget::item:selected {{ background:{C['accent']}; color:{C['bg']}; font-weight:600; }}
QListWidget::item:hover:!selected {{ background:{C['border']}; }}
QPushButton {{ background:{C['surface']}; color:{C['text']}; border:1px solid {C['border']}; border-radius:5px; padding:6px 14px; font-size:12px; }}
QPushButton:hover {{ background:{C['border']}; color:white; }}
QPushButton:pressed {{ background:{C['accent']}; color:{C['bg']}; }}
QPushButton:disabled {{ color:{C['dim']}; }}
QPushButton#run  {{ background:{C['accent']}; color:{C['bg']}; font-weight:700; font-size:13px; padding:8px; }}
QPushButton#run:hover {{ background:#89b4fa; }}
QPushButton#run:disabled {{ background:{C['border']}; color:{C['dim']}; }}
QPushButton#stop {{ background:{C['red']}; color:{C['bg']}; font-weight:700; font-size:13px; padding:8px; }}
QPushButton#stop:hover {{ background:#ff8fa3; }}
QPushButton#rec  {{ background:{C['yellow']}; color:{C['bg']}; font-weight:700; font-size:13px; padding:8px; }}
QPushButton#rec:hover {{ background:#f0c060; }}
QPushButton#rec_on {{ background:{C['red']}; color:white; font-weight:700; font-size:13px; padding:8px; border:2px solid #ff8fa3; }}
QSpinBox, QDoubleSpinBox, QComboBox, QLineEdit {{ background:{C['surface']}; color:{C['text']}; border:1px solid {C['border']}; border-radius:5px; padding:4px 8px; min-height:22px; }}
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QLineEdit:focus {{ border-color:{C['accent']}; }}
QComboBox::drop-down {{ border:none; }}
QComboBox QAbstractItemView {{ background:{C['surface']}; color:{C['text']}; selection-background-color:{C['accent']}; selection-color:{C['bg']}; border:1px solid {C['border']}; }}
QLabel {{ color:{C['text']}; }}
QCheckBox::indicator {{ width:15px; height:15px; border:1px solid {C['border']}; border-radius:3px; background:{C['surface']}; }}
QCheckBox::indicator:checked {{ background:{C['accent']}; border-color:{C['accent']}; }}
QDialog {{ background:{C['bg']}; }}
QDialogButtonBox QPushButton {{ min-width:80px; }}
"""

# ── Action helpers ─────────────────────────────────────────────────────────────

ACTION_TYPES = {
    "mouse_click":  "🖱  Mouse Click",
    "mouse_move":   "➡  Mouse Move",
    "mouse_scroll": "🔄  Mouse Scroll",
    "key_press":    "⌨  Key Press",
    "type_text":    "📝  Type Text",
    "delay":        "⏱  Delay",
}

def action_summary(a: dict) -> str:
    t = a.get("type", "")
    if t == "mouse_click":
        pos = "here" if a.get("current_pos") else f"({a.get('x',0)}, {a.get('y',0)})"
        return f"Click {a.get('button','left')} @ {pos}"
    if t == "mouse_move":   return f"Move to ({a.get('x',0)}, {a.get('y',0)})"
    if t == "mouse_scroll": return f"Scroll {a.get('direction','down')} × {a.get('amount',3)}"
    if t == "key_press":    return f"Press [{a.get('key','')}]"
    if t == "type_text":
        txt = a.get("text", "")
        return f'Type "{txt[:28]}{"…" if len(txt)>28 else ""}"'
    if t == "delay":        return f"Wait {a.get('ms',500)} ms"
    return "Unknown"

def pynput_key_name(key) -> str | None:
    try:
        if hasattr(key, "char") and key.char: return key.char
        if hasattr(key, "name") and key.name: return key.name
    except Exception: pass
    return None


# ── Macro runner ───────────────────────────────────────────────────────────────

class MacroRunner(QObject):
    step_started = pyqtSignal(int)
    loop_updated = pyqtSignal(int)
    finished     = pyqtSignal()
    error        = pyqtSignal(str)

    def __init__(self, actions, loops=1, loop_delay=0.0):
        super().__init__()
        self.actions, self.loops, self.loop_delay = actions, loops, loop_delay
        self._running = True

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._running = False

    def _run(self):
        if not OK:
            self.error.emit("pyautogui / pynput not installed."); return
        loop = 0
        while self._running:
            loop += 1
            if self.loops > 0 and loop > self.loops: break
            self.loop_updated.emit(loop)
            for idx, action in enumerate(self.actions):
                if not self._running: break
                self.step_started.emit(idx)
                try:
                    self._execute(action)
                except Exception as e:
                    self.error.emit(f"Step {idx+1} failed: {e}"); return
            if self._running and self.loop_delay > 0:
                time.sleep(self.loop_delay)
        self.finished.emit()

    def _execute(self, a):
        t = a.get("type")
        if t == "mouse_click":
            if not a.get("current_pos"): pyautogui.moveTo(a["x"], a["y"])
            pyautogui.click(button=a.get("button", "left"))
        elif t == "mouse_move":   pyautogui.moveTo(a["x"], a["y"])
        elif t == "mouse_scroll":
            amt = a.get("amount", 3)
            pyautogui.scroll(-amt if a.get("direction") == "down" else amt)
        elif t == "key_press":    pyautogui.press(a.get("key", "enter"))
        elif t == "type_text":    pyautogui.typewrite(a.get("text", ""), interval=0.03)
        elif t == "delay":        time.sleep(a.get("ms", 500) / 1000.0)


# ── Global hotkey listener ─────────────────────────────────────────────────────

class GlobalHotkeyListener(QObject):
    triggered = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._key, self._listener = "", None

    def set_key(self, key: str): self._key = key.lower()

    def start(self):
        if not OK: return
        if self._listener: self._listener.stop()
        self._listener = pynput.keyboard.Listener(on_press=self._on_press)
        self._listener.start()

    def stop(self):
        if self._listener: self._listener.stop(); self._listener = None

    def _on_press(self, key):
        name = pynput_key_name(key)
        if name and name.lower() == self._key: self.triggered.emit()


# ── Live recorder ──────────────────────────────────────────────────────────────

class Recorder(QObject):
    action_recorded = pyqtSignal(dict)
    stopped         = pyqtSignal()

    def __init__(self, stop_key: str):
        super().__init__()
        self.stop_key = stop_key.lower()
        self._last_t = self._kb = self._ms = None
        self._active = False

    def start(self):
        self._active = True
        self._last_t = time.time()
        self._kb = pynput.keyboard.Listener(on_press=self._on_key)
        self._ms = pynput.mouse.Listener(on_click=self._on_click, on_scroll=self._on_scroll)
        self._kb.start(); self._ms.start()

    def stop(self):
        if not self._active: return
        self._active = False
        for l in (self._kb, self._ms):
            if l: l.stop()
        self._kb = self._ms = None
        self.stopped.emit()

    def _gap(self):
        now = time.time()
        if self._last_t:
            ms = int((now - self._last_t) * 1000)
            if ms >= 500: self.action_recorded.emit({"type": "delay", "ms": ms})
        self._last_t = time.time()

    def _on_key(self, key):
        if not self._active: return
        name = pynput_key_name(key)
        if name and name.lower() == self.stop_key: self.stop(); return
        if name:
            self._gap()
            self.action_recorded.emit({"type": "key_press", "key": name})

    def _on_click(self, x, y, button, pressed):
        if not self._active or not pressed: return
        self._gap()
        self.action_recorded.emit({
            "type": "mouse_click", "x": int(x), "y": int(y),
            "button": button.name if hasattr(button, "name") else "left",
            "current_pos": False,
        })

    def _on_scroll(self, x, y, dx, dy):
        if not self._active: return
        self._gap()
        self.action_recorded.emit({
            "type": "mouse_scroll",
            "direction": "up" if dy > 0 else "down",
            "amount": max(1, abs(int(dy))),
        })


# ── Pick-position overlay ──────────────────────────────────────────────────────

class PickOverlay(QWidget):
    picked = pyqtSignal(int, int)

    def __init__(self, parent_dialog):
        super().__init__(None)
        self._dialog = parent_dialog
        self._mx = self._my = 0
        self._done = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(QApplication.primaryScreen().virtualGeometry())

        # Repaint timer (main thread) — pynput only writes coords
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self.update)

    def start(self):
        self.show(); self.raise_(); self.activateWindow()
        self._timer.start()

        self._move_l = pynput.mouse.Listener(on_move=lambda x, y: self._set_pos(int(x), int(y)))
        self._move_l.daemon = True; self._move_l.start()

        def on_click(x, y, button, pressed):
            if self._done or not pressed or button != pynput.mouse.Button.left: return
            if not pressed: return
            self._done = True
            self._cx, self._cy = int(x), int(y)
            QTimer.singleShot(0, self._finish)
            return False

        self._click_l = pynput.mouse.Listener(on_click=on_click)
        self._click_l.daemon = True; self._click_l.start()

    def _set_pos(self, x, y): self._mx, self._my = x, y

    def _finish(self):
        self._cleanup(); self.close()
        self.picked.emit(self._cx, self._cy)

    def _cancel(self):
        self._done = True; self._cleanup(); self.close()
        self._dialog.setEnabled(True)
        self._dialog.setWindowOpacity(1.0)
        self._dialog.raise_(); self._dialog.activateWindow()

    def _cleanup(self):
        self._timer.stop()
        for l in (self._move_l, self._click_l):
            try: l.stop()
            except: pass

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape: self._cancel()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 60))
        pen = QPen(QColor(C["accent"]), 1)
        pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawLine(self._mx, 0, self._mx, self.height())
        p.drawLine(0, self._my, self.width(), self._my)
        p.setPen(QColor("white"))
        p.drawText(self._mx + 14, self._my - 10,
                   f"({self._mx}, {self._my})  —  click to pick  •  Esc to cancel")


# ── Sequence list (keyboard shortcuts) ────────────────────────────────────────

class SequenceList(QListWidget):
    delete_requested  = pyqtSignal()
    move_up_requested = pyqtSignal()
    move_dn_requested = pyqtSignal()

    def keyPressEvent(self, e):
        k, mod = e.key(), e.modifiers()
        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_requested.emit(); return
        if mod == Qt.KeyboardModifier.ControlModifier:
            if k == Qt.Key.Key_Up:   self.move_up_requested.emit(); return
            if k == Qt.Key.Key_Down: self.move_dn_requested.emit(); return
        super().keyPressEvent(e)


# ── Hotkey capture field ───────────────────────────────────────────────────────

class HotkeyEdit(QLineEdit):
    hotkey_changed = pyqtSignal(str)

    def __init__(self, default="f6", parent=None):
        super().__init__(parent)
        self.setText(default.upper())
        self.setReadOnly(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setToolTip("Click here, then press a key")
        self.setStyleSheet(f"font-weight:bold; color:{C['accent2']}; font-size:13px;")

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta): return
        if Qt.Key.Key_F1 <= k <= Qt.Key.Key_F12: s = f"f{k - Qt.Key.Key_F1 + 1}"
        elif k == Qt.Key.Key_Space:   s = "space"
        elif k == Qt.Key.Key_Escape:  s = "esc"
        else: s = e.text().lower()
        if s: self.setText(s.upper()); self.hotkey_changed.emit(s)


# ── Action editor dialog ───────────────────────────────────────────────────────

class ActionDialog(QDialog):
    def __init__(self, action=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Step")
        self.setMinimumWidth(370)
        self.action = action or {"type": "mouse_click"}
        self._build_ui()
        self._load()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        self.form = QFormLayout()
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        self.form.setSpacing(8)

        self.type_combo = QComboBox()
        for key, label in ACTION_TYPES.items():
            self.type_combo.addItem(label, key)
        self.type_combo.currentIndexChanged.connect(self._refresh_fields)
        self.form.addRow("Type:", self.type_combo)

        # Pre-build all field widgets (shown/hidden per type)
        self.use_current_pos = QCheckBox("Use current cursor position")
        self.use_current_pos.toggled.connect(
            lambda checked: [w.setEnabled(not checked) for w in (self.x_spin, self.y_spin, self.pick_btn)]
        )
        self.x_spin     = QSpinBox();  self.x_spin.setRange(0, 9999)
        self.y_spin     = QSpinBox();  self.y_spin.setRange(0, 9999)
        self.pick_btn   = QPushButton("📍 Pick on screen")
        self.pick_btn.clicked.connect(self._pick_position)
        self.btn_combo  = QComboBox();  self.btn_combo.addItems(["left", "right", "middle"])
        self.scroll_dir = QComboBox();  self.scroll_dir.addItems(["down", "up"])
        self.scroll_amt = QSpinBox();   self.scroll_amt.setRange(1, 100); self.scroll_amt.setValue(3)
        self.key_edit   = QLineEdit();  self.key_edit.setPlaceholderText("e.g. enter, space, f5, a")
        self.text_edit  = QLineEdit();  self.text_edit.setPlaceholderText("Text to type…")
        self.delay_spin = QSpinBox();   self.delay_spin.setRange(1, 60000); self.delay_spin.setValue(500); self.delay_spin.setSuffix(" ms")

        layout.addLayout(self.form)

        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"background:{C['border']};")
        layout.addWidget(sep)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._save)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _refresh_fields(self):
        while self.form.rowCount() > 1:
            self.form.removeRow(1)
        t = self.type_combo.currentData()
        if t in ("mouse_click", "mouse_move"):
            if t == "mouse_click": self.form.addRow("", self.use_current_pos)
            self.form.addRow("X:", self.x_spin)
            self.form.addRow("Y:", self.y_spin)
            self.form.addRow("", self.pick_btn)
            if t == "mouse_click": self.form.addRow("Button:", self.btn_combo)
            # Sync enabled state with checkbox
            checked = self.use_current_pos.isChecked() if t == "mouse_click" else False
            for w in (self.x_spin, self.y_spin, self.pick_btn): w.setEnabled(not checked)
        elif t == "mouse_scroll":
            self.form.addRow("Direction:", self.scroll_dir)
            self.form.addRow("Amount:", self.scroll_amt)
        elif t == "key_press":  self.form.addRow("Key:", self.key_edit)
        elif t == "type_text":  self.form.addRow("Text:", self.text_edit)
        elif t == "delay":      self.form.addRow("Duration:", self.delay_spin)

    def _pick_position(self):
        if not OK:
            QMessageBox.warning(self, "Missing module", "pynput is required for screen picking."); return
        self.setWindowOpacity(0.0); self.setEnabled(False)
        overlay = PickOverlay(parent_dialog=self)
        overlay.picked.connect(self._apply_coords)
        overlay.start()

    def _apply_coords(self, x, y):
        self.x_spin.setValue(x); self.y_spin.setValue(y)
        self.setEnabled(True); self.setWindowOpacity(1.0)
        self.raise_(); self.activateWindow()

    def _load(self):
        t = self.action.get("type", "mouse_click")
        self.type_combo.setCurrentIndex(self.type_combo.findData(t))
        self._refresh_fields()
        if t in ("mouse_click", "mouse_move"):
            self.x_spin.setValue(self.action.get("x", 0))
            self.y_spin.setValue(self.action.get("y", 0))
            if t == "mouse_click":
                self.use_current_pos.setChecked(self.action.get("current_pos", False))
                self.btn_combo.setCurrentText(self.action.get("button", "left"))
        elif t == "mouse_scroll":
            self.scroll_dir.setCurrentText(self.action.get("direction", "down"))
            self.scroll_amt.setValue(self.action.get("amount", 3))
        elif t == "key_press":  self.key_edit.setText(self.action.get("key", ""))
        elif t == "type_text":  self.text_edit.setText(self.action.get("text", ""))
        elif t == "delay":      self.delay_spin.setValue(self.action.get("ms", 500))

    def _save(self):
        t = self.type_combo.currentData()
        a = {"type": t}
        if t == "mouse_click":
            a.update({"current_pos": self.use_current_pos.isChecked(),
                      "x": self.x_spin.value(), "y": self.y_spin.value(),
                      "button": self.btn_combo.currentText()})
        elif t == "mouse_move":
            a.update({"x": self.x_spin.value(), "y": self.y_spin.value()})
        elif t == "mouse_scroll":
            a.update({"direction": self.scroll_dir.currentText(), "amount": self.scroll_amt.value()})
        elif t == "key_press":  a["key"]  = self.key_edit.text().strip()
        elif t == "type_text":  a["text"] = self.text_edit.text()
        elif t == "delay":      a["ms"]   = self.delay_spin.value()
        self.action = a
        self.accept()


# ── Main window ────────────────────────────────────────────────────────────────

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MacroFlow")
        self.setMinimumSize(860, 560)
        self.actions       = []
        self.run_worker    = None
        self._is_recording = False
        self.recorder      = None

        self.run_listener = GlobalHotkeyListener()
        self.run_listener.set_key("f6"); self.run_listener.triggered.connect(self._toggle_run)
        self.run_listener.start()

        self.rec_listener = GlobalHotkeyListener()
        self.rec_listener.set_key("f9"); self.rec_listener.triggered.connect(self._toggle_recording)
        self.rec_listener.start()

        self._build_ui()

    def _build_ui(self):
        root = QWidget(); self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(12, 12, 12, 12); layout.setSpacing(12)
        layout.addLayout(self._left_panel(), 3)
        layout.addLayout(self._right_panel(), 2)

    def _left_panel(self):
        col = QVBoxLayout(); col.setSpacing(8)

        title = QLabel("Sequence")
        title.setStyleSheet(f"font-size:15px; font-weight:700; color:{C['accent']};")
        col.addWidget(title)

        self.list_widget = SequenceList()
        self.list_widget.doubleClicked.connect(self._edit_action)
        self.list_widget.delete_requested.connect(self._delete_action)
        self.list_widget.move_up_requested.connect(lambda: self._move(-1))
        self.list_widget.move_dn_requested.connect(lambda: self._move(1))
        col.addWidget(self.list_widget, 1)

        hint = QLabel("Ctrl+↑↓ reorder  •  Del to delete")
        hint.setStyleSheet(f"color:{C['dim']}; font-size:11px;")
        col.addWidget(hint)

        for row_items in [
            [("＋ Add", self._add_action), ("✎ Edit", self._edit_action),
             ("✕ Delete", self._delete_action), ("⧉ Dupe", self._dupe_action)],
            [("↑ Up", lambda: self._move(-1)), ("↓ Down", lambda: self._move(1)),
             ("🗑 Clear All", self._clear_all)],
        ]:
            row = QHBoxLayout(); row.setSpacing(6)
            for label, slot in row_items:
                b = QPushButton(label); b.clicked.connect(slot); row.addWidget(b)
            col.addLayout(row)

        return col

    def _right_panel(self):
        col = QVBoxLayout(); col.setSpacing(10)

        # Run settings
        run_group = QGroupBox("Run Settings")
        run_form  = QFormLayout(run_group); run_form.setSpacing(8)

        self.loops_spin = QSpinBox()
        self.loops_spin.setRange(0, 99999); self.loops_spin.setValue(1)
        self.loops_spin.setSpecialValueText("∞ Infinite")
        run_form.addRow("Repeat:", self.loops_spin)

        self.loop_delay_spin = QDoubleSpinBox()
        self.loop_delay_spin.setRange(0.0, 3600.0)
        self.loop_delay_spin.setSuffix(" s"); self.loop_delay_spin.setDecimals(1)
        run_form.addRow("Loop delay:", self.loop_delay_spin)

        self.run_hotkey_edit = HotkeyEdit("f6")
        self.run_hotkey_edit.hotkey_changed.connect(
            lambda k: (self.run_listener.set_key(k), self.run_listener.start(),
                       self._set_status(f"Run hotkey → [{k.upper()}]", C["accent"]))
        )
        run_form.addRow("Run hotkey:", self.run_hotkey_edit)
        col.addWidget(run_group)

        # Record settings
        rec_group = QGroupBox("Record from any app")
        rec_form  = QFormLayout(rec_group); rec_form.setSpacing(8)

        hint = QLabel("Press the record hotkey from any window to\nstart/stop capture. Gaps ≥ 500 ms → delay step.")
        hint.setStyleSheet(f"color:{C['dim']}; font-size:11px;"); hint.setWordWrap(True)
        rec_form.addRow(hint)

        self.rec_hotkey_edit = HotkeyEdit("f9")
        self.rec_hotkey_edit.hotkey_changed.connect(
            lambda k: (self.rec_listener.set_key(k), self.rec_listener.start())
        )
        rec_form.addRow("Record hotkey:", self.rec_hotkey_edit)

        self.record_btn = QPushButton("⏺  Start Recording")
        self.record_btn.setObjectName("rec")
        self.record_btn.clicked.connect(self._toggle_recording)
        rec_form.addRow(self.record_btn)
        col.addWidget(rec_group)

        # File I/O
        io_group = QGroupBox("File")
        io_row = QHBoxLayout(io_group); io_row.setSpacing(6)
        save_btn = QPushButton("💾 Save"); save_btn.clicked.connect(self._save_file)
        load_btn = QPushButton("📂 Load"); load_btn.clicked.connect(self._load_file)
        io_row.addWidget(save_btn); io_row.addWidget(load_btn)
        col.addWidget(io_group)

        # Status
        status_group = QGroupBox("Status")
        sl = QVBoxLayout(status_group)
        self.status_lbl = QLabel("Ready")
        self.status_lbl.setStyleSheet(f"color:{C['green']}; font-weight:600;")
        self.loop_lbl = QLabel("")
        self.loop_lbl.setStyleSheet(f"color:{C['dim']}; font-size:11px;")
        sl.addWidget(self.status_lbl); sl.addWidget(self.loop_lbl)
        col.addWidget(status_group)

        self.run_btn = QPushButton("▶  Run Sequence")
        self.run_btn.setObjectName("run"); self.run_btn.clicked.connect(self._start_runner)
        self.stop_btn = QPushButton("■  Stop")
        self.stop_btn.setObjectName("stop"); self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop_runner)
        col.addWidget(self.run_btn); col.addWidget(self.stop_btn)
        col.addStretch()
        return col

    # ── Sequence management ────────────────────────────────────────────────────

    def _refresh_list(self, keep_row=None):
        self.list_widget.clear()
        for i, a in enumerate(self.actions):
            self.list_widget.addItem(f"  {i+1:02d}.  {action_summary(a)}")
        if keep_row is not None and self.actions:
            self.list_widget.setCurrentRow(max(0, min(keep_row, len(self.actions)-1)))

    def _add_action(self):
        dlg = ActionDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.actions.append(dlg.action)
            self._refresh_list(keep_row=len(self.actions)-1)

    def _edit_action(self):
        row = self.list_widget.currentRow()
        if row < 0: return
        dlg = ActionDialog(action=dict(self.actions[row]), parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.actions[row] = dlg.action
            self._refresh_list(keep_row=row)

    def _delete_action(self):
        row = self.list_widget.currentRow()
        if row < 0: return
        self.actions.pop(row); self._refresh_list(keep_row=row)

    def _dupe_action(self):
        row = self.list_widget.currentRow()
        if row < 0: return
        self.actions.insert(row+1, dict(self.actions[row]))
        self._refresh_list(keep_row=row+1)

    def _move(self, offset):
        row, target = self.list_widget.currentRow(), self.list_widget.currentRow() + offset
        if row < 0 or not (0 <= target < len(self.actions)): return
        self.actions[row], self.actions[target] = self.actions[target], self.actions[row]
        self._refresh_list(keep_row=target)

    def _clear_all(self):
        if self.actions and QMessageBox.question(
            self, "Clear all?", "Remove all steps?"
        ) == QMessageBox.StandardButton.Yes:
            self.actions.clear(); self._refresh_list()

    # ── File I/O ───────────────────────────────────────────────────────────────

    def _save_file(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Sequence", "", "JSON (*.json);;Text (*.txt)")
        if not path: return
        try:
            with open(path, "w", encoding="utf-8") as f:
                for a in self.actions: f.write(json.dumps(a) + "\n")
            self._set_status("Saved ✓", C["green"])
        except Exception as e:
            QMessageBox.critical(self, "Save Error", str(e))

    def _load_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load Sequence", "", "JSON / Text (*.json *.txt)")
        if not path: return
        try:
            with open(path, "r", encoding="utf-8") as f:
                self.actions = [json.loads(l) for l in f if l.strip()]
            self._refresh_list(keep_row=0); self._set_status("Loaded ✓", C["green"])
        except Exception as e:
            QMessageBox.critical(self, "Load Error", str(e))

    # ── Recording ──────────────────────────────────────────────────────────────

    def _toggle_recording(self):
        if self._is_recording: self._stop_recording()
        else: self._start_recording()

    def _start_recording(self):
        if not OK:
            QMessageBox.critical(self, "Missing modules", "Install pynput to use recording."); return
        self._is_recording = True
        self.record_btn.setText("⏹  Stop Recording")
        self.record_btn.setObjectName("rec_on"); self.record_btn.setStyle(self.record_btn.style())
        rec_key = self.rec_hotkey_edit.text()
        self._set_status(f"Recording… press {rec_key} to stop", C["yellow"])
        self.recorder = Recorder(stop_key=rec_key.lower())
        self.recorder.action_recorded.connect(lambda a: (self.actions.append(a), self._refresh_list(keep_row=len(self.actions)-1)))
        self.recorder.stopped.connect(self._on_recording_stopped)
        self.recorder.start()

    def _stop_recording(self):
        if self.recorder: self.recorder.stop()

    def _on_recording_stopped(self):
        self._is_recording = False; self.recorder = None
        self.record_btn.setText("⏺  Start Recording")
        self.record_btn.setObjectName("rec"); self.record_btn.setStyle(self.record_btn.style())
        n = len(self.actions)
        self._set_status(f"Recording stopped — {n} step{'s' if n != 1 else ''}", C["green"])

    # ── Runner ─────────────────────────────────────────────────────────────────

    def _toggle_run(self):
        if self.run_worker and self.run_worker._running: self._stop_runner()
        else: self._start_runner()

    def _start_runner(self):
        if not self.actions:
            QMessageBox.warning(self, "No steps", "Add at least one step before running."); return
        if not OK:
            QMessageBox.critical(self, "Missing modules", "Install pyautogui and pynput."); return
        self.run_btn.setEnabled(False); self.stop_btn.setEnabled(True)
        self._set_status("Running…", C["yellow"])
        self.run_worker = MacroRunner(list(self.actions), self.loops_spin.value(), self.loop_delay_spin.value())
        self.run_worker.step_started.connect(self.list_widget.setCurrentRow)
        self.run_worker.loop_updated.connect(lambda n: self.loop_lbl.setText(f"Loop {n}"))
        self.run_worker.finished.connect(self._runner_done)
        self.run_worker.error.connect(self._runner_error)
        self.run_worker.start()

    def _stop_runner(self):
        if self.run_worker: self.run_worker.stop()
        self._set_status("Stopping…", C["dim"])

    def _runner_done(self):
        self.run_worker = None
        self.run_btn.setEnabled(True); self.stop_btn.setEnabled(False)
        self._set_status("Done ✓", C["green"]); self.loop_lbl.setText("")

    def _runner_error(self, msg):
        QMessageBox.critical(self, "Error", msg); self._runner_done()

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _set_status(self, text: str, color: str):
        self.status_lbl.setStyleSheet(f"color:{color}; font-weight:600;")
        self.status_lbl.setText(text)

    def closeEvent(self, event):
        self._stop_runner(); self._stop_recording()
        self.run_listener.stop(); self.rec_listener.stop()
        event.accept()


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    win = MainWindow()
    win.setWindowIcon(QIcon("icon.ico"))
    win.show()
    sys.exit(app.exec())