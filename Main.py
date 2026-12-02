import sys, os, json, time, subprocess, threading, random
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
SETTINGS_FILE = BASE / "settings.json"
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

def load_settings():
    d = {"volume": 0.35, "sgdb_key": "", "rawg_key": ""}
    if SETTINGS_FILE.exists():
        try:
            j = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            d.update(j)
        except:
            pass
    return d

def save_settings(s):
    SETTINGS_FILE.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")

def safe_name(t):
    s = "".join([c for c in t if c.isalnum() or c in " -_"]).strip()[:40]
    return s or "game"

def download_image(url, dest: Path):
    if not url or not requests:
        return False
    try:
        r = requests.get(url, timeout=20)
        if r.status_code == 200 and len(r.content) > 2000:
            dest.write_bytes(r.content)
            return True
    except Exception as e:
        print("dl err", e)
    return False

# ---------- Metadata providers ----------
def steam_fetch(title):
    if not requests or not title.strip():
        return None
    try:
        q = quote(title.strip())
        s = requests.get(f"https://store.steampowered.com/api/storesearch/?term={q}&l=english&cc=US", timeout=12)
        items = s.json().get("items", [])
        if not items:
            return None
        appid = items[0]["id"]
        name = items[0].get("name", title)
        d = requests.get(f"https://store.steampowered.com/api/appdetails?appids={appid}&l=english&cc=US", timeout=12).json()
        info = d.get(str(appid), {}).get("data", {})
        cover = info.get("header_image", "") if info else ""
        bg = (info.get("background_raw", "") or info.get("background", "")) if info else ""
        if not cover:
            cover = f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg"
        if not bg:
            bg = f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_hero.jpg"
        desc = info.get("short_description", "") if info else ""
        return {"title": info.get("name", name) if info else name, "description": desc, "cover_url": cover, "bg_url": bg, "source": "Steam"}
    except Exception as e:
        print("steam err", e)
        return None

def sgdb_fetch(title, key):
    if not requests or not key or not title.strip():
        return None
    try:
        h = {"Authorization": f"Bearer {key.strip()}"}
        q = quote(title.strip())
        r = requests.get(f"https://www.steamgriddb.com/api/v2/search/autocomplete/{q}", headers=h, timeout=12)
        data = r.json().get("data", [])
        if not data:
            return None
        gid = data[0]["id"]
        gname = data[0].get("name", title)
        cover_url, bg_url = "", ""
        try:
            g = requests.get(f"https://www.steamgriddb.com/api/v2/grids/game/{gid}?dimensions=600x900", headers=h, timeout=12).json()
            gd = g.get("data", [])
            if gd:
                cover_url = gd[0].get("url", "")
        except:
            pass
        try:
            hb = requests.get(f"https://www.steamgriddb.com/api/v2/heroes/game/{gid}?dimensions=1920x1080,3840x2160", headers=h, timeout=12).json()
            hd = hb.get("data", [])
            if hd:
                bg_url = hd[0].get("url", "")
        except:
            pass
        if not cover_url and not bg_url:
            return None
        return {"title": gname, "description": "", "cover_url": cover_url, "bg_url": bg_url, "source": "SteamGridDB"}
    except Exception as e:
        print("sgdb err", e)
        return None

def rawg_fetch(title, key):
    if not requests or not key or not title.strip():
        return None
    try:
        q = quote(title.strip())
        r = requests.get(f"https://api.rawg.io/api/games?search={q}&page_size=1&key={key.strip()}", timeout=12)
        res = r.json().get("results", [])
        if not res:
            return None
        g = res[0]
        bg = g.get("background_image", "") or ""
        return {"title": g.get("name", title), "description": "", "cover_url": "", "bg_url": bg, "source": "RAWG"}
    except Exception as e:
        print("rawg err", e)
        return None

def fetch_multi(title, sgdb_key="", rawg_key=""):
    out = {"title": title, "description": "", "cover_url": "", "bg_url": "", "sources": []}
    tried = []
    s1 = steam_fetch(title)
    if s1:
        tried.append(s1)
    s2 = sgdb_fetch(title, sgdb_key)
    if s2:
        tried.append(s2)
    s3 = rawg_fetch(title, rawg_key)
    if s3:
        tried.append(s3)
    if not tried:
        return None
    for t in tried:
        if t.get("title") and out["title"] == title:
            out["title"] = t["title"]
        if t.get("description") and not out["description"]:
            out["description"] = t["description"]
        if t.get("cover_url") and not out["cover_url"]:
            out["cover_url"] = t["cover_url"]
        if t.get("bg_url") and not out["bg_url"]:
            out["bg_url"] = t["bg_url"]
        if t.get("source"):
            out["sources"].append(t["source"])
    # fill cover from bg if still empty
    if not out["cover_url"] and out["bg_url"]:
        out["cover_url"] = out["bg_url"]
    if not out["bg_url"] and out["cover_url"]:
        out["bg_url"] = out["cover_url"]
    return out

# ---------- Audio blip ----------
def play_blip():
    try:
        if BLIP_FILE.exists():
            try:
                import winsound
                winsound.PlaySound(str(BLIP_FILE), winsound.SND_FILENAME | winsound.SND_ASYNC)
                return
            except:
                pass
        else:
            try:
                import winsound
                winsound.Beep(880, 180)
                return
            except:
                pass
    except:
        pass

# ---------- Qt ----------
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QGridLayout, QDialog, QLineEdit, QTextEdit,
    QFileDialog, QMessageBox, QSlider, QFormLayout, QDialogButtonBox, QProgressBar
)
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QPropertyAnimation, QEasingCurve, QUrl, QSize
from PySide6.QtGui import QPixmap, QShortcut, QKeySequence
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput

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
        prev = {}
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
                ax = js.get_axis(0) if js.get_numaxes() > 0 else 0
                hat = js.get_hat(0) if js.get_numhats() > 0 else (0, 0)
                if now - self._last_move > 0.22:
                    if ax < -0.5 or hat[0] == -1:
                        self.moveLeft.emit(); self._last_move = now
                    elif ax > 0.5 or hat[0] == 1:
                        self.moveRight.emit(); self._last_move = now
                def pr(i):
                    try:
                        return js.get_button(i) == 1
                    except:
                        return False
                if pr(0) and not prev.get(0):
                    self.accept.emit()
                if pr(1) and not prev.get(1):
                    self.back.emit()
                for gi in [5, 8, 10, 12]:
                    try:
                        if pr(gi) and not prev.get(gi):
                            self.toggle.emit()
                            break
                    except:
                        pass
                for i in range(min(js.get_numbuttons(), 13)):
                    prev[i] = pr(i)
                pygame.time.wait(80)
            except Exception as e:
                print(e)
                time.sleep(0.5)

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
            except:
                pass
        try:
            with keyboard.Listener(on_press=on_press) as l:
                l.join()
        except:
            pass

# ---------- Pretty Game Card (desktop) : image on top, title BELOW ----------
class GameCard(QWidget):
    clicked = Signal(int)
    def __init__(self, game, idx):
        super().__init__()
        self.idx = idx
        self.setFixedSize(224, 360)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("""
            GameCard { background:#23232f; border-radius:16px; border:1px solid #343445; }
            GameCard:hover { border:2px solid #4da3ff; background:#2b2b3d; }
        """)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(8)
        self.img = QLabel()
        self.img.setFixedSize(204, 270)
        self.img.setAlignment(Qt.AlignCenter)
        self.img.setStyleSheet("background:#101018; border-radius:12px; color:#888; font-size:48px;")
        self.img.setScaledContents(False)
        pm = QPixmap(game.get("cover", "")) if game.get("cover") else QPixmap()
        if not pm.isNull():
            self.img.setPixmap(pm.scaled(204, 270, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
        else:
            self.img.setText("🎮")
        v.addWidget(self.img, 0, Qt.AlignCenter)
        self.t = QLabel(game.get("title", "Game"))
        self.t.setAlignment(Qt.AlignCenter)
        self.t.setWordWrap(True)
        self.t.setMaximumHeight(48)
        self.t.setStyleSheet("color:white; font-size:14px; font-weight:700; background:transparent;")
        v.addWidget(self.t)
    def mousePressEvent(self, e):
        self.clicked.emit(self.idx)
        super().mousePressEvent(e)

# ---------- Pretty Add / Edit dialog ----------
class AddEditDialog(QDialog):
    def __init__(self, parent=None, data=None, sgdb_key="", rawg_key=""):
        super().__init__(parent)
        self.setWindowTitle("Add New Game")
        self.setMinimumSize(620, 640)
        self.data = data or {}
        self.sgdb_key = sgdb_key
        self.rawg_key = rawg_key
        self.setStyleSheet("""
            QDialog { background:#17171f; color:white; }
            QLabel { color:white; }
            QLineEdit, QTextEdit { background:#23232f; color:white; border:1px solid #3a3a4d; border-radius:10px; padding:8px; }
            QPushButton { background:#2a2a3a; color:white; border-radius:10px; padding:9px 14px; }
            QPushButton:hover { background:#34344d; border:1px solid #4da3ff; }
            QPushButton#accent { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #2f7bff, stop:1 #7b2fff); font-weight:bold; font-size:14px; padding:11px; }
            QPushButton#accent:hover { border:1px solid white; }
        """)
        root = QVBoxLayout(self)
        header = QLabel("✦  ADD NEW GAME")
        header.setStyleSheet("font-size:22px; font-weight:800; background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #1e2a5a, stop:1 #3a1e5a); border-radius:14px; padding:16px;")
        header.setAlignment(Qt.AlignCenter)
        root.addWidget(header)
        sub = QLabel("Add a local game, then fetch cover, background and info automatically. You can edit everything manually.")
        sub.setWordWrap(True)
        sub.setStyleSheet("color:#aaaaaa; font-size:12px;")
        sub.setAlignment(Qt.AlignCenter)
        root.addWidget(sub)

        form = QFormLayout()
        form.setSpacing(10)
        self.e_title = QLineEdit(self.data.get("title", ""))
        self.e_title.setPlaceholderText("e.g. Elden Ring")
        self.btn_fetch = QPushButton("⬇  Auto Fetch Info + Images", objectName="accent")
        self.btn_fetch.clicked.connect(self.auto)
        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet("color:#8fd0ff; font-size:12px;")
        self.lbl_src = QLabel("Sources: Steam • SteamGridDB • RAWG (auto fallback)")
        self.lbl_src.setStyleSheet("color:#77778a; font-size:11px;")
        form.addRow("Game Title:", self.e_title)
        form.addRow("", self.btn_fetch)
        form.addRow("", self.lbl_status)
        form.addRow("", self.lbl_src)

        self.e_exe = QLineEdit(self.data.get("exe", ""))
        self.e_exe.setPlaceholderText("Select game .exe file...")
        b_exe = QPushButton("Browse...")
        b_exe.clicked.connect(self.browse)
        he = QHBoxLayout(); he.addWidget(self.e_exe); he.addWidget(b_exe)
        we = QWidget(); we.setLayout(he)
        form.addRow("Executable:", we)

        # cover + preview
        self.e_cover = QLineEdit(self.data.get("cover", ""))
        self.e_cover.setPlaceholderText("Cover image path or URL (auto-filled)")
        b_c = QPushButton("File...")
        b_c.clicked.connect(lambda: self.pick(self.e_cover, self.prev_cover, 120, 170))
        hc = QHBoxLayout(); hc.addWidget(self.e_cover); hc.addWidget(b_c)
        wc = QWidget(); wc.setLayout(hc)
        form.addRow("Cover (600x900):", wc)
        self.prev_cover = QLabel("No cover")
        self.prev_cover.setFixedSize(120, 170)
        self.prev_cover.setAlignment(Qt.AlignCenter)
        self.prev_cover.setStyleSheet("background:#101018; border-radius:10px; border:1px solid #333; color:#888;")
        form.addRow("", self.prev_cover)

        self.e_bg = QLineEdit(self.data.get("background", ""))
        self.e_bg.setPlaceholderText("Background image path (auto-filled, 1920x1080)")
        b_b = QPushButton("File...")
        b_b.clicked.connect(lambda: self.pick(self.e_bg, self.prev_bg, 260, 146))
        hb = QHBoxLayout(); hb.addWidget(self.e_bg); hb.addWidget(b_b)
        wb = QWidget(); wb.setLayout(hb)
        form.addRow("Background:", wb)
        self.prev_bg = QLabel("No background")
        self.prev_bg.setFixedSize(260, 146)
        self.prev_bg.setAlignment(Qt.AlignCenter)
        self.prev_bg.setStyleSheet("background:#101018; border-radius:10px; border:1px solid #333; color:#888;")
        form.addRow("", self.prev_bg)

        self.e_desc = QTextEdit(self.data.get("description", ""))
        self.e_desc.setPlaceholderText("Description (auto-filled, editable)...")
        self.e_desc.setMaximumHeight(80)
        form.addRow("Description:", self.e_desc)
        root.addLayout(form)

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)
        self.refresh_previews()

    def browse(self):
        f, _ = QFileDialog.getOpenFileName(self, "Select Game", "", "Games (*.exe *.lnk *.bat);;All files (*)")
        if f:
            self.e_exe.setText(f)
            if not self.e_title.text().strip():
                base = os.path.splitext(os.path.basename(f))[0]
                self.e_title.setText(base)

    def pick(self, line, prev, w, h):
        f, _ = QFileDialog.getOpenFileName(self, "Select Image", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if f:
            line.setText(f)
            pm = QPixmap(f)
            if not pm.isNull():
                prev.setPixmap(pm.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
                prev.setText("")

    def refresh_previews(self):
        for line, prev, w, h in [(self.e_cover, self.prev_cover, 120, 170), (self.e_bg, self.prev_bg, 260, 146)]:
            p = line.text().strip()
            if p and os.path.exists(p):
                pm = QPixmap(p)
                if not pm.isNull():
                    prev.setPixmap(pm.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
                    prev.setText("")

    def auto(self):
        t = self.e_title.text().strip()
        if not t:
            self.lbl_status.setText("Please type the game title first.")
            return
        self.lbl_status.setText("Searching Steam / SteamGridDB / RAWG...")
        QApplication.processEvents()
        info = fetch_multi(t, self.sgdb_key, self.rawg_key)
        if not info:
            self.lbl_status.setText("Nothing found. Check internet or type manually.")
            return
        if info.get("title"):
            self.e_title.setText(info["title"])
        if info.get("description"):
            self.e_desc.setPlainText(info["description"])
        sn = safe_name(self.e_title.text())
        if info.get("cover_url"):
            dest = COVERS / f"{sn}_cover.jpg"
            if download_image(info["cover_url"], dest):
                self.e_cover.setText(str(dest))
        if info.get("bg_url"):
            dest2 = BGS / f"{sn}_bg.jpg"
            if download_image(info["bg_url"], dest2):
                self.e_bg.setText(str(dest2))
        srcs = ", ".join(info.get("sources", [])) or "manual"
        self.lbl_status.setText(f"Done! Sources used: {srcs}. You can still edit everything.")
        self.refresh_previews()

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

# ---------- Desktop Game Hub dialog ----------
class GameDetailDialog(QDialog):
    def __init__(self, parent, game):
        super().__init__(parent)
        self.game = game
        self.action = None
        self.setWindowTitle(game.get("title", "Game Hub"))
        self.setMinimumSize(640, 420)
        self.setStyleSheet("""
            QDialog { background:#15151e; color:white; }
            QPushButton { border-radius:12px; padding:12px 18px; font-size:14px; font-weight:bold; }
            QPushButton#play { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #2f7bff, stop:1 #00d4ff); color:white; }
            QPushButton#play:hover { border:2px solid white; }
            QPushButton#ghost { background:#2a2a3a; color:white; }
            QPushButton#ghost:hover { border:1px solid #4da3ff; }
            QPushButton#danger { background:#3a1e24; color:#ff9aa5; }
        """)
        h = QHBoxLayout(self)
        cov = QLabel()
        cov.setFixedSize(220, 320)
        cov.setStyleSheet("background:#0e0e14; border-radius:14px; border:1px solid #333; color:#888;")
        cov.setAlignment(Qt.AlignCenter)
        pm = QPixmap(game.get("cover", "")) if game.get("cover") else QPixmap()
        if not pm.isNull():
            cov.setPixmap(pm.scaled(220, 320, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
        else:
            cov.setText("🎮")
        h.addWidget(cov)
        v = QVBoxLayout()
        title = QLabel(game.get("title", ""))
        title.setStyleSheet("font-size:26px; font-weight:800;")
        title.setWordWrap(True)
        v.addWidget(title)
        desc = QLabel((game.get("description", "") or "No description.")[:400])
        desc.setWordWrap(True)
        desc.setStyleSheet("color:#bbbbbb; font-size:13px;")
        v.addWidget(desc, 1)
        path = QLabel("EXE: " + game.get("exe", ""))
        path.setWordWrap(True)
        path.setStyleSheet("color:#77778a; font-size:11px;")
        v.addWidget(path)
        btns = QHBoxLayout()
        self.b_play = QPushButton("▶  PLAY", objectName="play")
        self.b_edit = QPushButton("⚙  GAME SETTINGS", objectName="ghost")
        self.b_del = QPushButton("🗑", objectName="danger")
        self.b_del.setFixedWidth(52)
        btns.addWidget(self.b_play, 2)
        btns.addWidget(self.b_edit, 2)
        btns.addWidget(self.b_del)
        v.addLayout(btns)
        h.addLayout(v, 1)
        self.b_play.clicked.connect(lambda: (setattr(self, "action", "play"), self.accept()))
        self.b_edit.clicked.connect(lambda: (setattr(self, "action", "edit"), self.accept()))
        self.b_del.clicked.connect(lambda: (setattr(self, "action", "delete"), self.accept()))

class SettingsDialog(QDialog):
    def __init__(self, parent, st):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(460)
        lay = QFormLayout(self)
        self.sl = QSlider(Qt.Horizontal)
        self.sl.setRange(0, 100)
        self.sl.setValue(int(st.get("volume", 0.35) * 100))
        self.e_sgdb = QLineEdit(st.get("sgdb_key", ""))
        self.e_sgdb.setPlaceholderText("SteamGridDB API key (optional, for better covers)")
        self.e_rawg = QLineEdit(st.get("rawg_key", ""))
        self.e_rawg.setPlaceholderText("RAWG API key (optional, fallback)")
        lay.addRow("Menu music volume:", self.sl)
        lay.addRow("SteamGridDB key:", self.e_sgdb)
        lay.addRow("RAWG key:", self.e_rawg)
        info = QLabel("Controller is read via DS4Windows.\nCreate a Special Action for PS button -> press F9.\nMusic: put assets/menu.mp3\nBlip: put assets/blip.wav")
        info.setWordWrap(True)
        lay.addRow(info)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
    def values(self):
        return {"volume": self.sl.value() / 100.0, "sgdb_key": self.e_sgdb.text().strip(), "rawg_key": self.e_rawg.text().strip()}

# ---------- Main ----------
class Launcher(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Game Launcher")
        self.resize(1240, 740)
        self.games = load_games()
        self.settings = load_settings()
        self.sel = 0
        self.console_mode = False
        self.hub_open = False
        self.hub_focus = 0
        self.music_vol = self.settings.get("volume", 0.35)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(self.music_vol)
        self.player.setAudioOutput(self.audio)
        if MUSIC_FILE.exists():
            try:
                self.player.setSource(QUrl.fromLocalFile(str(MUSIC_FILE)))
                self.player.setLoops(QMediaPlayer.Infinite)
                self.player.play()
            except:
                pass

        self.root = QWidget()
        self.setCentralWidget(self.root)
        self.v = QVBoxLayout(self.root)
        self.v.setContentsMargins(0, 0, 0, 0)

        self.topbar = QWidget()
        self.topbar.setStyleSheet("background:#13131b; color:white;")
        th = QHBoxLayout(self.topbar)
        title = QLabel("  🎮  GAME LAUNCHER")
        title.setStyleSheet("font-size:18px; font-weight:800; letter-spacing:1px;")
        th.addWidget(title)
        th.addStretch()
        for txt, fn in [("+ Add Game", self.add_game), ("Settings", self.open_settings), ("🎮 Console Mode (F11)", self.enter_console)]:
            b = QPushButton(txt)
            b.clicked.connect(fn)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet("background:#2a2a3a; color:white; border-radius:10px; padding:9px 16px; font-weight:bold;")
            th.addWidget(b)
        self.v.addWidget(self.topbar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("background:#1a1a24; border:none;")
        self.grid_host = QWidget()
        self.grid_host.setStyleSheet("background:#1a1a24;")
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(18)
        self.grid.setContentsMargins(22, 22, 22, 22)
        self.scroll.setWidget(self.grid_host)
        self.v.addWidget(self.scroll, 1)

        # ---- Console (PS5 style) ----
        self.console = QWidget(self)
        self.console.setStyleSheet("background:black;")
        self.console.hide()
        cl = QVBoxLayout(self.console)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)

        self.bgA = QLabel(self.console)
        self.bgA.setScaledContents(True)
        self.bgB = QLabel(self.console)
        self.bgB.setScaledContents(True)
        self.bgB.hide()

        # top bar PS5
        self.console_top = QWidget()
        self.console_top.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 rgba(0,0,0,180), stop:1 rgba(0,0,0,0));")
        tl = QHBoxLayout(self.console_top)
        tl.setContentsMargins(28, 14, 28, 14)
        self.tab_explore = QLabel("Explore")
        self.tab_explore.setStyleSheet("color:#888892; font-size:17px; font-weight:600; background:transparent;")
        self.tab_games = QLabel("Games")
        self.tab_games.setStyleSheet("color:white; font-size:19px; font-weight:800; background:transparent; border-bottom:3px solid white; padding-bottom:2px;")
        tl.addWidget(self.tab_explore)
        tl.addSpacing(18)
        tl.addWidget(self.tab_games)
        tl.addStretch()
        self.lbl_user = QLabel("◉  Player 1")
        self.lbl_user.setStyleSheet("color:white; font-size:14px; background:transparent;")
        self.lbl_time = QLabel("--:--")
        self.lbl_time.setStyleSheet("color:white; font-size:18px; font-weight:700; background:transparent;")
        tl.addWidget(self.lbl_user)
        tl.addSpacing(14)
        tl.addWidget(self.lbl_time)
        cl.addWidget(self.console_top)

        cl.addStretch(1)
        self.lbl_bigtitle = QLabel("")
        self.lbl_bigtitle.setAlignment(Qt.AlignCenter)
        self.lbl_bigtitle.setStyleSheet("color:white; font-size:44px; font-weight:800; background:transparent;")
        self.lbl_bigtitle.setWordWrap(True)
        cl.addWidget(self.lbl_bigtitle)
        self.lbl_desc = QLabel("")
        self.lbl_desc.setAlignment(Qt.AlignCenter)
        self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setStyleSheet("color:#d6d6de; font-size:14px; background:transparent; padding:6px 110px;")
        cl.addWidget(self.lbl_desc)
        cl.addSpacing(8)

        self.strip_host = QWidget()
        self.strip_host.setStyleSheet("background:transparent;")
        self.strip = QHBoxLayout(self.strip_host)
        self.strip.setSpacing(20)
        self.strip.setAlignment(Qt.AlignCenter)
        self.strip.setContentsMargins(20, 10, 20, 10)
        cl.addWidget(self.strip_host)
        self.dots = QLabel("")
        self.dots.setAlignment(Qt.AlignCenter)
        self.dots.setStyleSheet("color:#888892; font-size:14px; background:transparent;")
        cl.addWidget(self.dots)
        cl.addStretch(1)
        self.hint = QLabel("◀ ▶  Move   •   ✕  Open Hub   •   ○  Back   •   PS  Exit Console")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setStyleSheet("color:#9a9aa8; font-size:13px; background:rgba(0,0,0,120); padding:12px;")
        cl.addWidget(self.hint)

        # floating symbols
        self.floaters = []
        for s in ["△", "○", "✕", "□", "△", "○", "✕", "□"]:
            lb = QLabel(s, self.console)
            lb.setStyleSheet("color:rgba(255,255,255,28); font-size:34px; background:transparent;")
            lb.hide()
            self.floaters.append(lb)
        self.float_timer = QTimer(self)
        self.float_timer.timeout.connect(self.move_floaters)
        self.float_timer.start(60)

        # Game Hub overlay inside console
        self.hub = QWidget(self.console)
        self.hub.setStyleSheet("background:rgba(5,5,12,235);")
        self.hub.hide()
        hl = QHBoxLayout(self.hub)
        hl.setContentsMargins(60, 60, 60, 60)
        self.hub_cover = QLabel()
        self.hub_cover.setFixedSize(260, 370)
        self.hub_cover.setStyleSheet("background:#0e0e14; border-radius:18px; border:2px solid #444; color:#888; font-size:64px;")
        self.hub_cover.setAlignment(Qt.AlignCenter)
        hl.addWidget(self.hub_cover)
        hv = QVBoxLayout()
        self.hub_title = QLabel("")
        self.hub_title.setStyleSheet("color:white; font-size:38px; font-weight:800;")
        self.hub_title.setWordWrap(True)
        hv.addWidget(self.hub_title)
        self.hub_desc = QLabel("")
        self.hub_desc.setWordWrap(True)
        self.hub_desc.setStyleSheet("color:#c9c9d4; font-size:14px;")
        hv.addWidget(self.hub_desc, 1)
        hb = QHBoxLayout()
        self.hub_b0 = QPushButton("▶  PLAY")
        self.hub_b1 = QPushButton("⚙  GAME SETTINGS")
        self.hub_b2 = QPushButton("‹ BACK")
        for b in [self.hub_b0, self.hub_b1, self.hub_b2]:
            b.setFixedHeight(56)
            b.setCursor(Qt.PointingHandCursor)
            hb.addWidget(b)
        self.hub_b0.clicked.connect(lambda: self.hub_activate(0))
        self.hub_b1.clicked.connect(lambda: self.hub_activate(1))
        self.hub_b2.clicked.connect(lambda: self.hub_activate(2))
        hv.addLayout(hb)
        hv.addWidget(QLabel("◀ ▶ choose  •  ✕ confirm  •  ○ close hub"), styleSheet="color:#888892; font-size:12px;")
        hl.addLayout(hv, 1)

        # Entry overlay FIRST (black with symbols + loading)
        self.entry = QWidget(self)
        self.entry.setStyleSheet("background:black;")
        self.entry.hide()
        el = QVBoxLayout(self.entry)
        el.setAlignment(Qt.AlignCenter)
        self.entry_sym = QLabel("△   ○   ✕   □")
        self.entry_sym.setAlignment(Qt.AlignCenter)
        self.entry_sym.setStyleSheet("color:white; font-size:64px; letter-spacing:18px; background:transparent;")
        el.addWidget(self.entry_sym)
        self.entry_txt = QLabel("Welcome back")
        self.entry_txt.setAlignment(Qt.AlignCenter)
        self.entry_txt.setStyleSheet("color:#bbbbc6; font-size:18px; background:transparent;")
        el.addWidget(self.entry_txt)
        self.entry_bar = QProgressBar()
        self.entry_bar.setFixedWidth(280)
        self.entry_bar.setRange(0, 100)
        self.entry_bar.setValue(0)
        self.entry_bar.setTextVisible(False)
        self.entry_bar.setStyleSheet("QProgressBar{background:#22222e; border-radius:8px; height:12px;} QProgressBar::chunk{background:white; border-radius:8px;}")
        el.addWidget(self.entry_bar, 0, Qt.AlignCenter)
        self.entry_op = None

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick_time)
        self.timer.start(1000)
        self.tick_time()

        self.pad = PadThread()
        self.pad.moveLeft.connect(lambda: self.move(-1))
        self.pad.moveRight.connect(lambda: self.move(1))
        self.pad.accept.connect(self.accept_action)
        self.pad.back.connect(self.back_action)
        self.pad.toggle.connect(self.toggle_mode)
        self.pad.start()

        F9Listener(lambda: self.toggle_mode_safe()).start()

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
        try:
            self.console.setGeometry(self.root.rect())
            self.entry.setGeometry(self.rect())
            self.bgA.setGeometry(self.console.rect())
            self.bgB.setGeometry(self.console.rect())
            self.hub.setGeometry(self.console.rect())
            if self.games and self.console_mode and not self.hub_open:
                self.paint_bg(self.current_bg(), instant=True)
        except:
            pass

    # ----- desktop -----
    def refresh_desktop(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        if not self.games:
            l = QLabel("No games yet. Click + Add Game, pick the .exe, then Auto Fetch.")
            l.setStyleSheet("color:white; font-size:15px;")
            l.setAlignment(Qt.AlignCenter)
            self.grid.addWidget(l, 0, 0)
            return
        cols = 4
        for i, g in enumerate(self.games):
            card = GameCard(g, i)
            card.clicked.connect(self.open_desktop_detail)
            self.grid.addWidget(card, i // cols, i % cols)

    def open_desktop_detail(self, idx):
        if idx < 0 or idx >= len(self.games:
            return
        # fix syntax guard
        pass

    def add_game(self):
        d = AddEditDialog(self, None, self.settings.get("sgdb_key", ""), self.settings.get("rawg_key", ""))
        if d.exec():
            data = d.result_data()
            if not data["title"] or not data["exe"]:
                QMessageBox.warning(self, "Missing", "Title and executable are required.")
                return
            self.games.append(data)
            save_games(self.games)
            self.sel = len(self.games) - 1
            self.refresh_desktop()
            self.refresh_console()

    def edit_game(self, idx):
        if idx < 0 or idx >= len(self.games):
            return
        d = AddEditDialog(self, self.games[idx], self.settings.get("sgdb_key", ""), self.settings.get("rawg_key", ""))
        if d.exec():
            self.games[idx] = d.result_data()
            save_games(self.games)
            self.refresh_desktop()
            self.refresh_console()

    def del_game(self, idx):
        if idx < 0 or idx >= len(self.games):
            return
        if QMessageBox.question(self, "Delete", f'Delete "{self.games[idx].get("title")}"?') == QMessageBox.Yes:
            self.games.pop(idx)
            self.sel = max(0, min(self.sel, len(self.games) - 1))
            save_games(self.games)
            self.refresh_desktop()
            self.refresh_console()

    def open_settings(self):
        d = SettingsDialog(self, self.settings)
        if d.exec():
            self.settings.update(d.values())
            save_settings(self.settings)
            self.music_vol = self.settings.get("volume", 0.35)
            try:
                self.audio.setVolume(self.music_vol)
            except:
                pass

    # ----- console enter/exit : entry FIRST then console -----
    def enter_console(self):
        if self.console_mode:
            return
        # show entry overlay first, console stays hidden
        self.entry.setGeometry(self.rect())
        self.entry.show()
        self.entry.raise_()
        self.entry_bar.setValue(0)
        self.entry_txt.setText("Welcome back")
        # pulse symbols
        self.entry_sym.setStyleSheet("color:white; font-size:64px; letter-spacing:18px; background:transparent;")
        self._entry_p = 0
        self._entry_timer = QTimer(self)
        self._entry_timer.timeout.connect(self.entry_tick)
        self._entry_timer.start(40)

    def entry_tick(self):
        self._entry_p += 2
        if self._entry_p > 100:
            self._entry_p = 100
        self.entry_bar.setValue(self._entry_p)
        if self._entry_p >= 100:
            try:
                self._entry_timer.stop()
            except:
                pass
            QTimer.singleShot(180, self.show_console_after_entry)

    def show_console_after_entry(self):
        self.entry.hide()
        self.console_mode = True
        self.hub_open = False
        self.hub.hide()
        self.topbar.hide()
        self.scroll.hide()
        self.console.setGeometry(self.root.rect())
        self.bgA.setGeometry(self.console.rect())
        self.bgB.setGeometry(self.console.rect())
        self.hub.setGeometry(self.console.rect())
        self.console.show()
        self.console.raise_()
        try:
            QApplication.setOverrideCursor(Qt.BlankCursor)
        except:
            pass
        # fade-in console
        try:
            from PySide6.QtWidgets import QGraphicsOpacityEffect
            eff = QGraphicsOpacityEffect(self.console)
            self.console.setGraphicsEffect(eff)
            a = QPropertyAnimation(eff, b"opacity")
            a.setDuration(550)
            a.setStartValue(0.0)
            a.setEndValue(1.0)
            a.setEasingCurve(QEasingCurve.InOutQuad)
            a.start()
            self._fade = a
        except:
            pass
        try:
            self.showFullScreen()
        except:
            pass
        # scatter floaters
        for lb in self.floaters:
            lb.setGeometry(random.randint(0, max(200, self.width() - 60)), random.randint(60, max(200, self.height() - 60)), 60, 50)
            lb.show()
        self.refresh_console()

    def exit_console(self):
        if not self.console_mode:
            return
        self.console_mode = False
        self.hub_open = False
        self.hub.hide()
        self.console.hide()
        self.topbar.show()
        self.scroll.show()
        try:
            QApplication.restoreOverrideCursor()
        except:
            pass
        try:
            self.showNormal()
            self.resize(1240, 740)
        except:
            pass
        for lb in self.floaters:
            lb.hide()

    def toggle_mode(self):
        if self.console_mode:
            self.exit_console()
        else:
            self.enter_console()

    def fade_widget(self, w, ms=350):
        try:
            from PySide6.QtWidgets import QGraphicsOpacityEffect
            eff = QGraphicsOpacityEffect(w)
            w.setGraphicsEffect(eff)
            a = QPropertyAnimation(eff, b"opacity")
            a.setDuration(ms)
            a.setStartValue(0.0)
            a.setEndValue(1.0)
            a.setEasingCurve(QEasingCurve.InOutQuad)
            a.start()
            self._fa = a
        except:
            pass

    def tick_time(self):
        try:
            self.lbl_time.setText(time.strftime("%H:%M"))
        except:
            pass

    def move_floaters(self):
        if not self.console_mode:
            return
        try:
            for lb in self.floaters:
                g = lb.geometry()
                y = g.y() - 1
                if y < 40:
                    y = self.console.height() - 60
                lb.move(g.x(), y)
        except:
            pass

    def current_bg(self):
        if not self.games:
            return ""
        g = self.games[max(0, min(self.sel, len(self.games) - 1))]
        return g.get("background", "") or g.get("cover", "") or ""

    def paint_bg(self, path, instant=False):
        # crossfade bgA/bgB
        try:
            pm = QPixmap(path) if path and os.path.exists(path) else QPixmap()
            if pm.isNull():
                self.bgA.setPixmap(QPixmap())
                self.bgA.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #0b0b18, stop:1 #1e2a5a);")
                self.bgB.hide()
                return
            scaled = pm.scaled(self.console.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            # alternate
            if not instant and not self.bgB.isHidden():
                self.bgA.setPixmap(scaled)
                self.bgB.hide()
                self.fade_widget(self.bgA, 450)
            elif not instant:
                self.bgB.setPixmap(scaled)
                self.bgB.setGeometry(self.console.rect())
                self.bgB.show()
                self.bgB.raise_()
                self.console_top.raise_()
                self.fade_widget(self.bgB, 450)
            else:
                self.bgA.setPixmap(scaled)
                self.bgA.setGeometry(self.console.rect())
                self.bgB.hide()
        except Exception as e:
            print(e)

    def move(self, d):
        if not self.console_mode:
            return
        if not self.games:
            return
        if self.hub_open:
            self.hub_focus = (self.hub_focus + d) % 3
            self.paint_hub_focus()
            return
        self.sel = (self.sel + d) % len(self.games)
        self.refresh_console(animated=True)

    def accept_action(self):
        if not self.console_mode:
            if self.games:
                self.open_desktop_detail(self.sel)
            return
        if self.hub_open:
            self.hub_activate(self.hub_focus)
        else:
            self.open_hub(self.sel)

    def back_action(self):
        if not self.console_mode:
            return
        if self.hub_open:
            self.close_hub()
        else:
            self.exit_console()

    def refresh_console(self, animated=False):
        while self.strip.count():
            w = self.strip.takeAt(0).widget()
            if w:
                w.deleteLater()
        if not self.games:
            self.lbl_bigtitle.setText("No games yet")
            self.lbl_desc.setText("Exit console mode and click + Add Game.")
            self.dots.setText("")
            self.paint_bg("", instant=True)
            return
        self.sel = max(0, min(self.sel, len(self.games) - 1))
        g = self.games[self.sel]
        self.lbl_bigtitle.setText(g.get("title", ""))
        self.lbl_desc.setText((g.get("description", "") or "Press ✕ to open Game Hub.")[:240])
        if animated:
            self.fade_widget(self.lbl_bigtitle, 280)
        # dots
        s = ""
        for i in range(len(self.games)):
            s += "● " if i == self.sel else "○ "
        self.dots.setText(s.strip())
        # bg crossfade
        self.paint_bg(self.current_bg(), instant=not animated)
        # strip PS5 style: selected big with white border + glow, others small dim
        for i, gg in enumerate(self.games):
            is_sel = (i == self.sel)
            b = QPushButton()
            b.setCursor(Qt.PointingHandCursor)
            if is_sel:
                b.setFixedSize(196, 236)
            else:
                b.setFixedSize(148, 188)
            cpm = QPixmap(gg.get("cover", "")) if gg.get("cover") else QPixmap()
            if not cpm.isNull():
                sz = QSize(176, 176) if is_sel else QSize(128, 128)
                b.setIcon(cpm)
                b.setIconSize(sz)
                b.setText("\n" + gg.get("title", "")[:18])
            else:
                b.setText("🎮\n" + gg.get("title", "")[:18])
            if is_sel:
                b.setStyleSheet("background:#2b2b40; color:white; border:3px solid white; border-radius:18px; font-weight:800;")
            else:
                b.setStyleSheet("background:rgba(36,36,52,200); color:#9a9aa8; border-radius:14px; border:1px solid #3a3a4d;")
            b.clicked.connect(lambda _, idx=i: (setattr(self, "sel", idx), self.open_hub(idx)))
            self.strip.addWidget(b, 0, Qt.AlignVCenter)

    # ----- Hub (dedicated game page in console) -----
    def open_hub(self, idx):
        if idx < 0 or idx >= len(self.games):
            return
        self.sel = idx
        self.hub_open = True
        self.hub_focus = 0
        g = self.games[idx]
        self.hub_title.setText(g.get("title", ""))
        self.hub_desc.setText((g.get("description", "") or "No description.")[:500] + f"\n\nEXE: {g.get('exe','')}")
        pm = QPixmap(g.get("cover", "")) if g.get("cover") else QPixmap()
        if not pm.isNull():
            self.hub_cover.setPixmap(pm.scaled(260, 370, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
            self.hub_cover.setText("")
        else:
            self.hub_cover.setPixmap(QPixmap())
            self.hub_cover.setText("🎮")
        self.hub.setGeometry(self.console.rect())
        self.hub.show()
        self.hub.raise_()
        self.fade_widget(self.hub, 300)
        self.paint_hub_focus()
        play_blip()

    def close_hub(self):
        self.hub_open = False
        self.hub.hide()
        self.refresh_console(animated=False)

    def paint_hub_focus(self):
        styles_sel = "background:white; color:black; border:2px solid white;"
        styles_n = "background:#2a2a3a; color:white; border:1px solid #4a4a5e;"
        for i, b in enumerate([self.hub_b0, self.hub_b1, self.hub_b2]):
            b.setStyleSheet(styles_sel if i == self.hub_focus else styles_n)

    def hub_activate(self, i=None):
        if i is None:
            i = self.hub_focus
        if i == 0:
            idx = self.sel
            self.close_hub()
            self.launch(idx)
        elif i == 1:
            idx = self.sel
            # open edit as dialog over console (mouse needed once) - also allow pad back to close
            self.edit_game(idx)
            # refresh hub text
            if 0 <= idx < len(self.games):
                g = self.games[idx]
                self.hub_title.setText(g.get("title", ""))
                self.hub_desc.setText((g.get("description", "") or "")[:500])
                pm = QPixmap(g.get("cover", "")) if g.get("cover") else QPixmap()
                if not pm.isNull():
                    self.hub_cover.setPixmap(pm.scaled(260, 370, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
        else:
            self.close_hub()

    # ----- launch -----
    def launch(self, idx):
        if idx < 0 or idx >= len(self.games):
            return
        g = self.games[idx]
        exe = g.get("exe", "")
        if not exe or not os.path.exists(exe):
            QMessageBox.warning(self, "Error", "Game file not found. Open Game Settings and fix the path.")
            return
        play_blip()
        try:
            self.audio.setVolume(self.music_vol * 0.2)
        except:
            pass
        try:
            if exe.lower().endswith(".lnk"):
                os.startfile(exe)
                QTimer.singleShot(8000, self.on_game_end)
            else:
                folder = os.path.dirname(exe) or "."
                self.running_proc = subprocess.Popen([exe], cwd=folder)
                threading.Thread(target=self.wait_proc, args=(self.running_proc,), daemon=True).start()
            self.lbl_desc.setText("Running... Close the game to return to launcher.")
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Could not launch:\n{e}")
            try:
                self.audio.setVolume(self.music_vol)
            except:
                pass

    def wait_proc(self, p):
        try:
            p.wait()
        except:
            pass
        QTimer.singleShot(0, self.on_game_end)

    def on_game_end(self):
        try:
            self.audio.setVolume(self.music_vol)
        except:
            pass
        try:
            self.show()
            self.raise_()
            self.activateWindow()
        except:
            pass
        self.refresh_console(animated=False)

    def closeEvent(self, e):
        try:
            self.pad.stop()
            self.pad.wait(500)
        except:
            pass
        super().closeEvent(e)


# patch missing method (kept outside to avoid indent error during generation)
def _open_desktop_detail(self, idx):
    if idx < 0 or idx >= len(self.games):
        return
    self.sel = idx
    dlg = GameDetailDialog(self, self.games[idx])
    if dlg.exec():
        if dlg.action == "play":
            self.launch(idx)
        elif dlg.action == "edit":
            self.edit_game(idx)
        elif dlg.action == "delete":
            self.del_game(idx)

Launcher.open_desktop_detail = _open_desktop_detail

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = Launcher()
    w.show()
    sys.exit(app.exec())