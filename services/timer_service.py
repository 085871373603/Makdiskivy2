# -*- coding: utf-8 -*-
"""TIMER MAXDIS - Android foreground timer + daily schedule service.

Responsibilities:
- Keep the active countdown and timer-finished alarm running in background.
- Check four user-configurable daily alarm times.
- Reset all six lorong histories once for each scheduled alarm occurrence.
- Repeat scheduled warning audio until the user acknowledges it in the Kivy UI.
- Keep a persistent foreground-service notification visible.

The service uses the Android device's local timezone. A PARTIAL_WAKE_LOCK is
held while this scheduler service is alive so its polling loop can still run
when the display is off. This improves punctuality but increases battery use.
"""

import json
import os
import time
import traceback

from jnius import autoclass


POLL_SECONDS = 1.0
ALARM_GAP_SECONDS = 5.0
NOTIFICATION_ID = 1
CHANNEL_SERVICE = "timer_maxdis_service_v4"
CHANNEL_ALARM = "timer_maxdis_alarm_v4"
DEFAULT_SCHEDULE_TIMES = ["02:00", "09:00", "14:00", "20:00"]


# -----------------------------------------------------------------------------
# FILE HELPERS
# -----------------------------------------------------------------------------
def read_json(path):
    if not path:
        return {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def write_json(path, data):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    temp_path = path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
        handle.flush()
        try:
            os.fsync(handle.fileno())
        except OSError:
            pass
    os.replace(temp_path, path)


def sanitize_schedule_times(values):
    """Return exactly four distinct valid HH:MM values."""
    if not isinstance(values, list):
        return list(DEFAULT_SCHEDULE_TIMES)

    result = []
    for raw in values:
        value = str(raw).strip()
        if len(value) != 5 or value[2] != ":":
            continue
        try:
            hour_text, minute_text = value.split(":")
            hour = int(hour_text)
            minute = int(minute_text)
        except (TypeError, ValueError):
            continue
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            normalized = "%02d:%02d" % (hour, minute)
            if normalized not in result:
                result.append(normalized)

    if len(result) != 4:
        return list(DEFAULT_SCHEDULE_TIMES)
    return sorted(result)


def mmss(milliseconds):
    seconds = max(0, int((milliseconds + 999) // 1000))
    return "%02d:%02d" % (seconds // 60, seconds % 60)


def reset_timer_history(state_path):
    """Atomically reset all six visible quantities and all session records."""
    if not state_path:
        raise ValueError("state_path tidak tersedia")

    state = read_json(state_path)
    state.pop("timer", None)
    state["session"] = {
        "index": 0,
        "qtyHistory": [0] * 6,
        "completedLorong": [False] * 6,
        "sessionStartTimestampMs": 0,
        "sessionRecords": [],
    }
    write_json(state_path, state)


# -----------------------------------------------------------------------------
# ANDROID NOTIFICATION
# -----------------------------------------------------------------------------
def build_notification(service, status, content_text):
    BuildVersion = autoclass("android.os.Build$VERSION")
    sdk = int(BuildVersion.SDK_INT)

    Context = autoclass("android.content.Context")
    Notification = autoclass("android.app.Notification")
    NotificationBuilder = autoclass("android.app.Notification$Builder")
    NotificationManager = autoclass("android.app.NotificationManager")
    PendingIntent = autoclass("android.app.PendingIntent")
    Intent = autoclass("android.content.Intent")
    PythonActivity = autoclass("org.kivy.android.PythonActivity")

    manager = service.getSystemService(Context.NOTIFICATION_SERVICE)
    is_alarm = status in ("scheduled_alarm", "timer_alarm")
    channel_id = CHANNEL_ALARM if is_alarm else CHANNEL_SERVICE

    if sdk >= 26:
        NotificationChannel = autoclass("android.app.NotificationChannel")
        importance = (
            NotificationManager.IMPORTANCE_HIGH
            if is_alarm
            else NotificationManager.IMPORTANCE_LOW
        )
        channel = NotificationChannel(
            channel_id,
            "TIMER MAXDIS - Alarm" if is_alarm else "TIMER MAXDIS - Status",
            importance,
        )
        channel.setDescription(
            "Peringatan alarm TIMER MAXDIS" if is_alarm
            else "Status timer dan scheduler TIMER MAXDIS"
        )
        manager.createNotificationChannel(channel)
        builder = NotificationBuilder(service, channel_id)
    else:
        builder = NotificationBuilder(service)
        builder.setPriority(
            Notification.PRIORITY_HIGH if is_alarm else Notification.PRIORITY_LOW
        )

    intent = Intent(service, PythonActivity)
    intent.setFlags(
        Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP
    )
    flags = PendingIntent.FLAG_UPDATE_CURRENT
    if sdk >= 23:
        flags |= PendingIntent.FLAG_IMMUTABLE
    pending = PendingIntent.getActivity(service, 0, intent, flags)

    icon_id = int(service.getApplicationInfo().icon)
    builder.setSmallIcon(icon_id)
    builder.setContentTitle("TIMER MAXDIS")
    builder.setContentText(str(content_text))
    builder.setContentIntent(pending)
    builder.setOngoing(True)
    builder.setAutoCancel(False)
    builder.setOnlyAlertOnce(True)
    builder.setCategory(
        Notification.CATEGORY_ALARM if is_alarm else Notification.CATEGORY_SERVICE
    )

    notification = builder.build()
    notification.flags = (
        int(notification.flags) | int(Notification.FLAG_NO_CLEAR)
    )
    service.startForeground(NOTIFICATION_ID, notification)


# -----------------------------------------------------------------------------
# AUDIO PLAYER
# -----------------------------------------------------------------------------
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
        raise FileNotFoundError(
            "File notifikasi.mp3 tidak ditemukan: %s" % alarm_path
        )

    MediaPlayer = autoclass("android.media.MediaPlayer")
    AudioManager = autoclass("android.media.AudioManager")
    player = MediaPlayer()
    try:
        player.setAudioStreamType(AudioManager.STREAM_ALARM)
        player.setDataSource(alarm_path)
        player.setLooping(False)
        player.prepare()
        player.start()
        return player
    except Exception:
        release_player(player)
        raise


# -----------------------------------------------------------------------------
# MAIN SERVICE LOOP
# -----------------------------------------------------------------------------
def run_service():
    raw_argument = os.environ.get("PYTHON_SERVICE_ARGUMENT", "")
    try:
        config = json.loads(raw_argument) if raw_argument else {}
    except (ValueError, TypeError):
        config = {}

    control_path = config.get("control_path")
    alarm_path = config.get("alarm_path")
    state_path = config.get("state_path")

    if not control_path:
        print("TIMER MAXDIS: control_path tidak tersedia", flush=True)
        return

    if not state_path:
        state_path = os.path.join(os.path.dirname(control_path), "state.json")

    event_path = config.get("event_path") or os.path.join(
        os.path.dirname(control_path), "schedule_event.json"
    )
    schedule_state_path = os.path.join(
        os.path.dirname(control_path), "schedule_state.json"
    )

    PythonService = autoclass("org.kivy.android.PythonService")
    service = PythonService.mService
    if service is None:
        print("TIMER MAXDIS: PythonService.mService None", flush=True)
        return

    try:
        service.setAutoRestartService(True)
    except Exception as exc:
        print("TIMER MAXDIS: AutoRestartService:", exc, flush=True)

    Context = autoclass("android.content.Context")
    PowerManager = autoclass("android.os.PowerManager")
    power_manager = service.getSystemService(Context.POWER_SERVICE)
    wake_lock = power_manager.newWakeLock(
        PowerManager.PARTIAL_WAKE_LOCK,
        "TIMERMAXDIS:DailyScheduleService",
    )
    wake_lock.setReferenceCounted(False)

    player = None
    next_alarm_at = 0.0
    previous_alarm_active = False
    last_notification_key = None
    fired_state = read_json(schedule_state_path)
    fired_events = fired_state.get("fired_events", {})
    if not isinstance(fired_events, dict):
        fired_events = {}

    print("TIMER MAXDIS: schedule service started", flush=True)

    try:
        # This lock intentionally keeps the CPU awake for punctual schedule checks.
        # It does not keep the display on.
        wake_lock.acquire()

        while True:
            control = read_json(control_path)
            mode = str(control.get("mode", "schedule")).lower()
            # Legacy stop commands must not kill the daily scheduler.
            if mode in ("stop", "", "shutdown"):
                mode = "schedule"

            schedule_times = sanitize_schedule_times(
                control.get("schedule_times", DEFAULT_SCHEDULE_TIMES)
            )
            ack_schedule_id = str(control.get("ack_schedule_id", ""))

            # ---------------------------------------------------------
            # DAILY SCHEDULE CHECK (device local time)
            # ---------------------------------------------------------
            now_struct = time.localtime()
            today = time.strftime("%Y-%m-%d", now_struct)
            current_hm = time.strftime("%H:%M", now_struct)
            event = read_json(event_path)
            event_id = str(event.get("event_id", ""))
            scheduled_alarm_active = bool(
                event_id and event_id != ack_schedule_id
            )

            if not scheduled_alarm_active and current_hm in schedule_times:
                occurrence_key = today + "|" + current_hm
                if not fired_events.get(occurrence_key):
                    new_event_id = today + "_" + current_hm.replace(":", "")

                    # Jika service restart setelah alarm sudah diakui tetapi
                    # sebelum catatan jadwal tersimpan, jangan bunyikan ulang.
                    if new_event_id == ack_schedule_id:
                        fired_events[occurrence_key] = new_event_id
                        write_json(
                            schedule_state_path,
                            {"fired_events": fired_events},
                        )
                    else:
                        print(
                            "TIMER MAXDIS: scheduled alarm triggered:",
                            current_hm,
                            flush=True,
                        )

                        # Reset persistent state before notifying the UI.
                        reset_timer_history(state_path)

                        event = {
                            "event_id": new_event_id,
                            "date": today,
                            "alarm_time": current_hm,
                            "timestamp": int(time.time()),
                        }
                        write_json(event_path, event)

                        fired_events[occurrence_key] = new_event_id
                        # Keep the small history file bounded.
                        if len(fired_events) > 40:
                            keep_keys = sorted(fired_events.keys())[-40:]
                            fired_events = {
                                key: fired_events[key] for key in keep_keys
                            }
                        write_json(
                            schedule_state_path,
                            {"fired_events": fired_events},
                        )

                        event_id = new_event_id
                        scheduled_alarm_active = True

            # ---------------------------------------------------------
            # DETERMINE CURRENT TIMER / ALARM MODE
            # ---------------------------------------------------------
            alarm_active = False
            notification_status = "standby"
            notification_text = "MENUNGGU JADWAL / PENGERJAAN"
            notification_key = ("standby",)

            if scheduled_alarm_active:
                alarm_active = True
                alarm_time = str(event.get("alarm_time", "--:--"))
                notification_status = "scheduled_alarm"
                notification_text = (
                    "ALARM JADWAL " + alarm_time + " | RIWAYAT DIRESET"
                )
                notification_key = ("scheduled_alarm", event_id)

            elif mode == "timer":
                try:
                    end_ms = int(float(control.get("end", 0)))
                except (TypeError, ValueError, OverflowError):
                    end_ms = 0

                remaining = end_ms - int(time.time() * 1000)
                if end_ms > 0 and remaining > 0:
                    notification_status = "timer"
                    timer_text = mmss(remaining)
                    notification_text = "SEDANG MENGERJAKAN | " + timer_text
                    notification_key = ("timer", timer_text)
                else:
                    alarm_active = True
                    notification_status = "timer_alarm"
                    notification_text = "WAKTU TIMER HABIS"
                    notification_key = ("timer_alarm",)

            elif mode == "alarm":
                alarm_active = True
                notification_status = "timer_alarm"
                notification_text = "WAKTU TIMER HABIS"
                notification_key = ("timer_alarm",)

            elif mode in ("standby", "schedule"):
                notification_status = "standby"
                notification_text = "MENUNGGU PENGERJAAN / JADWAL"
                notification_key = ("standby",)

            else:
                # Unknown commands are handled safely as scheduler standby.
                notification_status = "standby"
                notification_text = "MENUNGGU JADWAL"
                notification_key = ("standby",)

            # ---------------------------------------------------------
            # UPDATE FOREGROUND NOTIFICATION
            # ---------------------------------------------------------
            if notification_key != last_notification_key:
                try:
                    build_notification(
                        service,
                        notification_status,
                        notification_text,
                    )
                    last_notification_key = notification_key
                except Exception:
                    traceback.print_exc()

            # ---------------------------------------------------------
            # REPEATING AUDIO ALARM
            # ---------------------------------------------------------
            if alarm_active:
                if not previous_alarm_active:
                    next_alarm_at = time.monotonic()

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

            previous_alarm_active = alarm_active
            time.sleep(POLL_SECONDS)

    except Exception:
        traceback.print_exc()

    finally:
        release_player(player)
        try:
            if wake_lock.isHeld():
                wake_lock.release()
        except Exception:
            pass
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
