# -*- coding: utf-8 -*-
"""TIMER MAXDIS - port Kivy dari versi HTML (2026.11.23.1)."""
import json
import math
import os
import time
import webbrowser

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

APP_VERSION = "2026.11.23.1"
MENU_URL = "https://apktoko.arinex.my.id/menu.html"
LORONG = [("L01", "LORONG 1"), ("L02", "LORONG 2"), ("L03", "LORONG 3"),
          ("L04", "LORONG 4"), ("L05", "LORONG 5"), ("L06", "LORONG 6")]
N = len(LORONG)
ALARM_GAP_S = 5
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ALARM_PATH = os.path.join(BASE_DIR, "notifikasi.mp3")
OVERLAY = (0.06, 0.09, 0.16, 0.72)

# ---------------------------------------------------------------
# Layar tetap menyala (pengganti Wake Lock) - hanya di Android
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
            except Exception as exc:  # noqa
                print("Keep screen on:", exc)
    except Exception as exc:  # noqa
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
        f = float(value)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def to_int(value):
    f = to_float(value)
    if f is None or f != int(f):
        return None
    return int(f)


def format_duration(total):
    total = max(0, int((to_float(total) or 0) + 0.5))
    h, m, s = total // 3600, (total % 3600) // 60, total % 60
    if h > 0:
        return "%02d:%02d:%02d" % (h, m, s)
    return "%02d:%02d" % (m, s)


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
        except Exception:
            self.data = {}

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh)
            os.replace(tmp, self.path)
        except Exception as exc:  # noqa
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

    def _sync(self, *a):
        self.text_size = self.size


class WrapLabel(Label):
    def __init__(self, **kw):
        kw.setdefault("halign", "left")
        kw.setdefault("color", hx("#333333"))
        kw.setdefault("size_hint_y", None)
        super().__init__(**kw)
        self.bind(width=self._w, texture_size=self._h)

    def _w(self, *a):
        self.text_size = (self.width, None)

    def _h(self, *a):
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
        self.bind(pos=self._u, size=self._u, bg=self._u, radius=self._u,
                  border_c=self._u, bar=self._u, divider=self._u)
        self._u()

    def _u(self, *a):
        x, y = self.pos
        w, h = self.size
        r = max(0, self.radius)
        self._bc.rgba = self.bg
        self._br.pos = self.pos
        self._br.size = self.size
        self._br.radius = [r]
        self._barc.rgba = self.bar
        self._bar.pos = (x, y)
        self._bar.size = (dp(4), h)
        self._bdc.rgba = self.border_c
        self._bd.rounded_rectangle = (x, y, max(w, 2), max(h, 2), max(r, 1))
        self._dvc.rgba = self.divider
        self._dv.points = [x, y, x + w, y]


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

    def _u(self, *a):
        f = list(self.fill)
        if self.state == "down":
            f = [f[0] * 0.85, f[1] * 0.85, f[2] * 0.85, f[3]]
        self._c.rgba = f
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

    def _u(self, *a):
        self._e.pos = self.pos
        self._e.size = self.size


class StatusIcon(Widget):
    def __init__(self, done=False, **kw):
        kw.setdefault("size_hint", (None, None))
        kw.setdefault("size", (dp(24), dp(24)))
        super().__init__(**kw)
        self.done = done
        with self.canvas:
            self._c = Color(*(hx("#4caf50") if done else hx("#eeeeee")))
            self._e = Ellipse(pos=self.pos, size=self.size)
            self._lc = Color(1, 1, 1, 1 if done else 0)
            self._l = Line(points=[0, 0, 0, 0, 0, 0], width=dp(1.8), cap="round", joint="round")
        self.bind(pos=self._u, size=self._u)
        self._u()

    def _u(self, *a):
        x, y = self.pos
        w, h = self.size
        self._e.pos = self.pos
        self._e.size = self.size
        self._l.points = [x + w * 0.27, y + h * 0.52, x + w * 0.43, y + h * 0.34, x + w * 0.74, y + h * 0.68]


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

    def _u(self, *a):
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
        super().__init__(orientation="horizontal", size_hint_y=None, height=dp(86),
                         padding=[dp(40), dp(20), dp(40), 0], **kw)
        with self.canvas.before:
            Color(1, 1, 1, 1)
            self._bg = Rectangle(pos=self.pos, size=self.size)
            Color(*hx("#e0e0e0"))
            self._ln = Line(points=[0, 0, 0, 0], width=dp(1.5))
        self.items = [StepItem(1, "Input"), StepItem(2, "Proses"), StepItem(3, "Selesai")]
        for it in self.items:
            self.add_widget(it)
        self.bind(pos=self._u, size=self._u)
        Clock.schedule_once(self._u, 0)
        self.set_step(1)

    def _u(self, *a):
        self._bg.pos = self.pos
        self._bg.size = self.size
        avail = self.width - dp(80)
        if avail <= 0:
            return
        seg = avail / 3.0
        y = self.top - dp(20) - dp(17.5)
        self._ln.points = [self.x + dp(40) + seg / 2.0, y, self.x + dp(40) + seg * 2.5, y]

    def set_step(self, step):
        modes = ["idle", "idle", "idle"]
        if step == 1:
            modes[0] = "active"
        elif step == 2:
            modes = ["done", "active", "idle"]
        elif step == 3:
            modes = ["done", "done", "active"]
        for it, m in zip(self.items, modes):
            it.set_mode(m)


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
        self.time_lbl = Label(text="00:00", font_size=sp(50), bold=True, color=hx("#222222"),
                              size_hint=(1, None), height=dp(70), pos_hint={"center_x": 0.5, "center_y": 0.56})
        self.cap_lbl = Label(text="SISA WAKTOS", font_size=sp(11), bold=True, color=hx("#9ca3af"),
                             size_hint=(1, None), height=dp(20), pos_hint={"center_x": 0.5, "center_y": 0.33})
        self.add_widget(self.time_lbl)
        self.add_widget(self.cap_lbl)
        self.bind(pos=self._u, size=self._u, progress=self._u, c_arc=self._u,
                  c_track=self._u, c_inner=self._u)
        self._u()

    def _u(self, *a):
        d = max(dp(40), min(self.width, self.height) - dp(8))
        px, py = self.center_x - d / 2.0, self.center_y - d / 2.0
        self._ct.rgba = self.c_track
        self._et.pos = (px, py)
        self._et.size = (d, d)
        self._ca.rgba = self.c_arc
        self._ea.pos = (px, py)
        self._ea.size = (d, d)
        self._ea.angle_start = 0
        self._ea.angle_end = max(0.0, min(1.0, self.progress)) * 360.0
        pad = dp(10)
        self._ci.rgba = self.c_inner
        self._ei.pos = (px + pad, py + pad)
        self._ei.size = (max(1, d - 2 * pad), max(1, d - 2 * pad))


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
            for i in range(5):
                Color(*hx("#005eaa" if i % 2 == 0 else "#e51b23"))
                self._boxes.append(Rectangle())
        self.bind(pos=self._layout, size=self._layout)
        self._layout()

    def _layout(self, *a):
        x, y = self.pos
        w, h = self.size
        self._bg.pos = self.pos
        self._bg.size = self.size
        belt_h = dp(10)
        belt_y = y + h * 0.28
        self._belt.pos = (x + dp(8), belt_y)
        self._belt.size = (max(0, w - dp(16)), belt_h)
        bw = dp(28)
        span = max(0, w - dp(16) - bw)
        for i, rect in enumerate(self._boxes):
            frac = (i / 5.0 + self.phase) % 1.0
            rect.pos = (x + dp(8) + frac * span, belt_y + belt_h)
            rect.size = (bw, bw)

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
        header = Box(orientation="horizontal", size_hint_y=None, height=dp(56),
                     padding=[dp(14), dp(8)], spacing=dp(10), bg=[1, 1, 1, 1])
        self.btn_menu = RBtn(text="MENU", size_hint=(None, 1), width=dp(64), fill=[1, 1, 1, 1],
                             color=hx("#555555"), font_size=sp(14))
        self.btn_menu.bind(on_release=self.on_menu)
        title = Lbl(text="TIMER", bold=True, font_size=sp(20))
        self.btn_timer = RBtn(text="SET", size_hint=(None, 1), width=dp(74), fill=hx("#e51b23"),
                              color=(1, 1, 1, 1), font_size=sp(13), radius=dp(5))
        self.btn_timer.bind(on_release=self.on_timer_header)
        header.add_widget(self.btn_menu)
        header.add_widget(title)
        header.add_widget(self.btn_timer)
        self.add_widget(header)

        self.stepper = Stepper()
        self.add_widget(self.stepper)

        sv = ScrollView(do_scroll_x=False)
        content = BoxLayout(orientation="vertical", size_hint_y=None, padding=dp(15), spacing=dp(15))
        content.bind(minimum_height=content.setter("height"))

        info = Box(orientation="vertical", size_hint_y=None, height=dp(90), padding=dp(14),
                   bg=hx("#fff9c4"), border_c=hx("#fad114"), radius=dp(6))
        wl = WrapLabel(
            markup=True, halign="center", font_size=sp(13),
            text=("[b]Isi Qty lalu tekan ENTER untuk mulai.[/b]\n"
                  "[color=ff0000][b] color=ff0000][b]MENUTUP APLIKASI SAAT TIMER BERJALAN MUNGKIN AKAN "
                  "MERESET LORONG YANG SEDANG DIKERJAKAN.[/b[/b][/color]"))
        info.add_widget(wl)
        wl.bind(height=lambda inst, h: setattr(info, "height", h + dp(28)))
        content.add_widget(info)

        container = Box(orientation="vertical", size_hint_y=None, bg=[1, 1, 1, 1],
                        border_c=hx("#dddddd"), radius=dp(6))
        container.bind(minimum_height=container.setter("height"))
        lh = Box(orientation="horizontal", size_hint_y=None, height=dp(44),
                 padding=[dp(15), 0], bg=hx("#e51b23"))
        lh.add_widget(Lbl(text="Detail Lorong", bold=True, color=(1, 1, 1, 1), font_size=sp(14)))
        lh.add_widget(Lbl(text="Qty", bold=True, color=(1, 1, 1, 1), font_size=sp(14),
                          halign="center", size_hint_x=None, width=dp(80)))
        lh.add_widget(Lbl(text="Status", bold=True, color=(1, 1, 1, 1), font_size=sp(14),
                          halign="right", size_hint_x=None, width=dp(50)))
        container.add_widget(lh)
        self.list_box = BoxLayout(orientation="vertical", size_hint_y=None)
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        container.add_widget(self.list_box)
        content.add_widget(container)
        sv.add_widget(content)
        self.add_widget(sv)

    def render_list(self):
        self.list_box.clear_widgets()
        self.inputs = []
        for i, (code, name) in enumerate(LORONG):
            active = (i == self.cur)
            row = Box(orientation="horizontal", size_hint_y=None, height=dp(66),
                      padding=[dp(15), dp(8)], spacing=dp(4),
                      bg=hx("#e3f2fd") if active else [1, 1, 1, 1],
                      bar=hx("#005eaa") if active else [0, 0, 0, 0],
                      divider=hx("#eeeeee") if i < N - 1 else [0, 0, 0, 0])
            info = BoxLayout(orientation="vertical")
            info.add_widget(Lbl(text=code, font_size=sp(12), color=hx("#888888"), valign="bottom"))
            info.add_widget(Lbl(text=name, bold=True, font_size=sp(14), valign="top"))
            row.add_widget(info)

            disabled = (i != self.cur) or self.completed[i] or self.is_running
            anchor = AnchorLayout(size_hint_x=None, width=dp(80))
            wrap = Box(size_hint=(None, None), size=(dp(60), dp(42)), padding=dp(1),
                       bg=hx("#f7f7f7") if disabled else [1, 1, 1, 1],
                       border_c=hx("#cccccc"), radius=dp(5))
            inp = TextInput(multiline=False, input_filter="int", input_type="number",
                            hint_text="0", halign="center", font_size=sp(15),
                            background_normal="", background_active="",
                            background_disabled_normal="", background_color=(0, 0, 0, 0),
                            foreground_color=hx("#333333"), disabled_foreground_color=hx("#777777"),
                            hint_text_color=hx("#aaaaaa"), cursor_color=hx("#005eaa"),
                            padding=[0, dp(10), 0, 0], write_tab=False, disabled=disabled)
            if self.qty_history[i] is not None:
                inp.text = str(self.qty_history[i])
            inp.lorong_index = i
            inp.bind(on_text_validate=self.on_input_enter)
            wrap.add_widget(inp)
            anchor.add_widget(wrap)
            row.add_widget(anchor)
            self.inputs.append(inp)

            st_anchor = AnchorLayout(anchor_x="right", size_hint_x=None, width=dp(50))
            st_anchor.add_widget(StatusIcon(done=self.completed[i]))
            row.add_widget(st_anchor)
            self.list_box.add_widget(row)

        finished = self.cur < N and self.completed[self.cur] and self.next_visible
        if self.is_running:
            self.stepper.set_step(2)
        elif finished or all(self.completed):
            self.stepper.set_step(3)
        else:
            self.stepper.set_step(1)

    def focus_current_input(self, *a):
        if self.cur < N and self.cur < len(self.inputs):
            inp = self.inputs[self.cur]
            if not inp.disabled:
                inp.focus = True

    # ----------------------------- Popup umum
    def _modal(self, auto_dismiss=False):
        return ModalView(size_hint=(1, 1), auto_dismiss=auto_dismiss, background="",
                         background_color=(0, 0, 0, 0), overlay_color=OVERLAY)

    def alert(self, title, text):
        mv = self._modal(auto_dismiss=True)
        card = Box(orientation="vertical", size_hint=(0.88, None), height=dp(230),
                   padding=dp(18), spacing=dp(10), bg=[1, 1, 1, 1], radius=dp(18))
        card.add_widget(Lbl(text=title, bold=True, font_size=sp(18), color=hx("#e51b23"),
                            size_hint_y=None, height=dp(30), halign="center"))
        card.add_widget(Lbl(text=text, font_size=sp(14), color=hx("#475569"), halign="center", valign="top"))
        btn = RBtn(text="OK", size_hint_y=None, height=dp(48), color=(1, 1, 1, 1), font_size=sp(15))
        btn.bind(on_release=lambda *a: mv.dismiss(animation=False))
        card.add_widget(btn)
        mv.add_widget(card)
        mv.open(animation=False)

    # ----------------------------- Penyimpanan
    def save_timer(self):
        self.store.set("timer", {"running": True, "index": self.cur, "qty": self.cur_qty,
                                 "total": self.total_s, "end": self.t_end, "start": self.t_start})

    def save_session(self):
        self.store.set("session", {"index": self.cur, "qtyHistory": self.qty_history,
                                   "completedLorong": self.completed,
                                   "sessionStartTimestampMs": self.session_start,
                                   "sessionRecords": self.records})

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
        st = self.store.get("session")
        if not isinstance(st, dict):
            return
        qh = st.get("qtyHistory")
        if isinstance(qh, list):
            out = []
            for i in range(N):
                v = to_int(qh[i]) if i < len(qh) else None
                out.append(v if v and v > 0 else None)
            self.qty_history = out
        cl = st.get("completedLorong")
        if isinstance(cl, list):
            self.completed = [(i < len(cl) and cl[i] is True) for i in range(N)]
        ss = to_float(st.get("sessionStartTimestampMs"))
        self.session_start = ss if ss and ss > 0 else 0
        recs = st.get("sessionRecords")
        if isinstance(recs, list):
            good = []
            for r in recs:
                if not isinstance(r, dict):
                    continue
                idx = to_int(r.get("index"))
                qty = to_int(r.get("qty"))
                s = to_float(r.get("start"))
                f = to_float(r.get("finish"))
                if idx is None or not (0 <= idx < N) or not qty or qty <= 0:
                    continue
                if s is None or f is None or f < s:
                    continue
                ad = to_float(r.get("alarmDurationMs"))
                good.append({"index": idx, "code": LORONG[idx][0], "qty": qty, "start": s, "finish": f,
                             "alarmDurationMs": ad if ad is not None and ad >= 0 else 0,
                             "alarmActiveSince": None,
                             "alarmEndedAt": to_float(r.get("alarmEndedAt"))})
            good.sort(key=lambda r: r["index"])
            self.records = good
        idx = to_int(st.get("index"))
        if idx is not None and 0 <= idx <= N:
            self.cur = idx

    def find_record(self, index):
        for r in self.records:
            if r["index"] == index:
                return r
        return None

    # ----------------------------- Startup / recovery
    def process_startup(self):
        self.load_session()
        active = self.store.get("timer")
        if isinstance(active, dict) and active.get("running") is True:
            idx = to_int(active.get("index"))
            if idx is not None and 0 <= idx < N:
                self.cur = idx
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

    def after_start(self, *a):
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
        mv = self._modal()
        card = Box(orientation="vertical", size_hint=(0.88, None), height=dp(330),
                   padding=dp(20), spacing=dp(10), bg=[1, 1, 1, 1], radius=dp(20))
        card.add_widget(Lbl(text="TIMER DIPULIHKAN", bold=True, font_size=sp(19), color=hx("#b45309"),
                            halign="center", size_hint_y=None, height=dp(34)))
        card.add_widget(Lbl(
            text=("Aplikasi tertutup saat timer berjalan. Sisa waktu tetap dihitung dari waktu akhir "
                  "sebelumnya. Tekan LANJUTKAN untuk meneruskan timer, atau RESET untuk mereset "
                  "lorong aktif."),
            font_size=sp(14), color=hx("#475569"), halign="center", valign="top"))
        b1 = RBtn(text="BATAL - LANJUTKAN TIMER", size_hint_y=None, height=dp(48), fill=hx("#eef2f7"),
                  color=hx("#334155"), font_size=sp(14))
        b2 = RBtn(text="OKE - RESET LORONG", size_hint_y=None, height=dp(48), fill=hx("#e51b23"),
                  color=(1, 1, 1, 1), font_size=sp(14))
        b1.bind(on_release=lambda *a: (mv.dismiss(animation=False), self.resume_recovered()))
        b2.bind(on_release=lambda *a: (mv.dismiss(animation=False), self.reset_recovered()))
        card.add_widget(b1)
        card.add_widget(b2)
        mv.add_widget(card)
        mv.open(animation=False)

    def reset_recovered(self):
        saved = self.pending_timer
        if not saved:
            return
        idx = to_int(saved.get("index"))
        if idx is not None and 0 <= idx < N:
            self.qty_history[idx] = None
            self.completed[idx] = False
            self.records = [r for r in self.records if r["index"] != idx]
            if idx == 0:
                self.session_start = 0
                self.records = []
            self.cur = idx
            self.save_session()
        self.pending_timer = None
        self.store.remove("timer")
        self.is_running = False
        self.stop_timer_loop()
        self.stop_alarm()
        self.keep_awake(False)
        self.hide_timer_modal()
        self.render_list()
        Clock.schedule_once(self.focus_current_input, 0.12)

    def resume_recovered(self):
        saved = self.pending_timer
        if not saved:
            return
        idx = to_int(saved.get("index"))
        qty = to_int(saved.get("qty"))
        total = to_int(saved.get("total"))
        end = to_float(saved.get("end"))
        start = to_float(saved.get("start"))
        if (idx is None or not (0 <= idx < N) or qty is None or not valid_qty(qty) or total != qty * 5
                or end is None or end <= 0 or start is None or start <= 0):
            self.reset_recovered()
            return
        self.cur, self.cur_qty, self.total_s = idx, qty, total
        self.t_end, self.t_start = end, start
        self.is_running = True
        self.completed[idx] = False
        self.pending_timer = None
        self.title_lbl.text = LORONG[idx][1]
        self.qty_lbl.text = "QTY %d" % qty
        self.set_alarm_style(False)
        self.set_next_visible(False)
        self.set_anim_visible(end > now_ms())
        self.show_timer_modal()
        if end > now_ms():
            self.start_anim()
        self.save_timer()
        self.save_session()
        self.render_list()
        self.update_display()
        if self.is_running:
            self.keep_awake(True)
            self.timer_ev = Clock.schedule_interval(self.update_display, 0.2)

    def restore_completed(self):
        i = self.cur
        if i < 0 or i >= N or not self.completed[i]:
            return
        self.cur_qty = self.qty_history[i] or 0
        self.is_running = False
        self.title_lbl.text = LORONG[i][1]
        self.qty_lbl.text = "QTY %d" % self.cur_qty
        self.ring.time_lbl.text = "00:00"
        self.ring.progress = 1.0
        self.msg_lbl.text = "WAKTU HABIS! Lorong sudah tercatat selesai."
        self.set_anim_visible(False)
        self.set_next_visible(True)
        self.set_alarm_style(True)
        self.show_timer_modal()
        rec = self.find_record(i)
        if rec:
            rec["alarmActiveSince"] = None
            rec["alarmEndedAt"] = None
            self.save_session()
        self.pending_completed = False
        self.start_alarm()
        self.render_list()

    # ----------------------------- Popup timer
    def _build_timer_modal(self):
        self.timer_modal = self._modal()
        self.timer_modal.bind(on_dismiss=lambda *a: setattr(self, "timer_shown", False))
        self.card = Box(orientation="vertical", size_hint=(0.94, None), height=dp(600),
                        padding=[dp(18), dp(18), dp(18), dp(16)], spacing=dp(6),
                        bg=hx("#f8fafc"), radius=dp(24))
        top = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(32), spacing=dp(8))
        self.badge = Box(orientation="horizontal", size_hint_x=None, width=dp(140),
                         padding=[dp(10), 0], spacing=dp(4), bg=hx("#e3f2fd"), radius=dp(14))
        dot_wrap = AnchorLayout(size_hint_x=None, width=dp(12))
        dot_wrap.add_widget(Dot())
        self.badge_lbl = Lbl(text="TIMER AKTIF", bold=True, font_size=sp(12), color=hx("#005eaa"))
        self.badge.add_widget(dot_wrap)
        self.badge.add_widget(self.badge_lbl)
        self.qty_box = Box(orientation="horizontal", size_hint_x=None, width=dp(100),
                           padding=[dp(8), 0], bg=[1, 1, 1, 1], radius=dp(14))
        self.qty_lbl = Lbl(text="QTY 0", bold=True, font_size=sp(12), color=hx("#555555"), halign="center")
        self.qty_box.add_widget(self.qty_lbl)
        top.add_widget(self.badge)
        top.add_widget(Widget())
        top.add_widget(self.qty_box)
        self.card.add_widget(top)

        self.title_lbl = Lbl(text="LORONG X", bold=True, font_size=sp(26), color=hx("#1f2937"),
                             halign="center", size_hint_y=None, height=dp(40))
        self.sub_lbl = Lbl(text="Sedang mengerjakan...", font_size=sp(14), color=hx("#6b7280"),
                           halign="center", size_hint_y=None, height=dp(24))
        self.card.add_widget(self.title_lbl)
        self.card.add_widget(self.sub_lbl)

        self.anim = ConveyorAnim(size_hint_y=None, height=dp(90))
        self.card.add_widget(self.anim)

        self.ring = Ring()
        self.card.add_widget(self.ring)

        self.msg_box = Box(orientation="vertical", size_hint_y=None, height=dp(50),
                           padding=[dp(14), dp(6)], bg=[1, 1, 1, 0.9], radius=dp(14))
        self.msg_lbl = Lbl(text="Waktu berjalan.", bold=True, font_size=sp(15), color=hx("#4b5563"),
                           halign="center")
        self.msg_box.add_widget(self.msg_lbl)
        self.card.add_widget(self.msg_box)

        self.btn_next = RBtn(text="LANJUT BERIKUTNYA", size_hint_y=None, height=0, opacity=0,
                             disabled=True, radius=dp(26), fill=hx("#e51b23"), color=(1, 1, 1, 1),
                             font_size=sp(15))
        self.btn_next.bind(on_release=self.finish_lorong)
        self.card.add_widget(self.btn_next)
        self.timer_modal.add_widget(self.card)

    def show_timer_modal(self):
        self.card.height = min(dp(620), Window.height * 0.94)
        if not self.timer_shown:
            self.timer_shown = True
            self.timer_modal.open(animation=False)

    def hide_timer_modal(self):
        self.set_alarm_style(False)
        self.stop_anim()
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
        col = hx("#ff5252") if self.flash_on else hx("#e51b23")
        self.card.bg = col
        self.ring.c_inner = col

    # ----------------------------- Input & timer
    def on_input_enter(self, inp):
        if self.is_running:
            return
        if getattr(inp, "lorong_index", -1) != self.cur:
            return
        qty = to_int(inp.text.strip()) if inp.text.strip() else None
        if qty is None or not valid_qty(qty):
            self.alert("if self.content[self.cur]:return.add_widget(message)Peringatan", "Masukkan Qty berupa bilangan bulat positif. Angka desimal, "
                                     "nol, dan nilai terlalu besar tidak diperbolehkan.[]")
            return
        if self.completed[self.cur]:
            return
        self.start_timer(qty)

    def start_timer(self, qty):
        if self.is_running or self.cur >= N:
            return False
        if not valid_qty(qty):
            self.alert("Peringatan", "Qty harus berupa bilangan bulat positif dan tidak melebihi batas timer.")
            return False
        self.stop_timer_loop()
        self.stop_alarm()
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
        self.title_lbl.text = LORONG[self.cur][1]
        self.qty_lbl.text = "QTY %d" % qty
        self.msg_lbl.text = "Waktu berjalan."
        self.set_alarm_style(False)
        self.set_anim_visible(True)
        self.set_next_visible(False)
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
        progress = (seconds / float(self.total_s)) if self.total_s > 0 else 0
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
        self.t_end = 0
        finish_ts = now_ms()
        self.qty_history[self.cur] = self.cur_qty
        self.completed[self.cur] = True
        self.records = [r for r in self.records if r["index"] != self.cur]
        self.records.append({"index": self.cur, "code": LORONG[self.cur][0], "qty": self.cur_qty,
                             "start": self.t_start, "finish": finish_ts,
                             "alarmDurationMs": 0, "alarmActiveSince": None, "alarmEndedAt": None})
        self.records.sort(key=lambda r: r["index"])
        self.save_session()
        self.ring.time_lbl.text = "00:00"
        self.ring.progress = 1.0
        self.msg_lbl.text = "WAKTU HABIS!"
        self.set_anim_visible(False)
        self.stop_anim()
        self.set_next_visible(True)
        self.set_alarm_style(True)
        self.render_list()
        self.start_alarm()

    # ----------------------------- Alarm
    def keep_awake(self, flag):
        if _android_keep_on is not None:
            try:
                _android_keep_on(bool(flag))
            except Exception as exc:  # noqa
                print("keep_awake:", exc)

    def release_sound(self):
        snd = self.sound
        self.sound = None
        if snd is not None:
            try:
                snd.unbind(on_stop=self.on_alarm_sound_stop)
                snd.stop()
                snd.unload()
            except Exception as exc:  # noqa
                print("Release sound:", exc)

    def play_alarm_clip(self, *a):
        self.repeat_ev = None
        if not self.alarm_active:
            return
        self.release_sound()
        snd = SoundLoader.load(ALARM_PATH)
        if snd is None:
            self.msg_lbl.text = "WAKTU HABIS SoundLoader.load(notifikasi.mp3) snd is None"
            self.stop_alarm()
            return
        snd.loop = False
        snd.volume = 1.0
        snd.bind(on_stop=self.on_alarm_sound_stop)
        self.sound = snd
        snd.play()

    def on_alarm_sound_stop(self, snd):
        if not self.alarm_active or snd is not self.sound:
            return
        if self.repeat_ev is not None:
            self.repeat_ev.cancel()
        self.repeat_ev = Clock.schedule_once(self.play_alarm_clip, ALARM_GAP_S)

    def start_alarm(self):
        self.stop_alarm()
        self.alarm_active = True
        self.start_alarm_tracking()
        self.play_alarm_clip()

    def stop_alarm(self):
        self.alarm_active = False
        self.finish_alarm_tracking()
        if self.repeat_ev is not None:
            self.repeat_ev.cancel()
            self.repeat_ev = None
        self.release_sound()

    def start_alarm_tracking(self):
        rec = self.find_record(self.cur)
        if not rec:
            return
        if self.track_ev is not None:
            self.track_ev.cancel()
            self.track_ev = None
        self.track_index = self.cur
        rec["alarmDurationMs"] = max(0, to_float(rec.get("alarmDurationMs")) or 0)
        rec["alarmActiveSince"] = now_ms()
        rec["alarmEndedAt"] = None
        self.save_session()
        self.track_ev = Clock.schedule_interval(self.checkpoint_alarm, 1)

    def checkpoint_alarm(self, dt):
        if self.track_index is None:
            return
        rec = self.find_record(self.track_index)
        if not rec:
            return
        cp = to_float(rec.get("alarmActiveSince"))
        if not cp or cp <= 0:
            return
        cur = now_ms()
        elapsed = max(0, cur - cp)
        if elapsed <= 0:
            return
        rec["alarmDurationMs"] = (to_float(rec.get("alarmDurationMs")) or 0) + elapsed
        rec["alarmActiveSince"] = cur
        self.save_session()

    def finish_alarm_tracking(self):
        if self.track_ev is not None:
            self.track_ev.cancel()
            self.track_ev = None
        if self.track_index is not None:
            rec = self.find_record(self.track_index)
            if rec:
                cp = to_float(rec.get("alarmActiveSince"))
                cur = now_ms()
                if cp and cp > 0:
                    rec["alarmDurationMs"] = (to_float(rec.get("alarmDurationMs")) or 0) + max(0, cur - cp)
                rec["alarmActiveSince"] = None
                rec["alarmEndedAt"] = cur
                self.save_session()
        self.track_index = None

    # ----------------------------- Perhitungan hasil
    def ordered_records(self):
        return sorted(self.records, key=lambda r: r["index"])

    def calc_total_qty(self):
        return sum(v for v in self.qty_history if isinstance(v, int) and v > 0)

    @staticmethod
    def calc_work(records):
        return sum((r["finish"] - r["start"]) / 1000.0 for r in records if r["finish"] > r["start"])

    @staticmethod
    def calc_gap(records):
        gap = 0.0
        for i in range(1, len(records)):
            g = records[i]["start"] - records[i - 1]["finish"]
            if g > 0:
                gap += g / 1000.0
        return gap

    @staticmethod
    def calc_actual(records):
        if not records:
            return 0.0
        a, b = records[0]["start"], records[-1]["finish"]
        return (b - a) / 1000.0 if b >= a else 0.0

    @staticmethod
    def calc_alarm(records):
        return sum(max(0.0, (to_float(r.get("alarmDurationMs")) or 0) / 1000.0) for r in records)

    @staticmethod
    def evaluate(gap, actual):
        if actual <= 0:
            return 0.0, "good", "DATA WAKTU BELUM CUKUP"
        pct = gap / actual * 100.0
        if pct > 10:
            return pct, "slow", "LAMBAT&"
        return pct, "good", "MANTAP"

    def show_result_popup(self):
        records = self.ordered_records()
        if len(records) != N:
            self.alert("Peringatan", "Data sesi belum lengkap. Pastikan semua lorong selesai.")
            return
        total_qty = self.calc_total_qty()
        target = (total_qty / 12.0) * 60.0  # Total Qty / 12 = menit
        work = self.calc_work(records)
        gap = self.calc_gap(records)
        actual = self.calc_actual(records)
        alarm = self.calc_alarm(records)
        pct, kind, text = self.evaluate(gap, actual)
        first_start, last_finish = records[0]["start"], records[-1]["finish"]

        mv = self._modal()
        card = Box(orientation="vertical", size_hint=(0.92, None), height=min(dp(680), Window.height * 0.94),
                   padding=dp(18), spacing=dp(8), bg=[1, 1, 1, 1], radius=dp(20))
        sv = ScrollView(do_scroll_x=False)
        content = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(10))
        content.bind(minimum_height=content.setter("height"))

        ic_anchor = AnchorLayout(size_hint_y=None, height=dp(72))
        ic = Box(size_hint=(None, None), size=(dp(66), dp(66)), bg=hx("#e3f2fd"), radius=dp(33))
        ic.add_widget(Lbl(text="OK", bold=True, font_size=sp(22), color=hx("#005eaa"), halign="center"))
        ic_anchor.add_widget(ic)
        content.add_widget(ic_anchor)
        content.add_widget(Lbl(text="SELESAI", bold=True, font_size=sp(20), color=hx("#e51b23"),
                               halign="center", size_hint_y=None, height=dp(30)))
        content.add_widget(Lbl(text="Pengerjaan", font_size=sp(14), color=hx("#64748b"),
                               halign="center", size_hint_y=None, height=dp(22)))
        good = (kind == "good")
        st = Box(size_hint_y=None, height=dp(52), bg=hx("#e8f5e9") if good else hx("#ffebee"), radius=dp(14))
        st.add_widget(Lbl(text=text, bold=True, font_size=sp(16), halign="center",
                          color=hx("#2e7d32") if good else hx("#c62828")))
        content.add_widget(st)

        def rcard(label, value):
            c = Box(orientation="vertical", size_hint_y=None, height=dp(72), padding=dp(11),
                    bg=hx("#f8fafc"), border_c=hx("#e5e7eb"), radius=dp(12))
            c.add_widget(Lbl(text=label.upper(), bold=True, font_size=sp(10), color=hx("#94a3b8"),
                             valign="bottom"))
            c.add_widget(Lbl(text=value, bold=True, font_size=sp(16), color=hx("#1f2937"), valign="top"))
            return c

        grid = GridLayout(cols=2, spacing=dp(10), size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))
        for label, value in [
            ("Total Qty", ("{:,}".format(total_qty)).replace(",", ".")),
            ("Shift", get_shift(first_start)),
            ("Akumulasi Waktu", format_duration(target)),
            ("Waktu Kerja", format_duration(work)),
            ("Total Gap", format_duration(gap)),
            ("Waktu Aktual", format_duration(actual)),
            ("Total Durasi Alarm", format_duration(alarm)),
            ("Persentase Gap", "%.1f%%" % pct),
        ]:
            grid.add_widget(rcard(label, value))
        content.add_widget(grid)
        content.add_widget(rcard("Waktu Selesai", format_datetime(last_finish)))
        note = Box(size_hint_y=None, height=dp(44), bg=hx("#f1f5f9"), radius=dp(11))
        note.add_widget(Lbl(text="___", font_size=sp(12), color=hx("#475569"), halign="center"))
        content.add_widget(note)
        ok = RBtn(text="SELESAI", size_hint_y=None, height=dp(50), color=(1, 1, 1, 1), font_size=sp(16))
        ok.bind(on_release=lambda *a: (mv.dismiss(animation=False), self.reset_completed_session()))
        content.add_widget(ok)
        sv.add_widget(content)
        card.add_widget(sv)
        mv.add_widget(card)
        mv.open(animation=False)

    # ----------------------------- Lorong berikutnya / reset
    def finish_lorong(self, *a):
        self.stop_alarm()
        self.store.remove("timer")
        self.keep_awake(False)
        self.hide_timer_modal()
        self.set_next_visible(False)
        self.cur += 1
        self.save_session()
        if self.cur >= N:
            self.render_list()
            self.show_result_popup()
            return
        self.render_list()
        Clock.schedule_once(self.focus_current_input, 0.15)

    def reset_completed_session(self):
        self.stop_alarm()
        self.stop_timer_loop()
        self.clear_session()
        self.store.remove("timer")
        self.hide_timer_modal()
        self.set_next_visible(False)
        self.render_list()
        Clock.schedule_once(self.focus_current_input, 0.15)

    # ----------------------------- Header
    def on_menu(self, *a):
        if self.alarm_active:
            self.stop_alarm()
        self.save_session()
        if self.is_running:
            self.save_timer()
        try:
            webbrowser.open(MENU_URL)
        except Exception as exc:  # noqa
            print("Menu:", exc)
            self.alert("Menu", "Tidak dapat membuka menu.")

    def on_timer_header(self, *a):
        if self.is_running or self.alarm_active:
            self.show_timer_modal()
            if self.is_running:
                self.update_display()
        else:
            self.focus_current_input()

    # ----------------------------- Tutorial (coach)
    COACH = ["Tombol MENU digunakan untuk membuka navigasi aplikasi lainnya.",
             "Masukkan QTY barang di kolom yang aktif, lalu tekan ENTER untuk memulai timer."]

    def start_coach(self):
        if self.store.get("coach_done") is True:
            self.focus_current_input()
            return
        self.coach_step = 0
        self.show_coach_step()

    def show_coach_step(self, *a):
        if self.coach_step >= len(self.COACH):
            self.store.set("coach_done", True)
            self.focus_current_input()
            return
        last = self.coach_step == len(self.COACH) - 1
        mv = self._modal()
        card = Box(orientation="vertical", size_hint=(0.86, None), height=dp(210), padding=dp(16),
                   spacing=dp(12), bg=[1, 1, 1, 1], radius=dp(10))
        card.add_widget(Lbl(text=self.COACH[self.coach_step], font_size=sp(15), valign="top"))
        btn = RBtn(text="Mulai Kerja!" if last else "Lanjut", size_hint=(None, None), size=(dp(130), dp(42)),
                   fill=hx("#005eaa"), color=(1, 1, 1, 1), radius=dp(6), pos_hint={"right": 1})
        row = BoxLayout(size_hint_y=None, height=dp(42))
        row.add_widget(Widget())
        row.add_widget(btn)
        card.add_widget(row)

        def _next(*x):
            mv.dismiss(animation=False)
            self.coach_step += 1
            Clock.schedule_once(self.show_coach_step, 0.1)

        btn.bind(on_release=_next)
        mv.add_widget(card)
        mv.open(animation=False)

    # ----------------------------- Siklus aplikasi
    def on_resume(self):
        if self.is_running:
            self.update_display()
            self.keep_awake(True)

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

    def on_pause(self):
        return True

    def on_resume(self):
        self.root_widget.on_resume()


if __name__ == "__main__":
    TimerMaxdisApp().run()
