# -*- coding: utf-8 -*-
"""ARINEX VIDEO DOWNLOADER - Kivy + yt-dlp

Downloader untuk URL video yang didukung yt-dlp.
Catatan Android:
- File disimpan ke folder Download milik aplikasi (app-specific external storage).
- Untuk fase awal, biarkan aplikasi tetap terbuka selama proses unduh.
- Build Android membutuhkan pengujian dependensi yt-dlp pada python-for-android.
"""

import os
import queue
import threading
import time
import traceback
from urllib.parse import urlparse

from kivy.app import App
from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.core.window import Window
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import ListProperty, NumericProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.progressbar import ProgressBar
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.utils import get_color_from_hex as hx
from kivy.utils import platform

APP_NAME = "ARINEX VIDEO DOWNLOADER"
APP_VERSION = "1.0.0"

Window.clearcolor = hx("#f4f6f8")
Window.softinput_mode = "below_target"


# -----------------------------------------------------------------------------
# UI primitives
# -----------------------------------------------------------------------------
class Card(BoxLayout):
    bg = ListProperty(hx("#ffffff"))
    radius = NumericProperty(dp(14))

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            self._color = Color(rgba=self.bg)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[self.radius])
        self.bind(pos=self._update_canvas, size=self._update_canvas,
                  bg=self._update_canvas, radius=self._update_canvas)
        self._update_canvas()

    def _update_canvas(self, *_):
        self._color.rgba = self.bg
        self._rect.pos = self.pos
        self._rect.size = self.size
        self._rect.radius = [self.radius]


class AppButton(Button):
    fill = ListProperty(hx("#e51b23"))
    radius = NumericProperty(dp(9))

    def __init__(self, **kwargs):
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_down", "")
        kwargs["background_color"] = (0, 0, 0, 0)
        kwargs.setdefault("bold", True)
        kwargs.setdefault("color", (1, 1, 1, 1))
        super().__init__(**kwargs)
        with self.canvas.before:
            self._color = Color(rgba=self.fill)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[self.radius])
        self.bind(pos=self._update_canvas, size=self._update_canvas,
                  fill=self._update_canvas, radius=self._update_canvas,
                  state=self._update_canvas)
        self._update_canvas()

    def _update_canvas(self, *_):
        color = list(self.fill)
        if self.state == "down":
            color = [color[0] * 0.86, color[1] * 0.86, color[2] * 0.86, color[3]]
        self._color.rgba = color
        self._rect.pos = self.pos
        self._rect.size = self.size
        self._rect.radius = [self.radius]


class AppLabel(Label):
    def __init__(self, **kwargs):
        kwargs.setdefault("color", hx("#273444"))
        kwargs.setdefault("halign", "left")
        kwargs.setdefault("valign", "middle")
        super().__init__(**kwargs)
        self.bind(size=self._sync_text_size)
        self._sync_text_size()

    def _sync_text_size(self, *_):
        self.text_size = self.size


# -----------------------------------------------------------------------------
# Downloader helpers
# -----------------------------------------------------------------------------
def clean_url(value):
    value = (value or "").strip()
    if not value:
        raise ValueError("Masukkan URL video terlebih dahulu.")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL harus diawali http:// atau https://")
    if any(char.isspace() for char in value):
        raise ValueError("URL mengandung spasi yang tidak valid.")
    return value


def format_bytes(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "-"
    if value < 0:
        return "-"
    units = ["B", "KB", "MB", "GB", "TB"]
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return "%.1f %s" % (value, unit)
        value /= 1024.0
    return "-"


def format_seconds(value):
    try:
        seconds = max(0, int(value))
    except (TypeError, ValueError):
        return "-"
    hours, rem = divmod(seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours:
        return "%02d:%02d:%02d" % (hours, minutes, seconds)
    return "%02d:%02d" % (minutes, seconds)


def get_download_directory(app):
    """Gunakan folder Download app-specific pada Android; ~/Downloads di desktop."""
    if platform == "android":
        try:
            from jnius import autoclass
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            environment = autoclass("android.os.Environment")
            folder = activity.getExternalFilesDir(environment.DIRECTORY_DOWNLOADS)
            if folder is not None:
                path = str(folder.getAbsolutePath())
                os.makedirs(path, exist_ok=True)
                return path
        except Exception as exc:  # noqa: BLE001
            print("Folder eksternal Android tidak tersedia:", exc)
        path = os.path.join(app.user_data_dir, "Downloads")
    else:
        path = os.path.join(os.path.expanduser("~"), "Downloads", "ArinexVideoDownloader")
    os.makedirs(path, exist_ok=True)
    return path


def get_format_selector(choice):
    """Memilih format satu-file agar tidak mewajibkan FFmpeg untuk merge audio/video."""
    selectors = {
        "Otomatis / terbaik": "best[ext=mp4]/best",
        "MP4 hingga 1080p": "best[height<=1080][ext=mp4]/best[height<=1080]/best",
        "MP4 hingga 720p": "best[height<=720][ext=mp4]/best[height<=720]/best",
        "MP4 hingga 480p": "best[height<=480][ext=mp4]/best[height<=480]/best",
        "Audio (format asli)": "bestaudio/best",
    }
    return selectors.get(choice, selectors["Otomatis / terbaik"])


def friendly_error(exc):
    message = str(exc).strip() or exc.__class__.__name__
    message = message.replace("\\n", " ")
    if len(message) > 650:
        message = message[:650] + "..."
    return message


# -----------------------------------------------------------------------------
# Kivy application
# -----------------------------------------------------------------------------
class DownloaderRoot(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", **kwargs)
        self.events = queue.Queue()
        self.worker = None
        self.busy = False
        self.last_file = ""
        self.current_info = None
        self.download_dir = get_download_directory(App.get_running_app())
        self._build_ui()
        Clock.schedule_interval(self._poll_events, 0.15)
        self._set_status("Siap. Tempel tautan video untuk mulai.", "#475569")
        self._set_output_path()

    def _build_ui(self):
        header = BoxLayout(
            orientation="horizontal", size_hint_y=None, height=dp(60),
            padding=[dp(16), dp(8)], spacing=dp(10),
        )
        with header.canvas.before:
            Color(*hx("#e51b23"))
            header_bg = RoundedRectangle(pos=header.pos, size=header.size, radius=[0])
        header.bind(pos=lambda w, *_: setattr(header_bg, "pos", w.pos),
                    size=lambda w, *_: setattr(header_bg, "size", w.size))
        title_box = BoxLayout(orientation="vertical")
        title_box.add_widget(AppLabel(
            text="ARINEX VIDEO DOWNLOADER", color=(1, 1, 1, 1),
            bold=True, font_size=sp(17), size_hint_y=0.65,
        ))
        title_box.add_widget(AppLabel(
            text="Versi " + APP_VERSION, color=(1, 1, 1, 0.82),
            font_size=sp(10), size_hint_y=0.35,
        ))
        header.add_widget(title_box)
        self.add_widget(header)

        scroll = ScrollView(do_scroll_x=False, bar_width=dp(4))
        content = BoxLayout(
            orientation="vertical", size_hint_y=None,
            padding=[dp(14), dp(14), dp(14), dp(20)], spacing=dp(12),
        )
        content.bind(minimum_height=content.setter("height"))

        intro = Card(orientation="vertical", size_hint_y=None, height=dp(86),
                     padding=dp(14), spacing=dp(4))
        intro.add_widget(AppLabel(
            text="UNDUH VIDEO DARI TAUTAN", bold=True, font_size=sp(16),
            color=hx("#1f2937"), size_hint_y=None, height=dp(27),
        ))
        intro.add_widget(AppLabel(
            text="YouTube • Facebook • Instagram • TikTok • dan situs lain yang didukung yt-dlp",
            font_size=sp(12), color=hx("#64748b"), valign="top",
        ))
        content.add_widget(intro)

        url_card = Card(orientation="vertical", size_hint_y=None, height=dp(184),
                        padding=dp(14), spacing=dp(9))
        url_card.add_widget(AppLabel(
            text="URL VIDEO", bold=True, font_size=sp(13),
            size_hint_y=None, height=dp(22),
        ))
        self.url_input = TextInput(
            hint_text="Tempel URL video di sini...", multiline=False,
            size_hint_y=None, height=dp(48), font_size=sp(14),
            padding=[dp(10), dp(13)], background_normal="",
            background_active="", background_color=hx("#f8fafc"),
            foreground_color=hx("#1f2937"), cursor_color=hx("#e51b23"),
        )
        url_card.add_widget(self.url_input)
        url_buttons = BoxLayout(orientation="horizontal", size_hint_y=None,
                                height=dp(44), spacing=dp(8))
        paste_btn = AppButton(text="TEMPEL", fill=hx("#475569"), font_size=sp(12))
        paste_btn.bind(on_release=self.paste_url)
        self.check_btn = AppButton(text="CEK TAUTAN", font_size=sp(12))
        self.check_btn.bind(on_release=self.check_url)
        url_buttons.add_widget(paste_btn)
        url_buttons.add_widget(self.check_btn)
        url_card.add_widget(url_buttons)
        content.add_widget(url_card)

        options_card = Card(orientation="vertical", size_hint_y=None, height=dp(126),
                            padding=dp(14), spacing=dp(8))
        options_card.add_widget(AppLabel(
            text="PILIH FORMAT", bold=True, font_size=sp(13),
            size_hint_y=None, height=dp(22),
        ))
        self.format_spinner = Spinner(
            text="Otomatis / terbaik",
            values=("Otomatis / terbaik", "MP4 hingga 1080p", "MP4 hingga 720p",
                    "MP4 hingga 480p", "Audio (format asli)"),
            size_hint_y=None, height=dp(46), font_size=sp(13),
            background_normal="", background_color=hx("#e8eef5"),
            color=hx("#1f2937"),
        )
        options_card.add_widget(self.format_spinner)
        content.add_widget(options_card)

        detail_card = Card(orientation="vertical", size_hint_y=None, height=dp(112),
                           padding=dp(14), spacing=dp(4))
        detail_card.add_widget(AppLabel(
            text="INFORMASI VIDEO", bold=True, font_size=sp(13),
            size_hint_y=None, height=dp(22),
        ))
        self.info_label = AppLabel(
            text="Belum ada tautan yang diperiksa.", font_size=sp(12),
            color=hx("#64748b"), valign="top",
        )
        detail_card.add_widget(self.info_label)
        content.add_widget(detail_card)

        progress_card = Card(orientation="vertical", size_hint_y=None, height=dp(148),
                             padding=dp(14), spacing=dp(8))
        progress_card.add_widget(AppLabel(
            text="PROGRES UNDUHAN", bold=True, font_size=sp(13),
            size_hint_y=None, height=dp(22),
        ))
        self.progress = ProgressBar(max=100, value=0, size_hint_y=None, height=dp(12))
        progress_card.add_widget(self.progress)
        self.progress_label = AppLabel(
            text="0%  •  Menunggu", font_size=sp(12), color=hx("#475569"),
            size_hint_y=None, height=dp(22),
        )
        progress_card.add_widget(self.progress_label)
        self.status_label = AppLabel(
            text="Siap.", font_size=sp(12), color=hx("#475569"), valign="top",
        )
        progress_card.add_widget(self.status_label)
        content.add_widget(progress_card)

        self.download_btn = AppButton(
            text="UNDUH VIDEO", size_hint_y=None, height=dp(52),
            font_size=sp(15), disabled=True,
        )
        self.download_btn.bind(on_release=self.start_download)
        content.add_widget(self.download_btn)

        output_card = Card(orientation="vertical", size_hint_y=None, height=dp(112),
                           padding=dp(14), spacing=dp(6))
        output_card.add_widget(AppLabel(
            text="LOKASI PENYIMPANAN", bold=True, font_size=sp(12),
            size_hint_y=None, height=dp(20),
        ))
        self.path_label = AppLabel(text="", font_size=sp(10), color=hx("#64748b"),
                                   valign="top")
        output_card.add_widget(self.path_label)
        path_btn = AppButton(
            text="SALIN LOKASI", fill=hx("#475569"),
            size_hint_y=None, height=dp(36), font_size=sp(11),
        )
        path_btn.bind(on_release=self.copy_output_path)
        output_card.add_widget(path_btn)
        content.add_widget(output_card)

        note = AppLabel(
            text=("Gunakan hanya untuk video milik Anda, domain publik, atau konten "
                  "yang pemiliknya memberi izin. Tautan privat, konten berbayar, "
                  "DRM, dan pembatasan akses tidak dibuka oleh aplikasi ini."),
            size_hint_y=None, font_size=sp(10), color=hx("#7c8795"),
            valign="top",
        )
        note.bind(width=lambda inst, width: setattr(inst, "text_size", (width, None)),
                  texture_size=lambda inst, size: setattr(inst, "height", size[1] + dp(4)))
        content.add_widget(note)

        scroll.add_widget(content)
        self.add_widget(scroll)

    def _set_output_path(self):
        self.path_label.text = self.download_dir

    def _set_status(self, text, color="#475569"):
        self.status_label.text = text
        self.status_label.color = hx(color)

    def _set_busy(self, busy):
        self.busy = busy
        self.check_btn.disabled = busy
        self.download_btn.disabled = busy or self.current_info is None
        self.url_input.disabled = busy
        self.format_spinner.disabled = busy

    def paste_url(self, *_):
        try:
            value = Clipboard.paste()
            if value:
                self.url_input.text = value.strip()
                self._set_status("URL ditempel dari clipboard.")
            else:
                self._set_status("Clipboard kosong.", "#b45309")
        except Exception as exc:  # noqa: BLE001
            self._set_status("Gagal membaca clipboard: " + friendly_error(exc), "#b91c1c")

    def check_url(self, *_):
        if self.busy:
            return
        try:
            url = clean_url(self.url_input.text)
        except ValueError as exc:
            self._set_status(str(exc), "#b91c1c")
            return
        self.current_info = None
        self.download_btn.disabled = True
        self.info_label.text = "Memeriksa tautan..."
        self.progress.value = 0
        self.progress_label.text = "0%  •  Memeriksa tautan"
        self._set_busy(True)
        self._set_status("Menghubungi sumber video...", "#005eaa")
        self.worker = threading.Thread(target=self._check_worker, args=(url,), daemon=True)
        self.worker.start()

    def _check_worker(self, url):
        try:
            from yt_dlp import YoutubeDL
        except Exception as exc:  # noqa: BLE001
            self.events.put(("check_error", "Modul yt-dlp belum tersedia: " + friendly_error(exc)))
            return

        options = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
            "socket_timeout": 25,
            "retries": 2,
            "extractor_retries": 2,
        }
        try:
            with YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=False)
            if not isinstance(info, dict):
                raise RuntimeError("Sumber tidak mengembalikan informasi video tunggal.")
            data = {
                "title": info.get("title") or "Tanpa judul",
                "uploader": info.get("uploader") or info.get("channel") or "Tidak diketahui",
                "duration": info.get("duration"),
                "size": info.get("filesize") or info.get("filesize_approx"),
                "extractor": info.get("extractor_key") or info.get("extractor") or "Situs video",
                "webpage_url": info.get("webpage_url") or url,
            }
            self.events.put(("checked", data))
        except Exception as exc:  # noqa: BLE001
            self.events.put(("check_error", friendly_error(exc)))

    def start_download(self, *_):
        if self.busy:
            return
        try:
            url = clean_url(self.url_input.text)
        except ValueError as exc:
            self._set_status(str(exc), "#b91c1c")
            return
        if self.current_info is None:
            self._set_status("Tekan CEK TAUTAN sebelum mengunduh.", "#b45309")
            return

        choice = self.format_spinner.text
        selector = get_format_selector(choice)
        self.progress.value = 0
        self.progress_label.text = "0%  •  Menyiapkan unduhan"
        self._set_busy(True)
        self._set_status("Unduhan dimulai. Jangan tutup aplikasi dulu.", "#005eaa")
        self.worker = threading.Thread(
            target=self._download_worker, args=(url, selector), daemon=True
        )
        self.worker.start()

    def _download_worker(self, url, selector):
        try:
            from yt_dlp import YoutubeDL
        except Exception as exc:  # noqa: BLE001
            self.events.put(("download_error", "Modul yt-dlp belum tersedia: " + friendly_error(exc)))
            return

        os.makedirs(self.download_dir, exist_ok=True)

        def progress_hook(data):
            status = data.get("status")
            if status == "downloading":
                downloaded = data.get("downloaded_bytes") or 0
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                percent = (float(downloaded) / float(total) * 100.0) if total else 0.0
                self.events.put(("progress", {
                    "percent": max(0.0, min(99.5, percent)),
                    "downloaded": downloaded,
                    "total": total,
                    "speed": data.get("speed"),
                    "eta": data.get("eta"),
                    "filename": data.get("filename") or "",
                }))
            elif status == "finished":
                self.events.put(("stage", "Transfer selesai. Menyelesaikan file..."))

        options = {
            "format": selector,
            "outtmpl": os.path.join(self.download_dir, "%(title).160s [%(id)s].%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "windowsfilenames": True,
            "continuedl": True,
            "retries": 3,
            "fragment_retries": 3,
            "socket_timeout": 30,
            "progress_hooks": [progress_hook],
            # Hindari merge audio/video agar tidak mengandalkan binary FFmpeg.
            # Karena itu format yang dipilih adalah format single-file.
        }
        try:
            with YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=True)
                filepath = ""
                if isinstance(info, dict):
                    filepath = info.get("filepath") or info.get("_filename") or ""
                    if not filepath:
                        requested = info.get("requested_downloads") or []
                        if requested and isinstance(requested[0], dict):
                            filepath = requested[0].get("filepath") or requested[0].get("_filename") or ""
                    if not filepath:
                        try:
                            filepath = ydl.prepare_filename(info)
                        except Exception:  # noqa: BLE001
                            filepath = ""
                if filepath and os.path.isfile(filepath):
                    self.events.put(("download_done", filepath))
                else:
                    self.events.put(("download_done_unknown", self.download_dir))
        except Exception as exc:  # noqa: BLE001
            self.events.put(("download_error", friendly_error(exc)))

    def _poll_events(self, _dt):
        try:
            while True:
                event = self.events.get_nowait()
                kind, payload = event
                if kind == "checked":
                    self.current_info = payload
                    duration = format_seconds(payload.get("duration"))
                    size = format_bytes(payload.get("size"))
                    self.info_label.text = (
                        "%s\nUploader: %s\nDurasi: %s  •  Perkiraan ukuran: %s\nSumber: %s"
                        % (payload.get("title"), payload.get("uploader"), duration,
                           size, payload.get("extractor"))
                    )
                    self._set_busy(False)
                    self.download_btn.disabled = False
                    self._set_status("Tautan berhasil diperiksa. Silakan pilih format.", "#15803d")
                    self.progress_label.text = "0%  •  Siap diunduh"
                elif kind == "check_error":
                    self.current_info = None
                    self.info_label.text = "Informasi video tidak tersedia."
                    self._set_busy(False)
                    self.download_btn.disabled = True
                    self._set_status("Gagal memeriksa: " + payload, "#b91c1c")
                elif kind == "progress":
                    percent = payload.get("percent") or 0
                    self.progress.value = percent
                    speed = format_bytes(payload.get("speed")) + "/s" if payload.get("speed") else "-"
                    eta = format_seconds(payload.get("eta")) if payload.get("eta") is not None else "-"
                    downloaded = format_bytes(payload.get("downloaded"))
                    total = format_bytes(payload.get("total")) if payload.get("total") else "?"
                    self.progress_label.text = "%.1f%%  •  %s / %s  •  %s  •  ETA %s" % (
                        percent, downloaded, total, speed, eta
                    )
                    self._set_status("Sedang mengunduh...", "#005eaa")
                elif kind == "stage":
                    self._set_status(payload, "#005eaa")
                elif kind == "download_done":
                    self.last_file = payload
                    self.progress.value = 100
                    self.progress_label.text = "100%  •  Selesai"
                    self._set_busy(False)
                    self.download_btn.disabled = False
                    self._set_status("Berhasil disimpan: " + os.path.basename(payload), "#15803d")
                elif kind == "download_done_unknown":
                    self.progress.value = 100
                    self.progress_label.text = "100%  •  Selesai"
                    self._set_busy(False)
                    self.download_btn.disabled = False
                    self._set_status("Unduhan selesai. Periksa folder: " + payload, "#15803d")
                elif kind == "download_error":
                    self._set_busy(False)
                    self.download_btn.disabled = self.current_info is None
                    self._set_status("Unduhan gagal: " + payload, "#b91c1c")
        except queue.Empty:
            pass
        return True

    def copy_output_path(self, *_):
        try:
            Clipboard.copy(self.download_dir)
            self._set_status("Lokasi penyimpanan disalin.", "#15803d")
        except Exception as exc:  # noqa: BLE001
            self._set_status("Tidak dapat menyalin lokasi: " + friendly_error(exc), "#b91c1c")


class ArinexVideoDownloaderApp(App):
    title = APP_NAME

    def build(self):
        return DownloaderRoot()

    def on_pause(self):
        # Tidak ada foreground download service pada build awal.
        # Tetap kembalikan True, tetapi Android masih dapat menghentikan proses aplikasi.
        return True


if __name__ == "__main__":
    ArinexVideoDownloaderApp().run()
