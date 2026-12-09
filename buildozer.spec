[app]
title = TimerMaxdis kv
package.name = timermaxdiskv
package.domain = id.arinex

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,mp3,json
source.include_patterns = notifikasi.mp3,services/timer_service.py
source.exclude_dirs = .git,.github,.buildozer,bin,__pycache__

# Pertahankan versi aplikasi yang sudah digunakan
version = 1.0.0
android.numeric_version = 2

requirements = python3,kivy==2.3.0,pyjnius,android

# Pertahankan rilis python-for-android yang sudah dipilih
p4a.branch = v2024.01.21

# WAJIB: daftarkan service agar class ServiceTimerbackground dibuat ke APK
services = timerbackground:services/timer_service.py:foreground:sticky

orientation = portrait
fullscreen = 0

icon.filename = %(source.dir)s/logo-192.png
presplash.filename = %(source.dir)s/logo-192.png

# Izin Foreground Service, Wake Lock, dan permission notifikasi Android 13+
android.permissions = INTERNET,WAKE_LOCK,FOREGROUND_SERVICE,POST_NOTIFICATIONS
android.api = 33
android.minapi = 21
android.ndk = 25b
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 1
