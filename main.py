# -*- coding: utf-8 -*-
"""TIMER MAXDIS - Kivy + Android Foreground Service.

Versi dasar UI/alur enam lorong dipertahankan. Pada Android, timer, alarm,
notifikasi persisten, dan wake lock dijalankan oleh services/timer_service.py.

Fitur tambahan:
- Tombol BATALKAN TIMER hanya tampil saat timer berjalan.
- Pembatalan meminta konfirmasi terlebih dahulu.
- Timer dan foreground service tetap berjalan selama popup konfirmasi terbuka.
- Tombol CANCEL menutup popup tanpa mengubah timer.
- Tombol YA membatalkan dan mereset lorong aktif saja.
"""
import json
import math
import os
import time
import webbrowser
from urllib.parse import quote

from kivy.app import App
from kivy.clock import Clock
from kivy.core.audio import SoundLoader
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import ListProperty, NumericProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivy.utils import get_color_from_hex as hx
from kivy.utils import platform

Window.clearcolor = hx("#f5f5f5")
Window.softinput_mode = "below_target"

APP_VERSION = "2026.12.26.3"
MENU_URL = "https://apktoko.arinex.my.id/menu.html"
LORONG = [
    ("L01", "LORONG 1"),
    ("L02", "LORONG 2"),
    ("L03", "LORONG 3"),
    ("L04", "LORONG 4"),
    ("L05", "LORONG 5"),
    ("L06", "LORONG 6"),
]
N = len(LORONG)
ALARM_GAP_S = 5
DEFAULT_SCHEDULE_TIMES = ["02:00", "09:00", "14:00", "20:00"]


def valid_schedule_time(value):
    """Validasi jam format 24 jam HH:MM."""
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        return False
    try:
        hour, minute = value.split(":")
        hour, minute = int(hour), int(minute)
        return 0 <= hour <= 23 and 0 <= minute <= 59
    except (TypeError, ValueError):
        return False
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ALARM_PATH = os.path.join(BASE_DIR, "notifikasi.mp3")
OVERLAY = (0.06, 0.09, 0.16, 0.72)

# DISPLAY_ONLY_DIAGNOSTIC_TEXT: beberapa string yang tampak seperti kode/error
# sengaja dipakai sebagai teks UI/label informasi. Jangan dieksekusi atau dibersihkan.

# ---------------------------------------------------------------
# Layar tetap menyala hanya saat UI aktif (Android).
# Wake lock yang menjaga CPU saat aplikasi di latar belakang dikelola
# oleh services/timer_service.py.
# ---------------------------------------------------------------
_android_keep_on = None
if platform == "android":
    try:
        from android.runnable import run_on_ui_thread
        from jnius import autoclass

        @run_on_ui_thread
        def _android_keep_on(flag):
            try:
                activity = autoclass("org.kivy.android.PythonActivity").mActivity
                params = autoclass("android.view.WindowManager$LayoutParams")
                window = activity.getWindow()
                if flag:
                    window.addFlags(params.FLAG_KEEP_SCREEN_ON)
                else:
                    window.clearFlags(params.FLAG_KEEP_SCREEN_ON)
            except Exception as exc:  # noqa: BLE001
                print("Keep screen on:", exc)
    except Exception as exc:  # noqa: BLE001
        print("Android helper tidak tersedia:", exc)
        _android_keep_on = None


# ---------------------------------------------------------------
# Utilitas
# ---------------------------------------------------------------
def now_ms():
    return int(time.time() * 1000)


def to_float(value):
    try:
        if isinstance(value, bool) or value is None:
            return None
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def to_int(value):
    number = to_float(value)
    if number is None or number != int(number):
        return None
    return int(number)


def format_duration(total):
    total = max(0, int((to_float(total) or 0) + 0.5))
    hours, minutes, seconds = total // 3600, (total % 3600) // 60, total % 60
    if hours > 0:
        return "%02d:%02d:%02d" % (hours, minutes, seconds)
    return "%02d:%02d" % (minutes, seconds)


def format_datetime(ts):
    if not ts:
        return "-"
    return time.strftime("%d/%m/%Y %H.%M.%S", time.localtime(ts / 1000.0))


def get_shift(ts):
    hour = time.localtime(ts / 1000.0).tm_hour
    if 2 <= hour < 6:
        return "SHIFT 3"
    if 9 <= hour < 16:
        return "SHIFT 1"
    if 21 <= hour < 24:
        return "SHIFT 2"
    return "DI LUAR SHIFT"


def valid_qty(value):
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= 10 ** 9


class Store(object):
    """Penyimpanan JSON sederhana (pengganti localStorage)."""

    def __init__(self, path):
        self.path = path
        self.data = {}
        try:
            with open(path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                self.data = loaded
        except Exception:  # noqa: BLE001
            self.data = {}

    def _save(self):
        try:
            folder = os.path.dirname(self.path)
            if folder:
                os.makedirs(folder, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh)
            os.replace(tmp, self.path)
        except Exception as exc:  # noqa: BLE001
            print("Gagal menyimpan:", exc)

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value
        self._save()

    def remove(self, key):
        if key in self.data:
            del self.data[key]
            self._save()


# ---------------------------------------------------------------
# Widget dasar
# ---------------------------------------------------------------
class Lbl(Label):
    def __init__(self, **kw):
        kw.setdefault("halign", "left")
        kw.setdefault("valign", "middle")
        kw.setdefault("color", hx("#333333"))
        super().__init__(**kw)
        self.bind(size=self._sync)
        self._sync()

    def _sync(self, *args):
        self.text_size = self.size


class WrapLabel(Label):
    def __init__(self, **kw):
        kw.setdefault("halign", "left")
        kw.setdefault("color", hx("#333333"))
        kw.setdefault("size_hint_y", None)
        super().__init__(**kw)
        self.bind(width=self._w, texture_size=self._h)

    def _w(self, *args):
        self.text_size = (self.width, None)

    def _h(self, *args):
        self.height = self.texture_size[1]


class Box(BoxLayout):
    bg = ListProperty([0, 0, 0, 0])
    radius = NumericProperty(0)
    border_c = ListProperty([0, 0, 0, 0])
    bar = ListProperty([0, 0, 0, 0])
    divider = ListProperty([0, 0, 0, 0])

    def __init__(self, **kw):
        super().__init__(**kw)
        with self.canvas.before:
            self._bc = Color(rgba=self.bg)
            self._br = RoundedRectangle(pos=self.pos, size=self.size, radius=[0])
            self._barc = Color(rgba=self.bar)
            self._bar = Rectangle(pos=self.pos, size=(dp(4), self.height))
        with self.canvas.after:
            self._bdc = Color(rgba=self.border_c)
            self._bd = Line(rounded_rectangle=(0, 0, 10, 10, 1), width=1)
            self._dvc = Color(rgba=self.divider)
            self._dv = Line(points=[0, 0, 0, 0], width=1)
        self.bind(
            pos=self._u, size=self._u, bg=self._u, radius=self._u,
            border_c=self._u, bar=self._u, divider=self._u,
        )
        self._u()

    def _u(self, *args):
        x, y = self.pos
        width, height = self.size
        radius = max(0, self.radius)
        self._bc.rgba = self.bg
        self._br.pos = self.pos
        self._br.size = self.size
        self._br.radius = [radius]
        self._barc.rgba = self.bar
        self._bar.pos = (x, y)
        self._bar.size = (dp(4), height)
        self._bdc.rgba = self.border_c
        self._bd.rounded_rectangle = (x, y, max(width, 2), max(height, 2), max(radius, 1))
        self._dvc.rgba = self.divider
        self._dv.points = [x, y, x + width, y]


class RBtn(Button):
    fill = ListProperty([0.9, 0.1, 0.14, 1])
    radius = NumericProperty(dp(10))

    def __init__(self, **kw):
        kw.setdefault("background_normal", "")
        kw.setdefault("background_down", "")
        kw["background_color"] = (0, 0, 0, 0)
        kw.setdefault("bold", True)
        super().__init__(**kw)
        with self.canvas.before:
            self._c = Color(rgba=self.fill)
            self._r = RoundedRectangle(pos=self.pos, size=self.size, radius=[self.radius])
        self.bind(pos=self._u, size=self._u, fill=self._u, radius=self._u, state=self._u)
        self._u()

    def _u(self, *args):
        fill = list(self.fill)
        if self.state == "down":
            fill = [fill[0] * 0.85, fill[1] * 0.85, fill[2] * 0.85, fill[3]]
        self._c.rgba = fill
        self._r.pos = self.pos
        self._r.size = self.size
        self._r.radius = [self.radius]


class Dot(Widget):
    def __init__(self, **kw):
        kw.setdefault("size_hint", (None, None))
        kw.setdefault("size", (dp(9), dp(9)))
        super().__init__(**kw)
        with self.canvas:
            Color(*hx("#4caf50"))
            self._e = Ellipse(pos=self.pos, size=self.size)
        self.bind(pos=self._u, size=self._u)

    def _u(self, *args):
        self._e.pos = self.pos
        self._e.size = self.size


class StatusIcon(Widget):
    def __init__(self, done=False, **kw):
        kw.setdefault("size_hint", (None, None))
        kw.setdefault("size", (dp(24), dp(24)))
        super().__init__(**kw)
        with self.canvas:
            Color(*(hx("#4caf50") if done else hx("#eeeeee")))
            self._e = Ellipse(pos=self.pos, size=self.size)
            Color(1, 1, 1, 1 if done else 0)
            self._l = Line(points=[0, 0, 0, 0, 0, 0], width=dp(1.8), cap="round", joint="round")
        self.bind(pos=self._u, size=self._u)
        self._u()

    def _u(self, *args):
        x, y = self.pos
        width, height = self.size
        self._e.pos = self.pos
        self._e.size = self.size
        self._l.points = [
            x + width * 0.27, y + height * 0.52,
            x + width * 0.43, y + height * 0.34,
            x + width * 0.74, y + height * 0.68,
        ]


class StepCircle(Label):
    """Lingkaran stepper 1-2-3."""

    def __init__(self, number, **kw):
        kw.setdefault("size_hint", (None, None))
        kw.setdefault("size", (dp(35), dp(35)))
        kw.setdefault("bold", True)
        kw.setdefault("color", (1, 1, 1, 1))
        super().__init__(text=str(number), **kw)
        with self.canvas.before:
            self._rc = Color(0, 94 / 255.0, 170 / 255.0, 0.15)
            self._re = Ellipse()
            self._cc = Color(*hx("#e0e0e0"))
            self._ce = Ellipse()
        self.bind(pos=self._u, size=self._u)
        self.mode = "idle"
        self._u()

    def set_mode(self, mode):
        self.mode = mode
        if mode == "active":
            self._cc.rgba = hx("#005eaa")
            self._rc.a = 0.15
        elif mode == "done":
            self._cc.rgba = hx("#4caf50")
            self._rc.a = 0
        else:
            self._cc.rgba = hx("#e0e0e0")
            self._rc.a = 0
        self._u()

    def _u(self, *args):
        ring = dp(4)
        self._re.pos = (self.x - ring, self.y - ring)
        self._re.size = (self.width + 2 * ring, self.height + 2 * ring)
        self._ce.pos = self.pos
        self._ce.size = self.size


class StepItem(BoxLayout):
    def __init__(self, number, label, **kw):
        super().__init__(orientation="vertical", **kw)
        anchor = AnchorLayout(anchor_x="center", anchor_y="top", size_hint_y=None, height=dp(40))
        self.circle = StepCircle(number)
        anchor.add_widget(self.circle)
        self.label = Lbl(text=label, halign="center", valign="top", font_size=sp(12), color=hx("#999999"))
        self.add_widget(anchor)
        self.add_widget(self.label)

    def set_mode(self, mode):
        self.circle.set_mode(mode)
        if mode == "active":
            self.label.color = hx("#005eaa")
            self.label.bold = True
        else:
            self.label.color = hx("#999999")
            self.label.bold = False


class Stepper(BoxLayout):
    def __init__(self, **kw):
        super().__init__(
            orientation="horizontal", size_hint_y=None, height=dp(86),
            padding=[dp(40), dp(20), dp(40), 0], **kw
        )
        with self.canvas.before:
            Color(1, 1, 1, 1)
            self._bg = Rectangle(pos=self.pos, size=self.size)
            Color(*hx("#e0e0e0"))
            self._ln = Line(points=[0, 0, 0, 0], width=dp(1.5))
        self.items = [StepItem(1, "Input"), StepItem(2, "Proses"), StepItem(3, "Selesai")]
        for item in self.items:
            self.add_widget(item)
        self.bind(pos=self._u, size=self._u)
        Clock.schedule_once(self._u, 0)
        self.set_step(1)

    def _u(self, *args):
        self._bg.pos = self.pos
        self._bg.size = self.size
        available = self.width - dp(80)
        if available <= 0:
            return
        segment = available / 3.0
        y = self.top - dp(20) - dp(17.5)
        self._ln.points = [
            self.x + dp(40) + segment / 2.0, y,
            self.x + dp(40) + segment * 2.5, y,
        ]

    def set_step(self, step):
        modes = ["idle", "idle", "idle"]
        if step == 1:
            modes[0] = "active"
        elif step == 2:
            modes = ["done", "active", "idle"]
        elif step == 3:
            modes = ["done", "done", "active"]
        for item, mode in zip(self.items, modes):
            item.set_mode(mode)


class Ring(FloatLayout):
    progress = NumericProperty(1.0)
    c_arc = ListProperty([0.9, 0.1, 0.14, 1])
    c_track = ListProperty([0.9, 0.91, 0.92, 1])
    c_inner = ListProperty([1, 1, 1, 1])

    def __init__(self, **kw):
        super().__init__(**kw)
        with self.canvas.before:
            self._ct = Color(rgba=self.c_track)
            self._et = Ellipse()
            self._ca = Color(rgba=self.c_arc)
            self._ea = Ellipse(angle_start=0, angle_end=360)
            self._ci = Color(rgba=self.c_inner)
            self._ei = Ellipse()
        self.time_lbl = Label(
            text="00:00", font_size=sp(50), bold=True, color=hx("#222222"),
            size_hint=(1, None), height=dp(70),
            pos_hint={"center_x": 0.5, "center_y": 0.56},
        )
        self.cap_lbl = Label(
            text="SISA WAKTOS", font_size=sp(20), bold=True, color=hx("#9ca3af"),
            size_hint=(1, None), height=dp(20),
            pos_hint={"center_x": 0.5, "center_y": 0.33},
        )
        self.add_widget(self.time_lbl)
        self.add_widget(self.cap_lbl)
        self.bind(
            pos=self._u, size=self._u, progress=self._u,
            c_arc=self._u, c_track=self._u, c_inner=self._u,
        )
        self._u()

    def _u(self, *args):
        diameter = max(dp(40), min(self.width, self.height) - dp(8))
        px = self.center_x - diameter / 2.0
        py = self.center_y - diameter / 2.0
        self._ct.rgba = self.c_track
        self._et.pos = (px, py)
        self._et.size = (diameter, diameter)
        self._ca.rgba = self.c_arc
        self._ea.pos = (px, py)
        self._ea.size = (diameter, diameter)
        self._ea.angle_start = 0
        self._ea.angle_end = max(0.0, min(1.0, self.progress)) * 360.0
        pad = dp(10)
        self._ci.rgba = self.c_inner
        self._ei.pos = (px + pad, py + pad)
        self._ei.size = (max(1, diameter - 2 * pad), max(1, diameter - 2 * pad))


class ConveyorAnim(Widget):
    """Animasi sederhana pengganti display.mp4."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.phase = 0.0
        with self.canvas:
            Color(*hx("#f4f6f8"))
            self._bg = RoundedRectangle(radius=[dp(18)])
            Color(*hx("#d1d5db"))
            self._belt = Rectangle()
            self._boxes = []
            for index in range(5):
                Color(*hx("#005eaa" if index % 2 == 0 else "#e51b23"))
                self._boxes.append(Rectangle())
        self.bind(pos=self._layout, size=self._layout)
        self._layout()

    def _layout(self, *args):
        x, y = self.pos
        width, height = self.size
        self._bg.pos = self.pos
        self._bg.size = self.size
        belt_h = dp(10)
        belt_y = y + height * 0.28
        self._belt.pos = (x + dp(8), belt_y)
        self._belt.size = (max(0, width - dp(16)), belt_h)
        box_w = dp(28)
        span = max(0, width - dp(16) - box_w)
        for index, rect in enumerate(self._boxes):
            fraction = (index / 5.0 + self.phase) % 1.0
            rect.pos = (x + dp(8) + fraction * span, belt_y + belt_h)
            rect.size = (box_w, box_w)

    def step(self, dt):
        self.phase = (self.phase + dt * 0.25) % 1.0
        self._layout()


# ---------------------------------------------------------------
# Aplikasi utama
# ---------------------------------------------------------------
class MaxdisRoot(BoxLayout):
    def __init__(self, store, **kw):
        super().__init__(orientation="vertical", **kw)
        self.store = store
        # File kontrol ini dibaca oleh proses service Android yang terpisah.
        self.service_control_path = os.path.join(
            os.path.dirname(self.store.path), "timer_service.json"
        )
        self.schedule_event_path = os.path.join(
            os.path.dirname(self.store.path), "schedule_event.json"
        )
        self.schedule_poll_ev = None
        self.schedule_alarm_modal = None
        self.active_schedule_event_id = None
        self.cur = 0
        self.cur_qty = 0
        self.total_s = 0
        self.t_end = 0
        self.t_start = 0
        self.is_running = False
        self.qty_history = [None] * N
        self.completed = [False] * N
        self.session_start = 0
        self.records = []
        self.pending_timer = None
        self.pending_completed = False
        self.pending_results = False
        self.timer_ev = None
        self.anim_ev = None
        self.alarm_active = False
        self.repeat_ev = None
        self.sound = None
        self.track_ev = None
        self.track_index = None
        self.coach_step = 0
        self.timer_shown = False
        self.next_visible = False
        self.flash_ev = None
        self.flash_on = False
        self.inputs = []
        self._build_ui()
        self._build_timer_modal()
        self.process_startup()
        self.render_list()
        Clock.schedule_once(self.after_start, 0.6)

    # ----------------------------- UI utama
    def _build_ui(self):
        header = Box(
            orientation="horizontal", size_hint_y=None, height=dp(56),
            padding=[dp(14), dp(8)], spacing=dp(10), bg=[1, 1, 1, 1],
        )
        self.btn_menu = RBtn(
            text="MENU", size_hint=(None, 1), width=dp(64), fill=[1, 1, 1, 1],
            color=hx("#555555"), font_size=sp(14),
        )
        self.btn_menu.bind(on_release=self.on_menu)
        self.btn_so_cup = RBtn(
            text="SO CUP", size_hint=(None, 1), width=dp(78),
            fill=hx("#005eaa"), color=(1, 1, 1, 1),
            font_size=sp(12), radius=dp(5),
        )
        self.btn_so_cup.bind(on_release=self.open_so_cup)
        title = Lbl(text="TIMER", bold=True, font_size=sp(20))
        self.btn_timer = RBtn(
            text="SET", size_hint=(None, 1), width=dp(74), fill=hx("#e51b23"),
            color=(1, 1, 1, 1), font_size=sp(13), radius=dp(5),
        )
        self.btn_timer.bind(on_release=self.on_timer_header)
        header.add_widget(self.btn_menu)
        header.add_widget(self.btn_so_cup)
        header.add_widget(title)
        header.add_widget(self.btn_timer)
        self.add_widget(header)

        self.stepper = Stepper()
        self.add_widget(self.stepper)

        scroll = ScrollView(do_scroll_x=False)
        content = BoxLayout(
            orientation="vertical", size_hint_y=None,
            padding=dp(15), spacing=dp(15),
        )
        content.bind(minimum_height=content.setter("height"))

        info = Box(
            orientation="vertical", size_hint_y=None, height=dp(90), padding=dp(14),
            bg=hx("#fff9c4"), border_c=hx("#fad114"), radius=dp(6),
        )
        info_label = WrapLabel(
            markup=True, halign="center", font_size=sp(13),
            text=(
                "[b]Isi Qty lalu tekan ENTER untuk mulai.[/b]\n"
                "[color=ff0000][b]Jangan menutup aplikasi saat timer berjalan. "
                "Timer latar belakang dikelola oleh service Android.[/b][/color]"
            ),
        )
        info.add_widget(info_label)
        info_label.bind(height=lambda inst, h: setattr(info, "height", h + dp(28)))
        content.add_widget(info)

        container = Box(
            orientation="vertical", size_hint_y=None, bg=[1, 1, 1, 1],
            border_c=hx("#dddddd"), radius=dp(6),
        )
        container.bind(minimum_height=container.setter("height"))
        list_header = Box(
            orientation="horizontal", size_hint_y=None, height=dp(44),
            padding=[dp(15), 0], bg=hx("#e51b23"),
        )
        list_header.add_widget(Lbl(
            text="Detail Lorong", bold=True, color=(1, 1, 1, 1), font_size=sp(14)
        ))
        list_header.add_widget(Lbl(
            text="Qty", bold=True, color=(1, 1, 1, 1), font_size=sp(14),
            halign="center", size_hint_x=None, width=dp(80),
        ))
        list_header.add_widget(Lbl(
            text="Status", bold=True, color=(1, 1, 1, 1), font_size=sp(14),
            halign="right", size_hint_x=None, width=dp(50),
        ))
        container.add_widget(list_header)
        self.list_box = BoxLayout(orientation="vertical", size_hint_y=None)
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        container.add_widget(self.list_box)
        content.add_widget(container)
        scroll.add_widget(content)
        self.add_widget(scroll)

    def render_list(self):
        self.list_box.clear_widgets()
        self.inputs = []
        for index, (code, name) in enumerate(LORONG):
            active = index == self.cur
            row = Box(
                orientation="horizontal", size_hint_y=None, height=dp(66),
                padding=[dp(15), dp(8)], spacing=dp(4),
                bg=hx("#e3f2fd") if active else [1, 1, 1, 1],
                bar=hx("#005eaa") if active else [0, 0, 0, 0],
                divider=hx("#eeeeee") if index < N - 1 else [0, 0, 0, 0],
            )
            info = BoxLayout(orientation="vertical")
            info.add_widget(Lbl(
                text=code, font_size=sp(12), color=hx("#888888"), valign="bottom"
            ))
            info.add_widget(Lbl(text=name, bold=True, font_size=sp(14), valign="top"))
            row.add_widget(info)

            disabled = index != self.cur or self.completed[index] or self.is_running
            anchor = AnchorLayout(size_hint_x=None, width=dp(80))
            wrap = Box(
                size_hint=(None, None), size=(dp(60), dp(42)), padding=dp(1),
                bg=hx("#f7f7f7") if disabled else [1, 1, 1, 1],
                border_c=hx("#cccccc"), radius=dp(5),
            )
            inp = TextInput(
                multiline=False, input_filter="int", input_type="number", hint_text="0",
                halign="center", font_size=sp(15), background_normal="",
                background_active="", background_disabled_normal="",
                background_color=(0, 0, 0, 0), foreground_color=hx("#333333"),
                disabled_foreground_color=hx("#777777"), hint_text_color=hx("#aaaaaa"),
                cursor_color=hx("#005eaa"), padding=[0, dp(10), 0, 0],
                write_tab=False, disabled=disabled,
            )
            if self.qty_history[index] is not None:
                inp.text = str(self.qty_history[index])
            inp.lorong_index = index
            inp.bind(on_text_validate=self.on_input_enter)
            wrap.add_widget(inp)
            anchor.add_widget(wrap)
            row.add_widget(anchor)
            self.inputs.append(inp)

            status_anchor = AnchorLayout(anchor_x="right", size_hint_x=None, width=dp(50))
            status_anchor.add_widget(StatusIcon(done=self.completed[index]))
            row.add_widget(status_anchor)
            self.list_box.add_widget(row)

        finished = self.cur < N and self.completed[self.cur] and self.next_visible
        if self.is_running:
            self.stepper.set_step(2)
        elif finished or all(self.completed):
            self.stepper.set_step(3)
        else:
            self.stepper.set_step(1)

    def focus_current_input(self, *args):
        if self.cur < N and self.cur < len(self.inputs):
            inp = self.inputs[self.cur]
            if not inp.disabled:
                inp.focus = True

    # ----------------------------- Popup umum
    def _modal(self, auto_dismiss=False):
        return ModalView(
            size_hint=(1, 1), auto_dismiss=auto_dismiss, background="",
            background_color=(0, 0, 0, 0), overlay_color=OVERLAY,
        )

    def alert(self, title, message):
        modal = self._modal(auto_dismiss=True)
        card = Box(
            orientation="vertical", size_hint=(0.88, None), height=dp(230),
            padding=dp(18), spacing=dp(10), bg=[1, 1, 1, 1], radius=dp(18),
        )
        card.add_widget(Lbl(
            text=title, bold=True, font_size=sp(18), color=hx("#e51b23"),
            size_hint_y=None, height=dp(30), halign="center",
        ))
        card.add_widget(Lbl(
            text=message, font_size=sp(14), color=hx("#475569"),
            halign="center", valign="top",
        ))
        button = RBtn(
            text="OK", size_hint_y=None, height=dp(48),
            color=(1, 1, 1, 1), font_size=sp(15),
        )
        button.bind(on_release=lambda *a: modal.dismiss(animation=False))
        card.add_widget(button)
        modal.add_widget(card)
        modal.open(animation=False)

    # ----------------------------- Kontrol Android Foreground Service
    def get_schedule_times(self):
        """Ambil empat jadwal valid yang tersimpan; gunakan default bila rusak."""
        values = self.store.get("schedule_times", DEFAULT_SCHEDULE_TIMES)
        if not isinstance(values, list) or len(values) != 4:
            return list(DEFAULT_SCHEDULE_TIMES)
        values = [str(value).strip() for value in values]
        if not all(valid_schedule_time(value) for value in values):
            return list(DEFAULT_SCHEDULE_TIMES)
        if len(set(values)) != 4:
            return list(DEFAULT_SCHEDULE_TIMES)
        return values

    def write_service_control(self, mode, **extra):
        """Tulis perintah atomik untuk service Android, beserta jadwal aktif."""
        if platform != "android":
            return
        data = {
            "mode": str(mode),
            "state_path": self.store.path,
            "schedule_times": self.get_schedule_times(),
            "ack_schedule_id": str(
                self.store.get("schedule_ack_event_id", "")
            ),
        }
        data.update(extra)
        try:
            folder = os.path.dirname(self.service_control_path)
            os.makedirs(folder, exist_ok=True)
            temp_path = self.service_control_path + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
                fh.flush()
            os.replace(temp_path, self.service_control_path)
        except Exception as exc:  # noqa: BLE001
            print("Gagal menulis kontrol service:", exc)

    def start_android_service(self):
        """Mulai/restart foreground service scheduler dan timer Android."""
        if platform != "android":
            return True
        try:
            from jnius import autoclass

            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            package_id = str(activity.getPackageName())
            service_class = autoclass(package_id + ".ServiceTimerbackground")
            argument = json.dumps({
                "control_path": self.service_control_path,
                "alarm_path": ALARM_PATH,
                "state_path": self.store.path,
                "event_path": self.schedule_event_path,
            })
            service_class.start(
                activity,
                "",
                "TIMER MAXDIS",
                "Timer dan alarm jadwal aktif",
                argument,
            )
            return True
        except Exception as exc:  # noqa: BLE001
            print("Gagal menjalankan Android foreground service:", exc)
            return False

    def set_service_mode(self, mode, start_if_needed=False, **extra):
        """Perbarui mode service tanpa menghilangkan konfigurasi scheduler."""
        if platform != "android":
            return True
        self.write_service_control(mode, **extra)
        if start_if_needed:
            return self.start_android_service()
        return True

    def sync_schedule_service(self, start_if_needed=True):
        """Sinkronkan timer/alarm UI dengan service; scheduler tetap hidup."""
        extra = {}
        if self.is_running:
            mode = "timer"
            extra = {
                "index": self.cur,
                "qty": self.cur_qty,
                "end": self.t_end,
                "label": LORONG[self.cur][1],
            }
        elif isinstance(self.pending_timer, dict):
            saved = self.pending_timer
            index = to_int(saved.get("index"))
            if index is None or not 0 <= index < N:
                index = 0
            mode = "timer"
            extra = {
                "index": index,
                "qty": saved.get("qty", 0),
                "end": saved.get("end", 0),
                "label": LORONG[index][1],
            }
        elif self.alarm_active:
            mode = "alarm"
            extra = {
                "index": self.cur,
                "qty": self.cur_qty,
                "end": 0,
                "label": LORONG[self.cur][1] if 0 <= self.cur < N else "TIMER",
            }
        elif self.cur > 0 or any(self.completed):
            mode = "standby"
            extra = {"index": self.cur, "end": 0, "label": "Menunggu lorong berikutnya"}
        else:
            mode = "schedule"
        return self.set_service_mode(
            mode,
            start_if_needed=start_if_needed,
            schedule_times=self.get_schedule_times(),
            **extra
        )

    def ensure_scheduler_service(self):
        """Pastikan scheduler tetap hidup sekalipun timer tidak sedang berjalan."""
        return self.sync_schedule_service(start_if_needed=True)

    def start_schedule_event_polling(self):
        if self.schedule_poll_ev is None:
            self.schedule_poll_ev = Clock.schedule_interval(
                self.poll_schedule_event, 1.0
            )
        Clock.schedule_once(self.poll_schedule_event, 0.25)

    def sync_schedule_times(self, new_times):
        """Kirim jadwal terbaru tanpa memutus timer/alarm yang sedang berjalan."""
        return self.sync_schedule_service(start_if_needed=True)

    def open_schedule_settings(self, *args):
        """Popup pengaturan empat jam alarm dari tombol SET dashboard."""
        times = self.get_schedule_times()
        modal = self._modal(auto_dismiss=False)
        card = Box(
            orientation="vertical", size_hint=(0.90, None), height=dp(405),
            padding=dp(18), spacing=dp(9), bg=[1, 1, 1, 1], radius=dp(18),
        )
        card.add_widget(Lbl(
            text="PENGATURAN ALARM", bold=True, font_size=sp(18),
            color=hx("#e51b23"), halign="center",
            size_hint_y=None, height=dp(32),
        ))
        card.add_widget(Lbl(
            text="Atur empat jadwal peringatan harian (format 24 jam).",
            font_size=sp(12), color=hx("#64748b"), halign="center",
            size_hint_y=None, height=dp(32),
        ))

        inputs = []
        for index, value in enumerate(times):
            row = BoxLayout(
                orientation="horizontal", size_hint_y=None,
                height=dp(48), spacing=dp(10),
            )
            row.add_widget(Lbl(
                text="JADWAL %d" % (index + 1), bold=True,
                font_size=sp(13), color=hx("#334155"),
            ))
            row.add_widget(Widget())
            field = TextInput(
                text=value, hint_text="HH:MM", multiline=False,
                size_hint=(None, 1), width=dp(112), halign="center",
                font_size=sp(17), input_type="text",
                background_normal="", background_active="",
                background_color=hx("#f1f5f9"), foreground_color=hx("#111827"),
                cursor_color=hx("#005eaa"), padding=[dp(8), dp(10)],
            )
            inputs.append(field)
            row.add_widget(field)
            card.add_widget(row)

        card.add_widget(Lbl(
            text="Keempat waktu harus berbeda. Alarm aktif sampai dimatikan.",
            font_size=sp(11), color=hx("#64748b"), halign="center",
            size_hint_y=None, height=dp(28),
        ))

        buttons = BoxLayout(
            orientation="horizontal", size_hint_y=None,
            height=dp(46), spacing=dp(10),
        )
        cancel_button = RBtn(
            text="BATAL", fill=hx("#e5e7eb"),
            color=hx("#374151"), font_size=sp(13),
        )
        save_button = RBtn(
            text="SIMPAN", fill=hx("#e51b23"),
            color=(1, 1, 1, 1), font_size=sp(13),
        )
        cancel_button.bind(on_release=lambda *_: modal.dismiss(animation=False))

        def save_schedule(*_):
            new_times = [field.text.strip() for field in inputs]
            if not all(valid_schedule_time(value) for value in new_times):
                self.alert(
                    "Format waktu salah",
                    "Gunakan format HH:MM, misalnya 02:00 atau 14:30.",
                )
                return
            if len(set(new_times)) != 4:
                self.alert(
                    "Jadwal duplikat",
                    "Empat jadwal alarm harus memiliki waktu berbeda.",
                )
                return
            new_times.sort()
            self.store.set("schedule_times", new_times)
            ok = self.sync_schedule_times(new_times)
            modal.dismiss(animation=False)
            if ok:
                self.alert(
                    "Jadwal disimpan",
                    "Alarm harian: " + " | ".join(new_times),
                )
            else:
                self.alert(
                    "Jadwal tersimpan",
                    "Jadwal tersimpan di perangkat, tetapi service Android belum dapat dipastikan aktif.",
                )

        save_button.bind(on_release=save_schedule)
        buttons.add_widget(cancel_button)
        buttons.add_widget(save_button)
        card.add_widget(buttons)
        modal.add_widget(card)
        modal.open(animation=False)

    def reset_history_for_schedule(self, event_id):
        """Reset seluruh riwayat enam lorong tepat satu kali per event."""
        self.is_running = False
        self.pending_timer = None
        self.pending_completed = False
        self.pending_results = False

        self.stop_timer_loop()
        self.stop_anim()
        # Audio alarm jadwal berjalan di proses service, tidak dihentikan di sini.
        self.stop_alarm(stop_service=False)
        self.keep_awake(False)
        self.store.remove("timer")

        self.cur = 0
        self.cur_qty = 0
        self.total_s = 0
        self.t_start = 0
        self.t_end = 0
        self.qty_history = [0] * N
        self.completed = [False] * N
        self.session_start = 0
        self.records = []

        self.store.set("session", {
            "index": 0,
            "qtyHistory": [0] * N,
            "completedLorong": [False] * N,
            "sessionStartTimestampMs": 0,
            "sessionRecords": [],
        })
        self.store.set("schedule_reset_event_id", str(event_id))

        self.set_next_visible(False)
        self.set_cancel_visible(False)
        self.set_anim_visible(False)
        self.hide_timer_modal()
        self.render_list()

    def poll_schedule_event(self, dt=0):
        """Baca event yang ditulis service saat jam alarm tiba."""
        try:
            with open(self.schedule_event_path, "r", encoding="utf-8") as fh:
                event = json.load(fh)
        except (OSError, ValueError, TypeError):
            return

        if not isinstance(event, dict):
            return
        event_id = str(event.get("event_id", "")).strip()
        if not event_id:
            return

        reset_id = str(self.store.get("schedule_reset_event_id", ""))
        if reset_id != event_id:
            self.reset_history_for_schedule(event_id)

        ack_id = str(self.store.get("schedule_ack_event_id", ""))
        if event_id != ack_id:
            self.show_scheduled_alarm_popup(event)

    def show_scheduled_alarm_popup(self, event):
        event_id = str(event.get("event_id", ""))
        alarm_time = str(event.get("alarm_time", "--:--"))

        if self.schedule_alarm_modal is not None:
            if self.active_schedule_event_id == event_id:
                return
            try:
                self.schedule_alarm_modal.dismiss(animation=False)
            except Exception:
                pass

        self.active_schedule_event_id = event_id
        modal = self._modal(auto_dismiss=False)
        self.schedule_alarm_modal = modal
        card = Box(
            orientation="vertical", size_hint=(0.90, None), height=dp(285),
            padding=dp(20), spacing=dp(12), bg=[1, 1, 1, 1], radius=dp(20),
        )
        card.add_widget(Lbl(
            text="PERINGATAN JADWAL", bold=True, font_size=sp(19),
            color=hx("#e51b23"), halign="center",
            size_hint_y=None, height=dp(36),
        ))
        card.add_widget(Lbl(
            text=(
                "Alarm jadwal %s aktif.\n\n"
                "Seluruh riwayat timer L01–L06 telah direset menjadi 0."
            ) % alarm_time,
            font_size=sp(14), color=hx("#374151"), halign="center",
        ))
        button = RBtn(
            text="MATIKAN ALARM", size_hint_y=None, height=dp(50),
            fill=hx("#e51b23"), color=(1, 1, 1, 1), font_size=sp(14),
        )
        button.bind(
            on_release=lambda *_: self.acknowledge_scheduled_alarm(modal, event_id)
        )
        card.add_widget(button)
        modal.add_widget(card)
        modal.open(animation=False)

    def acknowledge_scheduled_alarm(self, modal, event_id):
        """Akui alarm; service kembali standby untuk jadwal berikutnya."""
        self.store.set("schedule_ack_event_id", str(event_id))
        self.active_schedule_event_id = None
        self.schedule_alarm_modal = None
        modal.dismiss(animation=False)
        self.set_service_mode(
            "schedule",
            start_if_needed=True,
            schedule_times=self.get_schedule_times(),
            ack_schedule_id=str(event_id),
        )
        Clock.schedule_once(self.focus_current_input, 0.2)

    # ----------------------------- Penyimpanan
    def save_timer(self):
        self.store.set("timer", {
            "running": True,
            "index": self.cur,
            "qty": self.cur_qty,
            "total": self.total_s,
            "end": self.t_end,
            "start": self.t_start,
        })

    def save_session(self):
        self.store.set("session", {
            "index": self.cur,
            "qtyHistory": self.qty_history,
            "completedLorong": self.completed,
            "sessionStartTimestampMs": self.session_start,
            "sessionRecords": self.records,
        })

    def clear_session(self):
        self.store.remove("session")
        self.qty_history = [None] * N
        self.completed = [False] * N
        self.cur = 0
        self.cur_qty = 0
        self.session_start = 0
        self.records = []
        self.pending_completed = False
        self.pending_results = False

    def load_session(self):
        session = self.store.get("session")
        if not isinstance(session, dict):
            return
        qty_history = session.get("qtyHistory")
        if isinstance(qty_history, list):
            output = []
            for index in range(N):
                value = to_int(qty_history[index]) if index < len(qty_history) else None
                output.append(value if value is not None and value >= 0 else None)
            self.qty_history = output
        completed = session.get("completedLorong")
        if isinstance(completed, list):
            self.completed = [index < len(completed) and completed[index] is True for index in range(N)]
        session_start = to_float(session.get("sessionStartTimestampMs"))
        self.session_start = session_start if session_start and session_start > 0 else 0
        session_records = session.get("sessionRecords")
        if isinstance(session_records, list):
            good_records = []
            for record in session_records:
                if not isinstance(record, dict):
                    continue
                index = to_int(record.get("index"))
                qty = to_int(record.get("qty"))
                start = to_float(record.get("start"))
                finish = to_float(record.get("finish"))
                if index is None or not (0 <= index < N) or not qty or qty <= 0:
                    continue
                if start is None or finish is None or finish < start:
                    continue
                alarm_duration = to_float(record.get("alarmDurationMs"))
                good_records.append({
                    "index": index,
                    "code": LORONG[index][0],
                    "qty": qty,
                    "start": start,
                    "finish": finish,
                    "alarmDurationMs": (
                        alarm_duration if alarm_duration is not None and alarm_duration >= 0 else 0
                    ),
                    "alarmActiveSince": None,
                    "alarmEndedAt": to_float(record.get("alarmEndedAt")),
                })
            good_records.sort(key=lambda item: item["index"])
            self.records = good_records
        index = to_int(session.get("index"))
        if index is not None and 0 <= index <= N:
            self.cur = index

    def find_record(self, index):
        for record in self.records:
            if record["index"] == index:
                return record
        return None

    # ----------------------------- Startup / recovery
    def process_startup(self):
        self.load_session()
        active = self.store.get("timer")
        if isinstance(active, dict) and active.get("running") is True:
            index = to_int(active.get("index"))
            if index is not None and 0 <= index < N:
                self.cur = index
            self.pending_timer = active
            return
        self.store.remove("timer")
        if self.cur < N and self.completed[self.cur]:
            self.pending_completed = True
        elif self.cur >= N:
            if len(self.records) == N:
                self.pending_results = True
            else:
                self.clear_session()

    def after_start(self, *args):
        # Mulai service saat aplikasi dibuka. Service tetap berjalan ketika UI pause.
        self.start_schedule_event_polling()
        self.sync_schedule_service(start_if_needed=True)

        if self.pending_timer:
            self.show_recovery()
        elif self.pending_completed:
            self.restore_completed()
        elif self.pending_results:
            self.show_result_popup()
        else:
            self.start_coach()

    def show_recovery(self):
        if not self.pending_timer:
            return
        modal = self._modal()
        card = Box(
            orientation="vertical", size_hint=(0.88, None), height=dp(330),
            padding=dp(20), spacing=dp(10), bg=[1, 1, 1, 1], radius=dp(20),
        )
        card.add_widget(Lbl(
            text="TIMER DIPULIHKAN", bold=True, font_size=sp(19),
            color=hx("#b45309"), halign="center", size_hint_y=None, height=dp(34),
        ))
        card.add_widget(Lbl(
            text=(
                "Aplikasi sebelumnya tertutup saat timer berjalan. Sisa waktu "
                "dihitung dari waktu akhir yang tersimpan. Tekan LANJUTKAN untuk "
                "meneruskan timer, atau RESET untuk mereset lorong aktif."
            ),
            font_size=sp(14), color=hx("#475569"), halign="center", valign="top",
        ))
        continue_button = RBtn(
            text="BATAL [LANJUTKAN]", size_hint_y=None, height=dp(48),
            fill=hx("#eef2f7"), color=hx("#334155"), font_size=sp(14),
        )
        reset_button = RBtn(
            text="OKE [RESET]", size_hint_y=None, height=dp(48),
            fill=hx("#e51b23"), color=(1, 1, 1, 1), font_size=sp(14),
        )
        continue_button.bind(
            on_release=lambda *a: (modal.dismiss(animation=False), self.resume_recovered())
        )
        reset_button.bind(
            on_release=lambda *a: (modal.dismiss(animation=False), self.reset_recovered())
        )
        card.add_widget(continue_button)
        card.add_widget(reset_button)
        modal.add_widget(card)
        modal.open(animation=False)

    def reset_recovered(self):
        saved = self.pending_timer
        if not saved:
            return
        index = to_int(saved.get("index"))
        if index is not None and 0 <= index < N:
            self.qty_history[index] = None
            self.completed[index] = False
            self.records = [record for record in self.records if record["index"] != index]
            if index == 0:
                self.session_start = 0
                self.records = []
            self.cur = index
            self.save_session()
        self.pending_timer = None
        self.store.remove("timer")
        self.is_running = False
        self.stop_timer_loop()
        self.stop_alarm(stop_service=False)
        self.keep_awake(False)
        self.hide_timer_modal()
        self.render_list()
        self.sync_schedule_service(start_if_needed=True)
        Clock.schedule_once(self.focus_current_input, 0.12)

    def resume_recovered(self):
        saved = self.pending_timer
        if not saved:
            return
        index = to_int(saved.get("index"))
        qty = to_int(saved.get("qty"))
        total = to_int(saved.get("total"))
        end = to_float(saved.get("end"))
        start = to_float(saved.get("start"))
        if (
            index is None or not (0 <= index < N) or qty is None or not valid_qty(qty)
            or total != qty * 5 or end is None or end <= 0
            or start is None or start <= 0
        ):
            self.reset_recovered()
            return
        self.cur, self.cur_qty, self.total_s = index, qty, total
        self.t_end, self.t_start = end, start
        self.is_running = True
        self.completed[index] = False
        self.pending_timer = None
        self.title_lbl.text = LORONG[index][1]
        self.qty_lbl.text = "QTY %d" % qty
        self.set_alarm_style(False)
        self.set_next_visible(False)
        self.set_cancel_visible(True)
        self.set_anim_visible(end > now_ms())
        self.show_timer_modal()
        if end > now_ms():
            self.start_anim()
        self.save_timer()
        self.save_session()
        self.set_service_mode(
            "timer", start_if_needed=True,
            index=self.cur, qty=self.cur_qty, end=self.t_end,
            label=LORONG[self.cur][1],
        )
        self.render_list()
        self.update_display()
        if self.is_running:
            self.keep_awake(True)
            self.timer_ev = Clock.schedule_interval(self.update_display, 0.2)

    def restore_completed(self):
        index = self.cur
        if index < 0 or index >= N or not self.completed[index]:
            return
        self.cur_qty = self.qty_history[index] or 0
        self.is_running = False
        self.title_lbl.text = LORONG[index][1]
        self.qty_lbl.text = "QTY %d" % self.cur_qty
        self.ring.time_lbl.text = "00:00"
        self.ring.progress = 1.0
        self.msg_lbl.text = "WAKTU HABIS! Lorong sudah tercatat selesai."
        self.set_anim_visible(False)
        self.set_next_visible(True)
        self.set_cancel_visible(False)
        self.set_alarm_style(True)
        self.show_timer_modal()
        record = self.find_record(index)
        if record:
            record["alarmActiveSince"] = None
            record["alarmEndedAt"] = None
            self.save_session()
        self.pending_completed = False
        self.start_alarm()
        self.render_list()

    # ----------------------------- Popup timer
    def _build_timer_modal(self):
        self.timer_modal = self._modal()
        self.timer_modal.bind(on_dismiss=lambda *a: setattr(self, "timer_shown", False))
        self.card = Box(
            orientation="vertical", size_hint=(0.94, None), height=dp(600),
            padding=[dp(18), dp(18), dp(18), dp(16)], spacing=dp(6),
            bg=hx("#f8fafc"), radius=dp(24),
        )
        top = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(32), spacing=dp(8))
        self.badge = Box(
            orientation="horizontal", size_hint_x=None, width=dp(140),
            padding=[dp(10), 0], spacing=dp(4), bg=hx("#e3f2fd"), radius=dp(14),
        )
        dot_wrap = AnchorLayout(size_hint_x=None, width=dp(12))
        dot_wrap.add_widget(Dot())
        self.badge_lbl = Lbl(text="TIMER AKTIF", bold=True, font_size=sp(12), color=hx("#005eaa"))
        self.badge.add_widget(dot_wrap)
        self.badge.add_widget(self.badge_lbl)
        self.qty_box = Box(
            orientation="horizontal", size_hint_x=None, width=dp(100),
            padding=[dp(8), 0], bg=[1, 1, 1, 1], radius=dp(14),
        )
        self.qty_lbl = Lbl(
            text="QTY 0", bold=True, font_size=sp(12), color=hx("#555555"), halign="center"
        )
        self.qty_box.add_widget(self.qty_lbl)
        top.add_widget(self.badge)
        top.add_widget(Widget())
        top.add_widget(self.qty_box)
        self.card.add_widget(top)

        self.title_lbl = Lbl(
            text="LORONG X", bold=True, font_size=sp(26), color=hx("#1f2937"),
            halign="center", size_hint_y=None, height=dp(40),
        )
        self.sub_lbl = Lbl(
            text="Mengerjakan...", font_size=sp(20), color=hx("#6b7280"),
            halign="center", size_hint_y=None, height=dp(24),
        )
        self.card.add_widget(self.title_lbl)
        self.card.add_widget(self.sub_lbl)

        self.anim = ConveyorAnim(size_hint_y=None, height=dp(90))
        self.card.add_widget(self.anim)
        self.ring = Ring()
        self.card.add_widget(self.ring)

        self.msg_box = Box(
            orientation="vertical", size_hint_y=None, height=dp(50),
            padding=[dp(14), dp(6)], bg=[1, 1, 1, 0.9], radius=dp(14),
        )
        self.msg_lbl = Lbl(
            text="Waktu berjalan.", bold=True, font_size=sp(20),
            color=hx("#4b5563"), halign="center",
        )
        self.msg_box.add_widget(self.msg_lbl)
        self.card.add_widget(self.msg_box)

        # Tombol pembatalan hanya tampil selama timer aktif.
        self.btn_cancel = RBtn(
            text="RESET", size_hint_y=None, height=0, opacity=0,
            disabled=True, radius=dp(15), fill=hx("#ff0000"),
            color=hx("#ffffff"), font_size=sp(20),
        )
        self.btn_cancel.bind(on_release=self.confirm_cancel_timer)
        self.card.add_widget(self.btn_cancel)

        self.btn_next = RBtn(
            text="LANJUT", size_hint_y=None, height=0, opacity=0,
            disabled=True, radius=dp(15), fill=hx("#008000"),
            color=(1, 1, 1, 1), font_size=sp(20),
        )
        self.btn_next.bind(on_release=self.finish_lorong)
        self.card.add_widget(self.btn_next)
        self.timer_modal.add_widget(self.card)

    def show_timer_modal(self):
        self.card.height = min(dp(640), Window.height * 0.94)
        if not self.timer_shown:
            self.timer_shown = True
            self.timer_modal.open(animation=False)

    def hide_timer_modal(self):
        self.set_alarm_style(False)
        self.stop_anim()
        self.set_cancel_visible(False)
        if self.timer_shown:
            self.timer_shown = False
            self.timer_modal.dismiss(animation=False)

    def set_anim_visible(self, visible):
        self.anim.height = dp(90) if visible else 0
        self.anim.opacity = 1 if visible else 0

    def set_next_visible(self, visible):
        self.next_visible = visible
        self.btn_next.height = dp(52) if visible else 0
        self.btn_next.opacity = 1 if visible else 0
        self.btn_next.disabled = not visible

    def set_cancel_visible(self, visible):
        """Tampilkan tombol cancel hanya ketika timer sedang berjalan."""
        self.btn_cancel.height = dp(44) if visible else 0
        self.btn_cancel.opacity = 1 if visible else 0
        self.btn_cancel.disabled = not visible

    # ----------------------------- Konfirmasi dan pembatalan timer
    def confirm_cancel_timer(self, *args):
        """Buka popup konfirmasi tanpa menghentikan timer atau service."""
        if not self.is_running:
            return

        modal = self._modal(auto_dismiss=False)
        card = Box(
            orientation="vertical", size_hint=(0.88, None), height=dp(235),
            padding=dp(20), spacing=dp(12), bg=[1, 1, 1, 1], radius=dp(18),
        )
        card.add_widget(Lbl(
            text="card.add_widget(Lbl(text='WARNING!')", bold=True, font_size=sp(20),
            color=hx("#e51b23"), halign="center",
            size_hint_y=None, height=dp(32),
        ))

        lorong = LORONG[self.cur][1]
        card.add_widget(Lbl(
            text=(
                "Batalkan timer %s?\n\n"
                "Timer tetap berjalan selama konfirmasi ini terbuka."
            ) % lorong,
            font_size=sp(14), color=hx("#475569"),
            halign="center", valign="middle",
        ))

        buttons = BoxLayout(
            orientation="horizontal", size_hint_y=None,
            height=dp(48), spacing=dp(12),
        )
        cancel_button = RBtn(
            text="CANCEL", fill=hx("#e5e7eb"),
            color=hx("#374151"), font_size=sp(14),
        )
        yes_button = RBtn(
            text="YA", fill=hx("#e51b23"),
            color=(1, 1, 1, 1), font_size=sp(14),
        )
        cancel_button.bind(on_release=lambda *a: modal.dismiss(animation=False))
        yes_button.bind(
            on_release=lambda *a: self.confirmed_cancel_timer(modal)
        )
        buttons.add_widget(cancel_button)
        buttons.add_widget(yes_button)
        card.add_widget(buttons)
        modal.add_widget(card)
        modal.open(animation=False)

    def confirmed_cancel_timer(self, modal):
        """Tutup konfirmasi, lalu batalkan hanya jika timer belum berakhir."""
        modal.dismiss(animation=False)
        self.cancel_active_timer()

    def cancel_active_timer(self):
        """Batalkan timer dan reset lorong aktif; lorong sebelumnya tetap utuh."""
        if not self.is_running:
            # Timer mungkin selesai ketika popup konfirmasi masih terbuka.
            self.alert(
                "Timer sudah selesai",
                "Waktu telah habis sebelum pembatalan dikonfirmasi. "
                "Lorong tetap tercatat selesai.",
            )
            return

        # Lindungi kondisi batas: jangan membatalkan timer yang sebenarnya telah habis.
        if now_ms() >= self.t_end:
            self.finish_timer()
            self.alert(
                "Timer sudah selesai",
                "Waktu telah habis. Lorong tetap tercatat selesai.",
            )
            return

        index = self.cur

        # Hentikan timer UI dan animasi.
        self.is_running = False
        self.stop_timer_loop()
        self.stop_anim()

        # Hentikan alarm/service Android dan lepaskan wake lock.
        self.stop_alarm(stop_service=False)
        self.keep_awake(False)

        # Hapus status timer yang sedang berjalan.
        self.store.remove("timer")

        # Reset hanya lorong aktif. Data lorong yang telah selesai tidak diubah.
        self.qty_history[index] = None
        self.completed[index] = False
        self.records = [
            record for record in self.records
            if record.get("index") != index
        ]

        # Jika lorong pertama dibatalkan dan belum ada hasil sebelumnya,
        # mulai ulang pencatatan sesi dari awal.
        if index == 0 and not self.records:
            self.session_start = 0

        self.cur_qty = 0
        self.total_s = 0
        self.t_start = 0
        self.t_end = 0

        self.set_cancel_visible(False)
        self.set_next_visible(False)
        self.set_anim_visible(False)
        self.hide_timer_modal()
        self.save_session()
        self.render_list()
        self.sync_schedule_service(start_if_needed=True)
        Clock.schedule_once(self.focus_current_input, 0.15)

    def start_anim(self):
        if self.anim_ev is None:
            self.anim_ev = Clock.schedule_interval(self.anim.step, 1 / 30.0)

    def stop_anim(self):
        if self.anim_ev is not None:
            self.anim_ev.cancel()
            self.anim_ev = None

    def set_alarm_style(self, on):
        if self.flash_ev is not None:
            self.flash_ev.cancel()
            self.flash_ev = None
        white = (1, 1, 1, 1)
        if on:
            red = hx("#e51b23")
            self.card.bg = red
            self.title_lbl.color = white
            self.sub_lbl.color = white
            self.msg_lbl.color = white
            self.ring.time_lbl.color = white
            self.ring.cap_lbl.color = white
            self.badge.bg = [1, 1, 1, 0.16]
            self.badge_lbl.color = white
            self.qty_box.bg = [1, 1, 1, 0.16]
            self.qty_lbl.color = white
            self.msg_box.bg = [1, 1, 1, 0.14]
            self.ring.c_arc = white
            self.ring.c_track = [1, 1, 1, 0.2]
            self.ring.c_inner = red
            self.flash_on = False
            self.flash_ev = Clock.schedule_interval(self._flash, 0.5)
        else:
            self.card.bg = hx("#f8fafc")
            self.title_lbl.color = hx("#1f2937")
            self.sub_lbl.color = hx("#6b7280")
            self.msg_lbl.color = hx("#4b5563")
            self.ring.time_lbl.color = hx("#222222")
            self.ring.cap_lbl.color = hx("#9ca3af")
            self.badge.bg = hx("#e3f2fd")
            self.badge_lbl.color = hx("#005eaa")
            self.qty_box.bg = [1, 1, 1, 1]
            self.qty_lbl.color = hx("#555555")
            self.msg_box.bg = [1, 1, 1, 0.9]
            self.ring.c_arc = hx("#e51b23")
            self.ring.c_track = hx("#e5e7eb")
            self.ring.c_inner = [1, 1, 1, 1]

    def _flash(self, dt):
        self.flash_on = not self.flash_on
        color = hx("#ff5252") if self.flash_on else hx("#e51b23")
        self.card.bg = color
        self.ring.c_inner = color

    # ----------------------------- Input & timer
    def on_input_enter(self, inp):
        if self.is_running:
            return
        if getattr(inp, "lorong_index", -1) != self.cur:
            return
        qty = to_int(inp.text.strip()) if inp.text.strip() else None
        if qty is None or not valid_qty(qty):
            # Teks tampak seperti potongan kode, tetapi sengaja hanya menjadi
            # judul informasi pada popup; tidak dieksekusi sebagai Python.
            self.alert(
                "return qty = to_int(inp.text.strip())Peringatan",
                "Masukkan Qty berupa bilangan bulat positif. Angka desimal, nol, "
                "dan nilai terlalu besar tidak diperbolehkan.",
            )
            return
        if self.completed[self.cur]:
            return
        self.start_timer(qty)

    def start_timer(self, qty):
        if self.is_running or self.cur >= N:
            return False
        if not valid_qty(qty):
            # Teks berikut sengaja dipertahankan sebagai informasi visual popup.
            self.alert(
                "if seld.is_running or self.cur>=Peringatan",
                "Qty harus berupa bilangan bulat positif dan tidak melebihi batas timer.",
            )
            return False
        self.stop_timer_loop()
        # Jangan kirim mode stop ke service: service yang sama akan dialihkan ke mode timer.
        self.stop_alarm(stop_service=False)
        for inp in self.inputs:
            inp.focus = False
        self.cur_qty = qty
        self.total_s = qty * 5
        self.is_running = True
        self.t_start = now_ms()
        if self.cur == 0 and not self.records:
            self.session_start = self.t_start
        self.completed[self.cur] = False
        self.t_end = self.t_start + self.total_s * 1000
        self.save_timer()
        self.save_session()

        # Jalankan/update service sebelum menampilkan timer.
        self.set_service_mode(
            "timer", start_if_needed=True,
            index=self.cur, qty=qty, end=self.t_end,
            label=LORONG[self.cur][1],
        )

        self.title_lbl.text = LORONG[self.cur][1]
        self.qty_lbl.text = "QTY %d" % qty
        self.msg_lbl.text = "Timer Running."
        self.set_alarm_style(False)
        self.set_anim_visible(True)
        self.set_next_visible(False)
        self.set_cancel_visible(True)
        self.show_timer_modal()
        self.start_anim()
        self.update_display()
        if self.is_running:
            self.keep_awake(True)
            self.timer_ev = Clock.schedule_interval(self.update_display, 0.2)
        self.render_list()
        return True

    def stop_timer_loop(self):
        if self.timer_ev is not None:
            self.timer_ev.cancel()
            self.timer_ev = None

    def update_display(self, dt=0):
        if not self.is_running:
            return
        remaining = max(0, self.t_end - now_ms())
        seconds = int(math.ceil(remaining / 1000.0))
        self.ring.time_lbl.text = "%02d:%02d" % (seconds // 60, seconds % 60)
        progress = seconds / float(self.total_s) if self.total_s > 0 else 0
        self.ring.progress = max(0.0, min(1.0, progress))
        if seconds <= 10:
            self.msg_lbl.text = "Hampir selesai!"
        elif seconds <= 30:
            self.msg_lbl.text = "30 detik terakhir."
        elif seconds <= 60:
            self.msg_lbl.text = "Tinggal sebentar lagi."
        else:
            self.msg_lbl.text = "Waktu berjalan."
        if remaining <= 0:
            self.finish_timer()

    def finish_timer(self):
        if not self.is_running:
            return
        self.is_running = False
        self.stop_timer_loop()
        self.store.remove("timer")
        self.keep_awake(False)
        finish_ts = now_ms()
        self.qty_history[self.cur] = self.cur_qty
        self.completed[self.cur] = True
        self.records = [record for record in self.records if record["index"] != self.cur]
        self.records.append({
            "index": self.cur,
            "code": LORONG[self.cur][0],
            "qty": self.cur_qty,
            "start": self.t_start,
            "finish": finish_ts,
            "alarmDurationMs": 0,
            "alarmActiveSince": None,
            "alarmEndedAt": None,
        })
        self.records.sort(key=lambda record: record["index"])
        self.save_session()
        self.ring.time_lbl.text = "00:00"
        self.ring.progress = 1.0
        self.msg_lbl.text = "WAKTU HABIS!"
        self.set_anim_visible(False)
        self.stop_anim()
        self.set_cancel_visible(False)
        self.set_next_visible(True)
        self.set_alarm_style(True)
        self.render_list()
        self.start_alarm()

    # ----------------------------- Alarm
    def keep_awake(self, flag):
        if _android_keep_on is not None:
            try:
                _android_keep_on(bool(flag))
            except Exception as exc:  # noqa: BLE001
                print("keep_awake:", exc)

    def release_sound(self):
        sound = self.sound
        self.sound = None
        if sound is not None:
            try:
                sound.unbind(on_stop=self.on_alarm_sound_stop)
                sound.stop()
                sound.unload()
            except Exception as exc:  # noqa: BLE001
                print("Release sound:", exc)

    def play_alarm_clip(self, *args):
        self.repeat_ev = None
        if not self.alarm_active:
            return
        self.release_sound()
        sound = SoundLoader.load(ALARM_PATH)
        if sound is None:
            self.msg_lbl.text = "WAKTU HABIS: notifikasi.mp3 tidak dapat dimuat."
            # Pada Android service adalah pemutar utama. Jangan mematikan service
            # hanya karena fallback SoundLoader pada proses UI gagal.
            if platform != "android":
                self.stop_alarm()
            return
        sound.loop = False
        sound.volume = 1.0
        sound.bind(on_stop=self.on_alarm_sound_stop)
        self.sound = sound
        sound.play()

    def on_alarm_sound_stop(self, sound):
        if not self.alarm_active or sound is not self.sound:
            return
        if self.repeat_ev is not None:
            self.repeat_ev.cancel()
        self.repeat_ev = Clock.schedule_once(self.play_alarm_clip, ALARM_GAP_S)

    def start_alarm(self):
        # Bersihkan alarm lokal sebelumnya tanpa menghentikan service Android.
        self.stop_alarm(stop_service=False)
        self.alarm_active = True
        self.start_alarm_tracking()
        if platform == "android":
            self.write_service_control(
                "alarm",
                index=self.cur,
                qty=self.cur_qty,
                end=0,
                label=LORONG[self.cur][1] if 0 <= self.cur < N else "TIMER",
            )
            if not self.start_android_service():
                # Fallback UI jika service tidak berhasil dimulai.
                print("PERINGATAN: foreground service alarm gagal dimulai; mencoba SoundLoader.")
                self.play_alarm_clip()
        else:
            self.play_alarm_clip()

    def stop_alarm(self, stop_service=False):
        self.alarm_active = False
        if platform == "android" and stop_service:
            self.write_service_control("stop")
        self.finish_alarm_tracking()
        if self.repeat_ev is not None:
            self.repeat_ev.cancel()
            self.repeat_ev = None
        self.release_sound()

    def start_alarm_tracking(self):
        record = self.find_record(self.cur)
        if not record:
            return
        if self.track_ev is not None:
            self.track_ev.cancel()
            self.track_ev = None
        self.track_index = self.cur
        record["alarmDurationMs"] = max(0, to_float(record.get("alarmDurationMs")) or 0)
        record["alarmActiveSince"] = now_ms()
        record["alarmEndedAt"] = None
        self.save_session()
        self.track_ev = Clock.schedule_interval(self.checkpoint_alarm, 1)

    def checkpoint_alarm(self, dt):
        if self.track_index is None:
            return
        record = self.find_record(self.track_index)
        if not record:
            return
        checkpoint = to_float(record.get("alarmActiveSince"))
        if not checkpoint or checkpoint <= 0:
            return
        current = now_ms()
        elapsed = max(0, current - checkpoint)
        if elapsed <= 0:
            return
        record["alarmDurationMs"] = (to_float(record.get("alarmDurationMs")) or 0) + elapsed
        record["alarmActiveSince"] = current
        self.save_session()

    def finish_alarm_tracking(self):
        if self.track_ev is not None:
            self.track_ev.cancel()
            self.track_ev = None
        if self.track_index is not None:
            record = self.find_record(self.track_index)
            if record:
                checkpoint = to_float(record.get("alarmActiveSince"))
                current = now_ms()
                if checkpoint and checkpoint > 0:
                    record["alarmDurationMs"] = (
                        (to_float(record.get("alarmDurationMs")) or 0)
                        + max(0, current - checkpoint)
                    )
                record["alarmActiveSince"] = None
                record["alarmEndedAt"] = current
                self.save_session()
        self.track_index = None

    # ----------------------------- Perhitungan hasil
    def ordered_records(self):
        return sorted(self.records, key=lambda record: record["index"])

    def calc_total_qty(self):
        return sum(value for value in self.qty_history if isinstance(value, int) and value > 0)

    @staticmethod
    def calc_work(records):
        return sum(
            (record["finish"] - record["start"]) / 1000.0
            for record in records
            if record["finish"] > record["start"]
        )

    @staticmethod
    def calc_gap(records):
        gap = 0.0
        for index in range(1, len(records)):
            difference = records[index]["start"] - records[index - 1]["finish"]
            if difference > 0:
                gap += difference / 1000.0
        return gap

    @staticmethod
    def calc_actual(records):
        if not records:
            return 0.0
        first, last = records[0]["start"], records[-1]["finish"]
        return (last - first) / 1000.0 if last >= first else 0.0

    @staticmethod
    def calc_alarm(records):
        return sum(
            max(0.0, (to_float(record.get("alarmDurationMs")) or 0) / 1000.0)
            for record in records
        )

    @staticmethod
    def evaluate(gap, actual):
        if actual <= 0:
            return 0.0, "good", "DATA WAKTU BELUM CUKUP"
        percentage = gap / actual * 100.0
        if percentage > 10:
            return percentage, "slow", "LAMBAT"
        return percentage, "good", "MANTAP"

    def show_result_popup(self):
        records = self.ordered_records()
        if len(records) != N:
            self.alert("Peringatan", "Data sesi belum lengkap. Pastikan semua lorong selesai.")
            return
        total_qty = self.calc_total_qty()
        target = (total_qty / 12.0) * 60.0
        work = self.calc_work(records)
        gap = self.calc_gap(records)
        actual = self.calc_actual(records)
        alarm = self.calc_alarm(records)
        percentage, kind, result_text = self.evaluate(gap, actual)
        first_start, last_finish = records[0]["start"], records[-1]["finish"]

        modal = self._modal()
        card = Box(
            orientation="vertical", size_hint=(0.92, None),
            height=min(dp(680), Window.height * 0.94),
            padding=dp(18), spacing=dp(8), bg=[1, 1, 1, 1], radius=dp(20),
        )
        scroll = ScrollView(do_scroll_x=False)
        content = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(10))
        content.bind(minimum_height=content.setter("height"))

        icon_anchor = AnchorLayout(size_hint_y=None, height=dp(72))
        icon_box = Box(
            size_hint=(None, None), size=(dp(66), dp(66)),
            bg=hx("#e3f2fd"), radius=dp(33),
        )
        # String ini memang ditampilkan sebagai teks informasi, bukan kode Python.
        icon_box.add_widget(Lbl(
            text="icon_box.add_widget(Lbl(text=", bold=True, font_size=sp(22),
            color=hx("#005eaa"), halign="center",
        ))
        icon_anchor.add_widget(icon_box)
        content.add_widget(icon_anchor)
        content.add_widget(Lbl(
            text="SELESAI", bold=True, font_size=sp(20), color=hx("#e51b23"),
            halign="center", size_hint_y=None, height=dp(30),
        ))
        content.add_widget(Lbl(
            text="Pengerjaan", font_size=sp(14), color=hx("#64748b"),
            halign="center", size_hint_y=None, height=dp(22),
        ))
        good = kind == "good"
        status = Box(
            size_hint_y=None, height=dp(52),
            bg=hx("#e8f5e9") if good else hx("#ffebee"), radius=dp(14),
        )
        status.add_widget(Lbl(
            text=result_text, bold=True, font_size=sp(16), halign="center",
            color=hx("#2e7d32") if good else hx("#c62828"),
        ))
        content.add_widget(status)

        def result_card(label, value):
            result = Box(
                orientation="vertical", size_hint_y=None, height=dp(72),
                padding=dp(11), bg=hx("#f8fafc"),
                border_c=hx("#e5e7eb"), radius=dp(12),
            )
            result.add_widget(Lbl(
                text=label.upper(), bold=True, font_size=sp(10),
                color=hx("#94a3b8"), valign="bottom",
            ))
            result.add_widget(Lbl(
                text=value, bold=True, font_size=sp(16),
                color=hx("#1f2937"), valign="top",
            ))
            return result

        grid = GridLayout(cols=2, spacing=dp(10), size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))
        metrics = [
            ("Total Qty", ("{:,}".format(total_qty)).replace(",", ".")),
            ("Shift", get_shift(first_start)),
            ("Akumulasi Waktu", format_duration(target)),
            ("Waktu Kerja", format_duration(work)),
            ("Total Gap", format_duration(gap)),
            ("Waktu Aktual", format_duration(actual)),
            ("Total Durasi Alarm", format_duration(alarm)),
            ("Persentase Gap", "%.1f%%" % percentage),
        ]
        for label, value in metrics:
            grid.add_widget(result_card(label, value))
        content.add_widget(grid)
        content.add_widget(result_card("Waktu Selesai", format_datetime(last_finish)))
        note = Box(size_hint_y=None, height=dp(44), bg=hx("#f1f5f9"), radius=dp(11))
        note.add_widget(Lbl(
            text="¤¤¤.",
            font_size=sp(12), color=hx("#475569"), halign="center"
        ))
        content.add_widget(note)
        done_button = RBtn(
            text="SELESAI", size_hint_y=None, height=dp(50),
            color=(1, 1, 1, 1), font_size=sp(16),
        )
        done_button.bind(
            on_release=lambda *a: (modal.dismiss(animation=False), self.reset_completed_session())
        )
        content.add_widget(done_button)
        scroll.add_widget(content)
        card.add_widget(scroll)
        modal.add_widget(card)
        modal.open(animation=False)

    # ----------------------------- Lorong berikutnya / reset
    def finish_lorong(self, *args):
        # Hentikan alarm, tetapi pertahankan service dalam mode standby di antara lorong.
        self.stop_alarm(stop_service=False)
        self.store.remove("timer")
        self.keep_awake(False)
        self.hide_timer_modal()
        self.set_next_visible(False)
        self.set_cancel_visible(False)
        self.cur += 1
        self.save_session()

        if self.cur >= N:
            self.set_service_mode(
                "schedule", start_if_needed=True,
                schedule_times=self.get_schedule_times(),
            )
            self.render_list()
            self.show_result_popup()
            return

        self.write_service_control(
            "standby",
            index=self.cur,
            end=0,
            label="Menunggu lorong berikutnya",
        )
        self.render_list()
        Clock.schedule_once(self.focus_current_input, 0.15)

    def reset_completed_session(self):
        self.stop_alarm()
        self.stop_timer_loop()
        self.clear_session()
        self.store.remove("timer")
        self.ensure_scheduler_service()
        self.hide_timer_modal()
        self.set_next_visible(False)
        self.set_cancel_visible(False)
        self.render_list()
        Clock.schedule_once(self.focus_current_input, 0.15)

    # ----------------------------- SO CUP / Stock Opname Cup
    @staticmethod
    def _read_so_number(field):
        """Ambil bilangan bulat non-negatif dari TextInput."""
        raw = (field.text or "").strip()
        if not raw:
            return 0
        try:
            return max(0, int(raw))
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def build_so_cup_message(item_name, fisik, pending, rusak, onhand):
        """Bentuk laporan SO CUP dengan format WhatsApp."""
        item_name = (item_name or "CUP 16OZ").strip().upper()
        if not item_name:
            item_name = "CUP 16OZ"

        fisik = max(0, int(fisik))
        pending = max(0, int(pending))
        rusak = max(0, int(rusak))
        onhand = max(0, int(onhand))
        total = fisik + pending + rusak
        selisih = total - onhand

        return (
            "SO %s\n\n" % item_name
            + "FISIK        : %d\n" % fisik
            + "PENDING : %d\n" % pending
            + "RUSAK     : %d\n" % rusak
            + "-----------------+\n"
            + "TOTAL      : %d\n" % total
            + "ONHAND : %d\n" % onhand
            + "________________ -\n"
            + "*SELISIH: %d*" % selisih
        )

    def open_so_cup(self, *args):
        """Buka form SO CUP di samping tombol MENU."""
        modal = self._modal(auto_dismiss=False)
        card = Box(
            orientation="vertical", size_hint=(0.94, None),
            height=min(dp(510), Window.height * 0.94),
            padding=dp(14), spacing=dp(8),
            bg=[1, 1, 1, 1], radius=dp(18),
        )

        card.add_widget(Lbl(
            text="STOCK OPNAME CUP", bold=True,
            font_size=sp(18), color=hx("#005eaa"),
            halign="center", size_hint_y=None, height=dp(30),
        ))

        item_row = BoxLayout(
            orientation="horizontal", size_hint_y=None,
            height=dp(42), spacing=dp(8),
        )
        item_row.add_widget(Lbl(
            text="NAMA ITEM", bold=True,
            font_size=sp(12), color=hx("#475569"),
            size_hint_x=None, width=dp(90),
        ))
        item_input = TextInput(
            text="CUP 16OZ", hint_text="Contoh: CUP 16OZ",
            multiline=False, font_size=sp(14),
            background_normal="", background_active="",
            background_color=hx("#f1f5f9"),
            foreground_color=hx("#111827"), cursor_color=hx("#005eaa"),
            padding=[dp(9), dp(9)],
        )
        item_row.add_widget(item_input)
        card.add_widget(item_row)

        scroll = ScrollView(
            do_scroll_x=False, bar_width=dp(3),
            scroll_type=["bars", "content"],
        )
        form_content = BoxLayout(
            orientation="vertical", size_hint_y=None,
            spacing=dp(8), padding=[0, dp(2), 0, dp(4)],
        )
        form_content.bind(minimum_height=form_content.setter("height"))

        fields = {}
        grid = GridLayout(
            cols=2, spacing=dp(8), size_hint_y=None,
            row_default_height=dp(72), row_force_default=True,
        )
        grid.bind(minimum_height=grid.setter("height"))

        field_specs = [
            ("FISIK", "fisik"),
            ("RUSAK", "rusak"),
            ("PENDINGAN", "pending"),
            ("ONHAND", "onhand"),
        ]

        for label_text, key in field_specs:
            field_card = Box(
                orientation="vertical", size_hint_y=None, height=dp(72),
                padding=[dp(9), dp(5)], spacing=dp(3),
                bg=hx("#f8fafc"), border_c=hx("#dbe3ed"), radius=dp(9),
            )
            field_card.add_widget(Lbl(
                text=label_text, bold=True, font_size=sp(11),
                color=hx("#64748b"), size_hint_y=None, height=dp(20),
            ))
            field = TextInput(
                text="0", hint_text="0", multiline=False,
                input_filter="int", input_type="number",
                font_size=sp(18), halign="center",
                background_normal="", background_active="",
                background_color=(0, 0, 0, 0),
                foreground_color=hx("#111827"),
                cursor_color=hx("#005eaa"),
                padding=[dp(4), dp(4)],
            )
            fields[key] = field
            field_card.add_widget(field)
            grid.add_widget(field_card)

        form_content.add_widget(grid)

        preview_card = Box(
            orientation="vertical", size_hint_y=None, height=dp(160),
            padding=dp(10), spacing=dp(3),
            bg=hx("#f8fafc"), border_c=hx("#dbe3ed"), radius=dp(10),
        )
        preview_title = Lbl(
            text="PREVIEW PESAN", bold=True,
            font_size=sp(11), color=hx("#64748b"),
            size_hint_y=None, height=dp(20),
        )
        preview = Label(
            text="", markup=True, font_size=sp(11),
            color=hx("#111827"), halign="left", valign="top",
            size_hint_y=None, height=dp(128),
        )
        preview.bind(size=lambda inst, size: setattr(inst, "text_size", (size[0], None)))
        preview_card.add_widget(preview_title)
        preview_card.add_widget(preview)
        form_content.add_widget(preview_card)

        scroll.add_widget(form_content)
        card.add_widget(scroll)

        def current_values():
            return {
                key: self._read_so_number(field)
                for key, field in fields.items()
            }

        def update_preview(*_):
            values = current_values()
            item_name = (item_input.text or "CUP 16OZ").strip().upper()
            if not item_name:
                item_name = "CUP 16OZ"
            total = values["fisik"] + values["pending"] + values["rusak"]
            selisih = total - values["onhand"]
            preview.text = (
                "[b]SO %s[/b]\n" % item_name
                + "FISIK        : %d\n" % values["fisik"]
                + "PENDING : %d\n" % values["pending"]
                + "RUSAK     : %d\n" % values["rusak"]
                + "-----------------+\n"
                + "TOTAL      : %d\n" % total
                + "ONHAND : %d\n" % values["onhand"]
                + "________________ -\n"
                + "[b]SELISIH: %d[/b]" % selisih
            )

        item_input.bind(text=update_preview)
        for field in fields.values():
            field.bind(text=update_preview)
        update_preview()

        buttons = BoxLayout(
            orientation="horizontal", size_hint_y=None,
            height=dp(46), spacing=dp(9),
        )
        cancel_button = RBtn(
            text="TUTUP", fill=hx("#e5e7eb"),
            color=hx("#374151"), font_size=sp(13),
        )
        share_button = RBtn(
            text="SHARE", fill=hx("#168a47"),
            color=(1, 1, 1, 1), font_size=sp(14),
        )
        cancel_button.bind(
            on_release=lambda *_: modal.dismiss(animation=False)
        )

        def share_report(*_):
            values = current_values()
            item_name = (item_input.text or "CUP 16OZ").strip().upper()
            if not item_name:
                item_name = "CUP 16OZ"

            message = self.build_so_cup_message(
                item_name,
                values["fisik"],
                values["pending"],
                values["rusak"],
                values["onhand"],
            ).strip()

            # Jangan pernah meneruskan intent dengan teks kosong.
            if not message:
                self.alert(
                    "Pesan kosong",
                    "Laporan SO CUP belum berhasil dibentuk. Periksa kembali data input.",
                )
                return

            wa_url = "https://wa.me/?text=" + quote(message, safe="")

            try:
                if platform == "android":
                    from jnius import autoclass

                    Intent = autoclass("android.content.Intent")
                    Uri = autoclass("android.net.Uri")
                    activity = autoclass(
                        "org.kivy.android.PythonActivity"
                    ).mActivity

                    uri = Uri.parse(wa_url)
                    launched = False

                    # Gunakan ACTION_VIEW + tautan wa.me agar teks ikut
                    # dibawa sebagai parameter URL. ACTION_SEND sebelumnya
                    # dapat membuka WhatsApp tanpa EXTRA_TEXT pada sebagian
                    # implementasi intent/perangkat.
                    for package_name in ("com.whatsapp", "com.whatsapp.w4b"):
                        try:
                            intent = Intent(Intent.ACTION_VIEW)
                            intent.setData(uri)
                            intent.setPackage(package_name)
                            activity.startActivity(intent)
                            launched = True
                            break
                        except Exception:
                            continue

                    # Bila deep link tidak dapat dibuka secara eksplisit,
                    # serahkan URL ke Android untuk memilih aplikasi/browser.
                    if not launched:
                        intent = Intent(Intent.ACTION_VIEW)
                        intent.setData(uri)
                        activity.startActivity(intent)
                else:
                    opened = webbrowser.open(wa_url)
                    if not opened:
                        raise RuntimeError("Browser tidak dapat membuka tautan WhatsApp")

                modal.dismiss(animation=False)

            except Exception as exc:
                print("SO CUP WhatsApp:", exc)
                self.alert(
                    "Tidak dapat membuka WhatsApp",
                    "Tautan WhatsApp gagal dibuka. Isi laporan tetap tersedia "
                    "pada preview untuk disalin secara manual.",
                )

        share_button.bind(on_release=share_report)
        buttons.add_widget(cancel_button)
        buttons.add_widget(share_button)
        card.add_widget(buttons)

        modal.add_widget(card)
        modal.open(animation=False)

    # ----------------------------- Header
    def on_menu(self, *args):
        if self.alarm_active:
            self.stop_alarm(stop_service=False)
            self.sync_schedule_service(start_if_needed=True)
        self.save_session()
        if self.is_running:
            self.save_timer()
        try:
            webbrowser.open(MENU_URL)
        except Exception as exc:  # noqa: BLE001
            print("Menu:", exc)
            self.alert("Menu", "Tidak dapat membuka menu.")

    def on_timer_header(self, *args):
        self.open_schedule_settings()

    # ----------------------------- Tutorial (coach)
    COACH = [
        "Tombol MENU digunakan untuk membuka navigasi aplikasi lainnya.",
        "Masukkan QTY barang di kolom yang aktif, lalu tekan ENTER untuk memulai timer.",
    ]

    def start_coach(self):
        if self.store.get("coach_done") is True:
            self.focus_current_input()
            return
        self.coach_step = 0
        self.show_coach_step()

    def show_coach_step(self, *args):
        if self.coach_step >= len(self.COACH):
            self.store.set("coach_done", True)
            self.focus_current_input()
            return
        last = self.coach_step == len(self.COACH) - 1
        modal = self._modal()
        card = Box(
            orientation="vertical", size_hint=(0.86, None), height=dp(210),
            padding=dp(16), spacing=dp(12), bg=[1, 1, 1, 1], radius=dp(10),
        )
        card.add_widget(Lbl(text=self.COACH[self.coach_step], font_size=sp(15), valign="top"))
        button = RBtn(
            text="Mulai Kerja!" if last else "Lanjut",
            size_hint=(None, None), size=(dp(130), dp(42)),
            fill=hx("#005eaa"), color=(1, 1, 1, 1),
            radius=dp(6), pos_hint={"right": 1},
        )
        row = BoxLayout(size_hint_y=None, height=dp(42))
        row.add_widget(Widget())
        row.add_widget(button)
        card.add_widget(row)

        def next_step(*unused):
            modal.dismiss(animation=False)
            self.coach_step += 1
            Clock.schedule_once(self.show_coach_step, 0.1)

        button.bind(on_release=next_step)
        modal.add_widget(card)
        modal.open(animation=False)

    # ----------------------------- Siklus aplikasi
    def on_resume(self):
        self.poll_schedule_event()
        if self.is_running:
            self.update_display()
            self.keep_awake(True)
        else:
            self.sync_schedule_service(start_if_needed=True)

    def on_keyboard(self, window, key, *args):
        # Tombol back diblokir saat timer/alarm aktif agar tidak keluar tidak sengaja.
        if key == 27 and (self.is_running or self.alarm_active or self.pending_timer):
            return True
        return False


class TimerMaxdisApp(App):
    title = "TIMER MAXDIS"

    def build(self):
        self.store = Store(os.path.join(self.user_data_dir, "state.json"))
        self.root_widget = MaxdisRoot(self.store)
        Window.bind(on_keyboard=self.root_widget.on_keyboard)
        return self.root_widget

    def on_start(self):
        """Minta izin notifikasi Android 13+ agar notifikasi terlihat di drawer."""
        if platform != "android":
            return
        try:
            from android.permissions import check_permission, request_permissions
            from jnius import autoclass

            sdk = int(autoclass("android.os.Build$VERSION").SDK_INT)
            permission = "android.permission.POST_NOTIFICATIONS"
            if sdk >= 33 and not check_permission(permission):
                request_permissions([permission])
        except Exception as exc:  # noqa: BLE001
            print("Permintaan izin notifikasi:", exc)

    def on_pause(self):
        # True membuat aplikasi Kivy tetap boleh berada di pause/background.
        # Foreground service terpisah tetap mengelola timer dan alarm.
        return True

    def on_resume(self):
        if getattr(self, "root_widget", None):
            self.root_widget.on_resume()


if __name__ == "__main__":
    TimerMaxdisApp().run()
