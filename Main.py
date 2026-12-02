import sys, os, json, time, subprocess, threading, shutil, traceback
from urllib.parse import quote
from pathlib import Path

try:
    import requests
except:
    requests = None

BASE = Path(__file__).parent
ASSETS = BASE / "assets"
COVERS = ASSETS / "covers"
BGS = ASSETS / "backgrounds"
DATA_FILE = BASE / "data.json"
MUSIC_FILE = ASSETS / "menu.mp3"
BLIP_FILE = ASSETS / "blip.wav"

for p in [ASSETS, COVERS, BGS]:
    p.mkdir(exist_ok=True, parents=True)

def load_games():
    if not DATA_FILE.exists():
        return []
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except:
        return []

def save_games(games):
    DATA_FILE.write_text(json.dumps(games, ensure_ascii=False, indent=2), encoding="utf-8")

def steam_fetch(title):
    if not requests or not title.strip():
        return None
    try:
        q = quote(title.strip())
        s = requests.get(f"https://store.steampowered.com/api/storesearch/?term={q}&l=english&cc=US", timeout=12)
        j = s.json()
        items = j.get("items", [])
        if not items:
            return None
        appid = items[0]["id"]
        name = items[0].get("name", title)
        d = requests.get(f"https://store.steampowered.com/api/appdetails?appids={appid}&l=english&cc=US", timeout=12).json()
        info = d.get(str(appid), {}).get("data", {})
        if not info:
            return {"title": name}
        return {
            "title": info.get("name", name),
            "description": info.get("short_description", ""),
            "cover_url": info.get("header_image", ""),
            "bg_url": info.get("background_raw", "") or info.get("background", ""),
        }
    except Exception as e:
        print("fetch error:", e)
        return None

def download_image(url, dest: Path):
    if not url or not requests:
        return False
    try:
        r = requests.get(url, timeout=20)
        if r.status_code == 200:
            dest.write_bytes(r.content)
            return True
    except Exception as e:
        print(e)
    return False

# ---------- Qt ----------
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QGridLayout, QDialog, QLineEdit, QTextEdit,
    QFileDialog, QMessageBox, QSlider, QFormLayout, QDialogButtonBox, QSpacerItem, QSizePolicy
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QPropertyAnimation, QEasingCurve, QUrl, QSize
from PySide6.QtGui import QPixmap, QShortcut, QKeySequence
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput

# ---------- Controller thread (pygame) ----------
class PadThread(QThread):
    moveLeft = Signal()
    moveRight = Signal()
    accept = Signal()
    back = Signal()
    toggle = Signal()
    def __init__(self):
        super().__init__()
        self._run = True
        self._last_move = 0
    def stop(self):
        self._run = False
    def run(self):
        try:
            import pygame
        except:
            return
        try:
            pygame.init()
            pygame.joystick.init()
        except:
            return
        prev_btns = {}
        print("pad thread started")
        while self._run:
            try:
                if pygame.joystick.get_count() == 0:
                    pygame.time.wait(500)
                    continue
                js = pygame.joystick.Joystick(0)
                if not js.get_init():
                    js.init()
                pygame.event.pump()
                now = time.time()
                # axes / hat
                ax = js.get_axis(0) if js.get_numaxes() > 0 else 0
                hat = js.get_hat(0) if js.get_numhats() > 0 else (0,0)
                if now - self._last_move > 0.22:
                    if ax < -0.5 or hat[0] == -1:
                        self.moveLeft.emit(); self._last_move = now
                    elif ax > 0.5 or hat[0] == 1:
                        self.moveRight.emit(); self._last_move = now
                # buttons
                def pressed(i):
                    try:
                        return js.get_button(i) == 1
                    except: return False
                # A=0 accept, B=1 back, Guide/PS ~ 5,8,10 - all trigger toggle on rising edge
                if pressed(0) and not prev_btns.get(0):
                    self.accept.emit()
                if pressed(1) and not prev_btns.get(1):
                    self.back.emit()
                for gi in [5, 8, 10, 12]:
                    try:
                        if pressed(gi) and not prev_btns.get(gi):
                            self.toggle.emit()
                            break
                    except: pass
                for i in range(min(js.get_numbuttons(), 13)):
                    prev_btns[i] = pressed(i)
                pygame.time.wait(80)
            except Exception as e:
                print(e)
                time.sleep(0.5)

# ---------- Global F9 listener (for DS4Windows PS -> F9) ----------
class F9Listener(threading.Thread):
    def __init__(self, cb):
        super().__init__(daemon=True)
        self.cb = cb
    def run(self):
        try:
            from pynput import keyboard
        except:
            return
        def on_press(key):
            try:
                if key == keyboard.Key.f9:
                    self.cb()
                if getattr(key, "vk", None) == 120:
                    self.cb()
            except: pass
        with keyboard.Listener(on_press=on_press) as l:
            l.join()

def play_blip():
    try:
        if BLIP_FILE.exists():
            try:
                import winsound
                winsound.PlaySound(str(BLIP_FILE), winsound.SND_FILENAME | winsound.SND_ASYNC)
                return
            except: pass
        else:
            try:
                import winsound
                winsound.Beep(880, 180)
                return
            except: pass
    except: pass

# ---------- Dialogs ----------
class AddEditDialog(QDialog):
    def __init__(self, parent=None, data=None):
        super().__init__(parent)
        self.setWindowTitle("افزودن / ویرایش بازی")
        self.setMinimumWidth(480)
        self.data = data or {}
        lay = QFormLayout(self)
        self.e_title = QLineEdit(self.data.get("title",""))
        self.e_exe = QLineEdit(self.data.get("exe",""))
        btn_browse = QPushButton("انتخاب فایل...")
        btn_browse.clicked.connect(self.browse)
        h = QHBoxLayout()
        h.addWidget(self.e_exe); h.addWidget(btn_browse)
        w = QWidget(); w.setLayout(h)
        self.e_cover = QLineEdit(self.data.get("cover",""))
        self.e_bg = QLineEdit(self.data.get("background",""))
        btn_c = QPushButton("فایل...")
        btn_c.clicked.connect(lambda: self.pick(self.e_cover))
        btn_b = QPushButton("فایل...")
        btn_b.clicked.connect(lambda: self.pick(self.e_bg))
        hc = QHBoxLayout(); hc.addWidget(self.e_cover); hc.addWidget(btn_c)
        wc = QWidget(); wc.setLayout(hc)
        hb = QHBoxLayout(); hb.addWidget(self.e_bg); hb.addWidget(btn_b)
        wb = QWidget(); wb.setLayout(hb)
        self.e_desc = QTextEdit(self.data.get("description",""))
        self.e_desc.setMaximumHeight(90)
        self.btn_fetch = QPushButton("دریافت خودکار اطلاعات و عکس از اینترنت")
        self.btn_fetch.clicked.connect(self.auto)
        self.lbl_status = QLabel("")
        lay.addRow("نام بازی:", self.e_title)
        lay.addRow("فایل اجرایی:", w)
        lay.addRow("", self.btn_fetch)
        lay.addRow("", self.lbl_status)
        lay.addRow("کاور:", wc)
        lay.addRow("پس‌زمینه:", wb)
        lay.addRow("توضیحات:", self.e_desc)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)
    def browse(self):
        f,_ = QFileDialog.getOpenFileName(self, "انتخاب بازی", "", "Games (*.exe *.lnk *.bat);;All (*)")
        if f: self.e_exe.setText(f)
    def pick(self, line):
        f,_ = QFileDialog.getOpenFileName(self, "انتخاب عکس", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if f: line.setText(f)
    def auto(self):
        t = self.e_title.text().strip()
        if not t:
            self.lbl_status.setText("اول نام بازی را بنویس")
            return
        self.lbl_status.setText("در حال جست‌وجو...")
        QApplication.processEvents()
        info = steam_fetch(t)
        if not info:
            self.lbl_status.setText("چیزی پیدا نشد، دستی وارد کن")
            return
        if info.get("title"): self.e_title.setText(info["title"])
        if info.get("description"): self.e_desc.setPlainText(info["description"])
        # download
        safe = "".join([c for c in self.e_title.text() if c.isalnum() or c in " -_"]).strip()[:40] or "game"
        if info.get("cover_url"):
            dest = COVERS / f"{safe}_cover.jpg"
            if download_image(info["cover_url"], dest):
                self.e_cover.setText(str(dest))
        if info.get("bg_url"):
            dest2 = BGS / f"{safe}_bg.jpg"
            if download_image(info["bg_url"], dest2):
                self.e_bg.setText(str(dest2))
        self.lbl_status.setText("انجام شد! می‌توانی دستی هم تغییر بدهی")
    def result_data(self):
        import uuid
        return {
            "id": self.data.get("id", str(uuid.uuid4())[:8]),
            "title": self.e_title.text().strip(),
            "exe": self.e_exe.text().strip(),
            "cover": self.e_cover.text().strip(),
            "background": self.e_bg.text().strip(),
            "description": self.e_desc.toPlainText().strip(),
        }

class SettingsDialog(QDialog):
    def __init__(self, parent, vol):
        super().__init__(parent)
        self.setWindowTitle("تنظیمات")
        lay = QFormLayout(self)
        self.sl = QSlider(Qt.Horizontal)
        self.sl.setRange(0,100); self.sl.setValue(int(vol*100))
        lay.addRow("بلندی موزیک منو:", self.sl)
        info = QLabel("دسته از طریق DS4Windows خوانده می‌شود.\nبرای دکمه PS در DS4Windows یک Special Action بساز که F9 بزند.\nموزیک: فایل assets/menu.mp3 را بگذار.\nصدای اجرا: فایل assets/blip.wav را بگذار.")
        info.setWordWrap(True)
        lay.addRow(info)
        bb = QDialogButtonBox(QDialogButtonBox.Ok)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)
    def value(self):
        return self.sl.value()/100.0

# ---------- Main ----------
class Launcher(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Game Launcher - حالت کنسولی با دسته")
        self.resize(1200, 720)
        self.games = load_games()
        self.sel = 0
        self.console_mode = False
        self.running_proc = None
        self.music_vol = 0.35

        # music
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(self.music_vol)
        self.player.setAudioOutput(self.audio)
        if MUSIC_FILE.exists():
            self.player.setSource(QUrl.fromLocalFile(str(MUSIC_FILE)))
            self.player.setLoops(QMediaPlayer.Infinite)
            self.player.play()

        # root
        self.root = QWidget(); self.setCentralWidget(self.root)
        self.v = QVBoxLayout(self.root); self.v.setContentsMargins(0,0,0,0)

        # top bar desktop
        self.topbar = QWidget(); self.topbar.setStyleSheet("background:#14141c; color:white;")
        th = QHBoxLayout(self.topbar)
        title = QLabel("  🎮  لانچر بازی‌های لوکال"); title.setStyleSheet("font-size:18px; font-weight:bold;")
        th.addWidget(title); th.addStretch()
        for txt, fn in [("＋ افزودن", self.add_game), ("ویرایش", self.edit_game), ("حذف", self.del_game), ("تنظیمات", self.open_settings), ("🎮 حالت کنسولی (F11)", self.enter_console)]:
            b = QPushButton(txt); b.clicked.connect(fn)
            b.setStyleSheet("background:#2a2a3a; color:white; border-radius:8px; padding:8px 14px;")
            b.setCursor(Qt.PointingHandCursor)
            th.addWidget(b)
        self.v.addWidget(self.topbar)

        # desktop grid
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("background:#1b1b26; border:none;")
        self.grid_host = QWidget(); self.grid_host.setStyleSheet("background:#1b1b26;")
        self.grid = QGridLayout(self.grid_host); self.grid.setSpacing(16); self.grid.setContentsMargins(20,20,20,20)
        self.scroll.setWidget(self.grid_host)
        self.v.addWidget(self.scroll, 1)

        # console page (fullscreen overlay)
        self.console = QWidget(self)
        self.console.setStyleSheet("background:black;")
        self.console.hide()
        cl = QVBoxLayout(self.console); cl.setContentsMargins(0,0,0,0)
        # bg
        self.bg_label = QLabel(); self.bg_label.setScaledContents(True)
        self.bg_label.setStyleSheet("background:black;")
        # dim overlay via layout stacking: use absolute
        self.console_top = QWidget(); self.console_top.setStyleSheet("background:transparent;")
        tl = QHBoxLayout(self.console_top)
        self.lbl_time = QLabel("--:--"); self.lbl_time.setStyleSheet("color:white; font-size:20px; font-weight:bold; background:transparent;")
        self.lbl_user = QLabel("● Player 1"); self.lbl_user.setStyleSheet("color:white; font-size:16px; background:transparent;")
        tl.addWidget(self.lbl_user); tl.addStretch(); tl.addWidget(QLabel("🎮")); tl.addWidget(self.lbl_time)
        self.lbl_bigtitle = QLabel(""); self.lbl_bigtitle.setAlignment(Qt.AlignCenter)
        self.lbl_bigtitle.setStyleSheet("color:white; font-size:42px; font-weight:800; background:transparent;")
        self.lbl_desc = QLabel(""); self.lbl_desc.setAlignment(Qt.AlignCenter); self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setStyleSheet("color:#dddddd; font-size:15px; background:transparent; padding:0 80px;")
        self.strip = QHBoxLayout(); self.strip.setSpacing(18); self.strip.setAlignment(Qt.AlignCenter)
        self.strip_host = QWidget(); self.strip_host.setStyleSheet("background:transparent;")
        self.strip_host.setLayout(self.strip)
        self.hint = QLabel("◀ ▶ حرکت  |  ✕ اجرا  |  ○ برگشت  |  PS خروج از حالت کنسولی")
        self.hint.setAlignment(Qt.AlignCenter); self.hint.setStyleSheet("color:#aaaaaa; font-size:13px; background:transparent; padding:12px;")
        cl.addWidget(self.console_top)
        cl.addStretch(1)
        cl.addWidget(self.lbl_bigtitle)
        cl.addWidget(self.lbl_desc)
        cl.addSpacing(10)
        cl.addWidget(self.strip_host)
        cl.addStretch(1)
        cl.addWidget(self.hint)
        # bg behind: make console layout with bg as first child filling
        self.bg_label.setParent(self.console); self.bg_label.lower(); self.bg_label.show()

        # entry animation overlay
        self.entry = QLabel("△  ○  ✕  □", self.console)
        self.entry.setAlignment(Qt.AlignCenter)
        self.entry.setStyleSheet("background:black; color:white; font-size:72px;")
        self.entry.hide()

        self.timer = QTimer(self); self.timer.timeout.connect(self.tick_time); self.timer.start(1000); self.tick_time()

        # pad
        self.pad = PadThread()
        self.pad.moveLeft.connect(lambda: self.move(-1))
        self.pad.moveRight.connect(lambda: self.move(1))
        self.pad.accept.connect(self.accept_action)
        self.pad.back.connect(self.back_action)
        self.pad.toggle.connect(self.toggle_mode)
        self.pad.start()

        # global F9
        F9Listener(lambda: self.toggle_mode_safe()).start()

        # shortcuts
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_mode)
        QShortcut(QKeySequence("F9"), self, activated=self.toggle_mode)
        QShortcut(QKeySequence(Qt.Key_Right), self, activated=lambda: self.move(1) if self.console_mode else None)
        QShortcut(QKeySequence(Qt.Key_Left), self, activated=lambda: self.move(-1) if self.console_mode else None)
        QShortcut(QKeySequence(Qt.Key_Return), self, activated=self.accept_action)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.back_action)

        self.refresh_desktop()
        self.refresh_console()

    def toggle_mode_safe(self):
        QTimer.singleShot(0, self.toggle_mode)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.console.setGeometry(self.root.rect())
        self.bg_label.setGeometry(self.console.rect())
        self.entry.setGeometry(self.console.rect())

    # ----- desktop -----
    def refresh_desktop(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w: w.deleteLater()
        if not self.games:
            l = QLabel("هنوز بازی اضافه نکرده‌ای. دکمه‌ی ＋ افزودن را بزن و فایل exe بازی را انتخاب کن.")
            l.setStyleSheet("color:white; font-size:15px;"); l.setAlignment(Qt.AlignCenter)
            self.grid.addWidget(l, 0, 0)
            return
        cols = 4
        for i, g in enumerate(self.games):
            card = QPushButton()
            card.setFixedSize(220, 300)
            card.setCursor(Qt.PointingHandCursor)
            pix = QPixmap(g.get("cover","")) if g.get("cover") else QPixmap()
            txt = g.get("title","بازی")
            if not pix.isNull():
                card.setIcon(pix); card.setIconSize(QSize(200,220))
                card.setText("\n"+txt)
            else:
                card.setText("🎮\n"+txt)
            card.setStyleSheet("QPushButton{background:#262637; color:white; border-radius:14px; font-size:14px; font-weight:bold; padding:10px;} QPushButton:hover{background:#34344d; border:2px solid #4da3ff;}")
            card.clicked.connect(lambda _, idx=i: self.launch(idx))
            card.setToolTip(g.get("description","")[:200])
            self.grid.addWidget(card, i//cols, i%cols)

    def add_game(self):
        d = AddEditDialog(self)
        if d.exec():
            data = d.result_data()
            if not data["title"] or not data["exe"]:
                QMessageBox.warning(self, "ناقص", "نام و فایل اجرایی لازم است")
                return
            self.games.append(data); save_games(self.games)
            self.refresh_desktop(); self.refresh_console()

    def edit_game(self):
        if not self.games: return
        # edit selected in console or first
        idx = self.sel if 0 <= self.sel < len(self.games) else 0
        d = AddEditDialog(self, self.games[idx])
        if d.exec():
            self.games[idx] = d.result_data()
            save_games(self.games); self.refresh_desktop(); self.refresh_console()

    def del_game(self):
        if not self.games: return
        idx = self.sel if 0 <= self.sel < len(self.games) else 0
        if QMessageBox.question(self, "حذف", f"«{self.games[idx].get('title')}» حذف شود؟") == QMessageBox.Yes:
            self.games.pop(idx); self.sel = max(0, min(self.sel, len(self.games)-1))
            save_games(self.games); self.refresh_desktop(); self.refresh_console()

    def open_settings(self):
        d = SettingsDialog(self, self.music_vol)
        if d.exec():
            self.music_vol = d.value()
            self.audio.setVolume(self.music_vol)

    # ----- console -----
    def enter_console(self):
        if self.console_mode or not self.games and True:
            pass
        self.console_mode = True
        self.topbar.hide(); self.scroll.hide()
        self.console.setGeometry(self.root.rect())
        self.bg_label.setGeometry(self.console.rect())
        self.entry.setGeometry(self.console.rect())
        self.console.show(); self.console.raise_()
        QApplication.setOverrideCursor(Qt.BlankCursor)
        # entry animation
        self.entry.show(); self.entry.raise_()
        self.entry.setStyleSheet("background:black; color:white; font-size:72px;")
        op = self.fade(self.entry, 0.0, 1.0, 450)
        def second():
            op2 = self.fade(self.entry, 1.0, 0.0, 450)
            def done():
                self.entry.hide()
            op2.finished.connect(done)
            op2.start()
            # keep reference
            self._a2 = op2
        op.finished.connect(second)
        op.start(); self._a1 = op
        try: self.showFullScreen()
        except: pass
        self.refresh_console()

    def exit_console(self):
        self.console_mode = False
        self.console.hide()
        self.topbar.show(); self.scroll.show()
        QApplication.restoreOverrideCursor()
        try: self.showNormal(); self.resize(1200,720)
        except: pass

    def toggle_mode(self):
        if self.console_mode: self.exit_console()
        else: self.enter_console()

    def fade(self, w, f, t, ms):
        from PySide6.QtWidgets import QGraphicsOpacityEffect
        eff = QGraphicsOpacityEffect(w); w.setGraphicsEffect(eff)
        a = QPropertyAnimation(eff, b"opacity"); a.setDuration(ms)
        a.setStartValue(f); a.setEndValue(t); a.setEasingCurve(QEasingCurve.InOutQuad)
        return a

    def tick_time(self):
        self.lbl_time.setText(time.strftime("%H:%M"))

    def move(self, d):
        if not self.games: return
        self.sel = (self.sel + d) % len(self.games)
        if self.console_mode:
            self.refresh_console()
            # blip small navigation? silent to keep calm
        else:
            self.refresh_desktop()

    def accept_action(self):
        if self.console_mode:
            self.launch(self.sel)
        else:
            # in desktop, launch selected
            if self.games: self.launch(self.sel)

    def back_action(self):
        if self.console_mode:
            self.exit_console()

    def refresh_console(self):
        while self.strip.count():
            w = self.strip.takeAt(0).widget()
            if w: w.deleteLater()
        if not self.games:
            self.lbl_bigtitle.setText("بازی‌ای نیست")
            self.lbl_desc.setText("در حالت دسکتاپ با ＋ افزودن بازی اضافه کن")
            self.bg_label.setStyleSheet("background:#0a0a12;")
            self.bg_label.setPixmap(QPixmap())
            return
        self.sel = max(0, min(self.sel, len(self.games)-1))
        g = self.games[self.sel]
        self.lbl_bigtitle.setText(g.get("title",""))
        self.lbl_desc.setText(g.get("description","")[:220])
        # bg
        bp = g.get("background","") or g.get("cover","")
        pm = QPixmap(bp) if bp else QPixmap()
        if not pm.isNull():
            self.bg_label.setPixmap(pm.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
            self.bg_label.setStyleSheet("background:black;")
            # dim: use semi overlay via stylesheet on parent? keep simple dark
            self.bg_label.setGraphicsEffect(None)
        else:
            self.bg_label.setPixmap(QPixmap())
            self.bg_label.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #0b0b18, stop:1 #1e2a5a);")
        # strip cards
        for i, gg in enumerate(self.games):
            b = QPushButton()
            is_sel = (i == self.sel)
            b.setFixedSize(170 if not is_sel else 200, 210 if not is_sel else 250)
            b.setCursor(Qt.PointingHandCursor)
            cpm = QPixmap(gg.get("cover","")) if gg.get("cover") else QPixmap()
            if not cpm.isNull():
                b.setIcon(cpm); b.setIconSize(QSize(150 if not is_sel else 180, 150 if not is_sel else 180))
                b.setText("\n"+gg.get("title",""))
            else:
                b.setText("🎮\n"+gg.get("title",""))
            if is_sel:
                b.setStyleSheet("background:#2b2b40; color:white; border:3px solid white; border-radius:16px; font-weight:bold;")
            else:
                b.setStyleSheet("background:rgba(40,40,60,180); color:#cccccc; border-radius:14px; border:1px solid #444;")
                try: b.setGraphicsEffect(None)
                except: pass
            b.clicked.connect(lambda _, idx=i: (setattr(self, 'sel', idx), self.refresh_console(), self.launch(idx)))
            self.strip.addWidget(b)

    # ----- launch -----
    def launch(self, idx):
        if idx < 0 or idx >= len(self.games): return
        g = self.games[idx]
        exe = g.get("exe","")
        if not exe or not os.path.exists(exe):
            QMessageBox.warning(self, "خطا", "فایل بازی پیدا نشد. مسیر را ویرایش کن.")
            return
        play_blip()
        # duck music
        try: self.audio.setVolume(self.music_vol*0.25)
        except: pass
        try:
            # run detached
            if exe.lower().endswith(".lnk"):
                os.startfile(exe)
                # can't track lnk easily, restore after 8s
                QTimer.singleShot(8000, self.on_game_end)
            else:
                folder = os.path.dirname(exe) or "."
                self.running_proc = subprocess.Popen([exe], cwd=folder)
                threading.Thread(target=self.wait_proc, args=(self.running_proc,), daemon=True).start()
            self.lbl_desc.setText("در حال اجرا... بعد از بستن بازی برمی‌گردی به لانچر")
        except Exception as e:
            QMessageBox.warning(self, "خطا", f"اجرا نشد:\n{e}")
            try: self.audio.setVolume(self.music_vol)
            except: pass

    def wait_proc(self, p):
        try: p.wait()
        except: pass
        QTimer.singleShot(0, self.on_game_end)

    def on_game_end(self):
        try: self.audio.setVolume(self.music_vol)
        except: pass
        try:
            self.show(); self.raise_(); self.activateWindow()
        except: pass
        self.refresh_console()

    def closeEvent(self, e):
        try: self.pad.stop(); self.pad.wait(500)
        except: pass
        super().closeEvent(e)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = Launcher()
    w.show()
    sys.exit(app.exec())