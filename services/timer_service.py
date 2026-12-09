# -*- coding: utf-8 -*-
"""TIMER MAXDIS Android foreground service.

Memonitor file kontrol dari aplikasi Kivy, memperbarui notifikasi persisten,
menjaga CPU aktif hanya ketika timer/alarm berjalan, dan memutar notifikasi.mp3
secara berulang tanpa bergantung pada proses UI Kivy.
"""

import json
import os
import time
import traceback

from jnius import autoclass


POLL_SECONDS = 0.25
ALARM_GAP_SECONDS = 5.0
NOTIFICATION_ID = 1
CHANNEL_ID = "timer_maxdis_foreground"


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            value = json.load(fh)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def mmss(milliseconds):
    seconds = max(0, int((milliseconds + 999) // 1000))
    return "%02d:%02d" % (seconds // 60, seconds % 60)


def build_notification(service, text):
    BuildVersion = autoclass("android.os.Build$VERSION")
    sdk = int(BuildVersion.SDK_INT)

    Context = autoclass("android.content.Context")
    Notification = autoclass("android.app.Notification")
    NotificationBuilder = autoclass("android.app.Notification$Builder")
    NotificationManager = autoclass("android.app.NotificationManager")
    PendingIntent = autoclass("android.app.PendingIntent")
    Intent = autoclass("android.content.Intent")
    PythonActivity = autoclass("org.kivy.android.PythonActivity")

    context = service.getApplicationContext()
    manager = context.getSystemService(Context.NOTIFICATION_SERVICE)

    if sdk >= 26:
        NotificationChannel = autoclass("android.app.NotificationChannel")
        channel = NotificationChannel(
            CHANNEL_ID,
            "TIMER MAXDIS",
            NotificationManager.IMPORTANCE_LOW,
        )
        channel.setDescription("Status TIMER MAXDIS saat timer atau sesi aktif")
        manager.createNotificationChannel(channel)
        builder = NotificationBuilder(context, CHANNEL_ID)
    else:
        builder = NotificationBuilder(context)
        builder.setPriority(Notification.PRIORITY_LOW)

    intent = Intent(context, PythonActivity)
    intent.setFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP)
    flags = PendingIntent.FLAG_UPDATE_CURRENT
    if sdk >= 23:
        flags |= PendingIntent.FLAG_IMMUTABLE
    pending = PendingIntent.getActivity(context, 0, intent, flags)

    # Gunakan ikon aplikasi sebagai small icon notifikasi.
    icon_id = int(context.getApplicationInfo().icon)
    builder.setSmallIcon(icon_id)
    builder.setContentTitle("TIMER MAXDIS")
    builder.setContentText(str(text))
    builder.setContentIntent(pending)
    builder.setOngoing(True)
    builder.setOnlyAlertOnce(True)
    builder.setCategory(Notification.CATEGORY_SERVICE)

    notification = builder.build()
    # ID 1 sama dengan ID default PythonService p4a.
    service.startForeground(NOTIFICATION_ID, notification)
    manager.notify(NOTIFICATION_ID, notification)


def release_player(player):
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
    if not alarm_path or not os.path.isfile(alarm_path):
        raise FileNotFoundError("File notifikasi.mp3 tidak ditemukan: %s" % alarm_path)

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

    PythonService = autoclass("org.kivy.android.PythonService")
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

            if mode in ("stop", "", "shutdown"):
                break

            index = control.get("index", "?")
            end_ms = control.get("end", 0)
            try:
                end_ms = int(float(end_ms))
            except (TypeError, ValueError, OverflowError):
                end_ms = 0

            signature = (mode, str(index), end_ms)
            if signature != active_signature:
                # Ketika status berubah, lepaskan audio lama sebelum memproses status baru.
                release_player(player)
                player = None
                alarm_active = False
                next_alarm_at = 0.0
                active_signature = signature

            if mode == "standby":
                # Service dipertahankan antar-lorong untuk menghindari race stop/start.
                # CPU tidak dikunci saat pengguna sedang mengisi QTY berikutnya.
                release_player(player)
                player = None
                alarm_active = False
                release_wake_lock()
                notification_text = "Menunggu QTY lorong berikutnya"

            elif mode == "timer" and end_ms > 0:
                acquire_wake_lock()
                remaining = end_ms - int(time.time() * 1000)
                if remaining > 0:
                    alarm_active = False
                    notification_text = "%s | Sisa %s" % (
                        control.get("label", "Timer berjalan"),
                        mmss(remaining),
                    )
                else:
                    if not alarm_active:
                        alarm_active = True
                        next_alarm_at = time.monotonic()
                    notification_text = "%s | WAKTU HABIS - Alarm aktif" % control.get(
                        "label", "Timer"
                    )

            elif mode == "alarm":
                acquire_wake_lock()
                if not alarm_active:
                    alarm_active = True
                    next_alarm_at = time.monotonic()
                notification_text = "%s | WAKTU HABIS - Alarm aktif" % control.get(
                    "label", "Timer"
                )

            else:
                # Data kontrol tidak valid. Hentikan service dengan aman.
                break

            if notification_text != last_notification:
                try:
                    build_notification(service, notification_text)
                    last_notification = notification_text
                except Exception:
                    traceback.print_exc()

            if alarm_active:
                if player is not None:
                    try:
                        still_playing = bool(player.isPlaying())
                    except Exception:
                        still_playing = False
                    if not still_playing:
                        release_player(player)
                        player = None
                        next_alarm_at = time.monotonic() + ALARM_GAP_SECONDS

                if player is None and time.monotonic() >= next_alarm_at:
                    try:
                        player = play_clip(alarm_path)
                    except Exception:
                        traceback.print_exc()
                        next_alarm_at = time.monotonic() + ALARM_GAP_SECONDS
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
