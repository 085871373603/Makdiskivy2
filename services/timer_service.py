# -*- coding: utf-8 -*-
"""TIMER MAXDIS - Android foreground service.

Fungsi:
- Membaca file kontrol dari aplikasi Kivy.
- Menampilkan notifikasi foreground persisten.
- Menampilkan dua kondisi notifikasi: timer aktif dan standby.
- Menggunakan nuansa biru Windows XP/.NET dengan angka timer hijau.
- Menjaga CPU tetap aktif hanya saat timer/alarm berjalan.
- Memutar notifikasi.mp3 berulang ketika waktu habis.

Catatan:
Warna latar notifikasi menggunakan API colorized Android. Tampilan akhir
masih mengikuti implementasi System UI pada perangkat masing-masing.
"""

import json
import os
import time
import traceback

from jnius import autoclass


# -----------------------------------------------------------------------------
# KONFIGURASI
# -----------------------------------------------------------------------------
POLL_SECONDS = 0.25
ALARM_GAP_SECONDS = 5.0
NOTIFICATION_ID = 1
CHANNEL_ID = "timer_maxdis_foreground"

NOTIFICATION_TITLE = "TIMERMAXDIS RUNNING"

# Palet biru Windows XP Luna / Microsoft .NET-inspired.
# Android memakai satu warna dasar, bukan gradient atau custom Windows skin.
ACTIVE_BACKGROUND = "#245EDB"
STANDBY_BACKGROUND = "#315F86"

# Hijau terang untuk angka countdown.
TIMER_GREEN = "#7CFC00"


# -----------------------------------------------------------------------------
# UTILITAS FILE DAN WAKTU
# -----------------------------------------------------------------------------
def read_json(path):
    """Baca file kontrol JSON; kembalikan dict kosong jika gagal."""
    try:
        with open(path, "r", encoding="utf-8") as file_handle:
            value = json.load(file_handle)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def mmss(milliseconds):
    """Konversi sisa milidetik menjadi format MM:SS."""
    seconds = max(0, int((milliseconds + 999) // 1000))
    return "%02d:%02d" % (seconds // 60, seconds % 60)


# -----------------------------------------------------------------------------
# FORMAT TEKS NOTIFIKASI
# -----------------------------------------------------------------------------
def make_green_timer_text(timer_value):
    """Warnai hanya bagian angka timer dengan hijau."""
    prefix = "SEDANG MENGERJAKAN | "
    full_text = prefix + str(timer_value)

    try:
        SpannableString = autoclass("android.text.SpannableString")
        ForegroundColorSpan = autoclass(
            "android.text.style.ForegroundColorSpan"
        )
        Spanned = autoclass("android.text.Spanned")
        Color = autoclass("android.graphics.Color")

        spannable = SpannableString(full_text)
        green = Color.parseColor(TIMER_GREEN)
        color_span = ForegroundColorSpan(green)

        spannable.setSpan(
            color_span,
            len(prefix),
            len(full_text),
            Spanned.SPAN_EXCLUSIVE_EXCLUSIVE,
        )
        return spannable

    except Exception:
        # Notifikasi tetap tampil jika pemformatan warna tidak didukung.
        traceback.print_exc()
        return full_text


# -----------------------------------------------------------------------------
# NOTIFIKASI ANDROID
# -----------------------------------------------------------------------------
def build_notification(service, state, timer_value=None):
    """Buat/perbarui notifikasi foreground TIMER MAXDIS."""
    BuildVersion = autoclass("android.os.Build$VERSION")
    sdk = int(BuildVersion.SDK_INT)

    Context = autoclass("android.content.Context")
    Notification = autoclass("android.app.Notification")
    NotificationBuilder = autoclass(
        "android.app.Notification$Builder"
    )
    NotificationManager = autoclass(
        "android.app.NotificationManager"
    )
    PendingIntent = autoclass("android.app.PendingIntent")
    Intent = autoclass("android.content.Intent")
    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    Color = autoclass("android.graphics.Color")

    context = service.getApplicationContext()
    manager = context.getSystemService(Context.NOTIFICATION_SERVICE)

    # Notification Channel untuk Android 8.0/API 26 ke atas.
    if sdk >= 26:
        NotificationChannel = autoclass(
            "android.app.NotificationChannel"
        )
        channel = NotificationChannel(
            CHANNEL_ID,
            "TIMER MAXDIS",
            NotificationManager.IMPORTANCE_LOW,
        )
        channel.setDescription(
            "Status TIMER MAXDIS saat timer atau sesi aktif"
        )
        manager.createNotificationChannel(channel)
        builder = NotificationBuilder(context, CHANNEL_ID)
    else:
        builder = NotificationBuilder(context)
        builder.setPriority(Notification.PRIORITY_LOW)

    # Ketika notifikasi ditekan, buka kembali aplikasi Kivy.
    intent = Intent(context, PythonActivity)
    intent.setFlags(
        Intent.FLAG_ACTIVITY_CLEAR_TOP
        | Intent.FLAG_ACTIVITY_SINGLE_TOP
    )

    pending_flags = PendingIntent.FLAG_UPDATE_CURRENT
    if sdk >= 23:
        pending_flags |= PendingIntent.FLAG_IMMUTABLE

    pending_intent = PendingIntent.getActivity(
        context,
        0,
        intent,
        pending_flags,
    )

    # Small icon aplikasi.
    icon_id = int(context.getApplicationInfo().icon)
    builder.setSmallIcon(icon_id)

    # Judul tetap sama di kedua kondisi.
    builder.setContentTitle(NOTIFICATION_TITLE)

    if state == "standby":
        content_text = "MENUNGGU PENGERJAAN BERIKUTNYA"
        background_hex = STANDBY_BACKGROUND
    else:
        if timer_value is None:
            timer_value = "00:00"
        content_text = make_green_timer_text(timer_value)
        background_hex = ACTIVE_BACKGROUND

    builder.setContentText(content_text)
    builder.setContentIntent(pending_intent)

    # Tandai sebagai notifikasi proses yang sedang berlangsung.
    builder.setOngoing(True)
    builder.setAutoCancel(False)
    builder.setOnlyAlertOnce(True)
    builder.setCategory(Notification.CATEGORY_SERVICE)

    # Tema biru Windows XP/.NET-inspired.
    # setColorized tersedia mulai Android 8.0/API 26.
    if sdk >= 21:
        builder.setColor(Color.parseColor(background_hex))

    if sdk >= 26:
        builder.setColorized(True)

    notification = builder.build()

    # Mencegah Clear All menghapus notifikasi jika Android/System UI
    # menghormati FLAG_NO_CLEAR. Android 14+ tetap dapat mengizinkan
    # swipe individual pada foreground notification ketika perangkat
    # terbuka; hal ini dikendalikan oleh sistem operasi.
    notification.flags = (
        int(notification.flags)
        | int(Notification.FLAG_NO_CLEAR)
    )

    # Satu ID yang sama memperbarui foreground notification yang aktif.
    service.startForeground(NOTIFICATION_ID, notification)


# -----------------------------------------------------------------------------
# PEMUTAR AUDIO ALARM
# -----------------------------------------------------------------------------
def release_player(player):
    """Hentikan dan lepaskan MediaPlayer dengan aman."""
    if player is None:
        return

    try:
        if player.isPlaying():
            player.stop()
    except Exception:
        pass

    try:
        player.reset()
    except Exception:
        pass

    try:
        player.release()
    except Exception:
        pass


def play_clip(alarm_path):
    """Putar satu kali notifikasi.mp3; pengulangan diatur oleh loop service."""
    if not alarm_path or not os.path.isfile(alarm_path):
        raise FileNotFoundError(
            "File notifikasi.mp3 tidak ditemukan: %s" % alarm_path
        )

    MediaPlayer = autoclass("android.media.MediaPlayer")
    AudioManager = autoclass("android.media.AudioManager")

    player = MediaPlayer()
    try:
        player.setAudioStreamType(AudioManager.STREAM_ALARM)
        player.setDataSource(alarm_path)
        player.prepare()
        player.setLooping(False)
        player.start()
        return player
    except Exception:
        release_player(player)
        raise


# -----------------------------------------------------------------------------
# FOREGROUND SERVICE LOOP
# -----------------------------------------------------------------------------
def run_service():
    raw_arg = os.environ.get("PYTHON_SERVICE_ARGUMENT", "")
    try:
        config = json.loads(raw_arg) if raw_arg else {}
    except (ValueError, TypeError):
        config = {}

    control_path = config.get("control_path")
    alarm_path = config.get("alarm_path")

    if not control_path:
        print("TIMER MAXDIS service: control_path tidak diberikan")
        return

    PythonService = autoclass(
        "org.kivy.android.PythonService"
    )
    service = PythonService.mService

    if service is None:
        print("TIMER MAXDIS service: PythonService.mService None")
        return

    Context = autoclass("android.content.Context")
    PowerManager = autoclass("android.os.PowerManager")
    power_manager = service.getSystemService(Context.POWER_SERVICE)

    wake_lock = power_manager.newWakeLock(
        PowerManager.PARTIAL_WAKE_LOCK,
        "TIMERMAXDIS:BackgroundTimer",
    )
    wake_lock.setReferenceCounted(False)

    def acquire_wake_lock():
        try:
            if not wake_lock.isHeld():
                wake_lock.acquire()
        except Exception:
            traceback.print_exc()

    def release_wake_lock():
        try:
            if wake_lock.isHeld():
                wake_lock.release()
        except Exception:
            traceback.print_exc()

    player = None
    next_alarm_at = 0.0
    alarm_active = False
    last_notification = None
    active_signature = None

    try:
        while True:
            control = read_json(control_path)
            mode = str(control.get("mode", "stop")).lower()

            # Stop service hanya jika aplikasi menulis stop/shutdown.
            if mode in ("stop", "", "shutdown"):
                break

            index = control.get("index", "?")
            end_ms = control.get("end", 0)
            try:
                end_ms = int(float(end_ms))
            except (TypeError, ValueError, OverflowError):
                end_ms = 0

            # Reset alarm jika lorong/status/end-time berubah.
            signature = (mode, str(index), end_ms)
            if signature != active_signature:
                release_player(player)
                player = None
                alarm_active = False
                next_alarm_at = 0.0
                active_signature = signature

            notification_state = None
            timer_display = None

            # ---------------------------------------------------------
            # KONDISI 1: TIMER BERJALAN / WAKTU HABIS
            # ---------------------------------------------------------
            if mode == "timer" and end_ms > 0:
                acquire_wake_lock()

                remaining = end_ms - int(time.time() * 1000)
                notification_state = "active"

                if remaining > 0:
                    alarm_active = False
                    timer_display = mmss(remaining)
                else:
                    if not alarm_active:
                        alarm_active = True
                        next_alarm_at = time.monotonic()
                    timer_display = "00:00"

                notification_key = ("active", timer_display)

            # ---------------------------------------------------------
            # KONDISI 1: ALARM AKTIF
            # ---------------------------------------------------------
            elif mode == "alarm":
                acquire_wake_lock()

                if not alarm_active:
                    alarm_active = True
                    next_alarm_at = time.monotonic()

                notification_state = "active"
                timer_display = "00:00"
                notification_key = ("active", timer_display)

            # ---------------------------------------------------------
            # KONDISI 2: STANDBY / MENUNGGU
            # ---------------------------------------------------------
            elif mode == "standby":
                release_player(player)
                player = None
                alarm_active = False
                release_wake_lock()

                notification_state = "standby"
                notification_key = ("standby",)

            else:
                # Mode tidak dikenal: hentikan service dengan aman.
                break

            # Perbarui notifikasi hanya ketika teks/status berubah.
            if notification_key != last_notification:
                try:
                    build_notification(
                        service,
                        notification_state,
                        timer_display,
                    )
                    last_notification = notification_key
                except Exception:
                    traceback.print_exc()

            # ---------------------------------------------------------
            # PUTAR ALARM BERULANG
            # ---------------------------------------------------------
            if alarm_active:
                if player is not None:
                    try:
                        still_playing = bool(player.isPlaying())
                    except Exception:
                        still_playing = False

                    if not still_playing:
                        release_player(player)
                        player = None
                        next_alarm_at = (
                            time.monotonic() + ALARM_GAP_SECONDS
                        )

                if (
                    player is None
                    and time.monotonic() >= next_alarm_at
                ):
                    try:
                        player = play_clip(alarm_path)
                    except Exception:
                        traceback.print_exc()
                        next_alarm_at = (
                            time.monotonic() + ALARM_GAP_SECONDS
                        )

            elif player is not None:
                release_player(player)
                player = None

            time.sleep(POLL_SECONDS)

    except Exception:
        traceback.print_exc()

    finally:
        release_player(player)
        release_wake_lock()

        try:
            service.stopForeground(True)
        except Exception:
            pass

        try:
            service.stopSelf()
        except Exception:
            pass


if __name__ == "__main__":
    run_service()
