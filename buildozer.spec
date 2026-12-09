[app]
title = TimerMaxdis kv
package.name = timermaxdiskv
package.domain = id.arinex

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,mp3,json
# Tegaskan bahwa file alarm ini harus ikut dalam source aplikasi.
source.include_patterns = notifikasi.mp3
source.exclude_dirs = .git,.github,.buildozer,bin,__pycache__

# Versi kecil agar versionCode Android tidak melebihi batas 2,1 miliar
version = 1.0.0
android.numeric_version = 1

requirements = python3,kivy==2.3.0,pyjnius,android

# Kunci python-for-android ke rilis stabil (Python 3.11) agar compile Kivy tidak error
p4a.branch = v2024.01.22

orientation = portrait
fullscreen = 0

icon.filename = %(source.dir)s/logo-192.png
presplash.filename = %(source.dir)s/logo-192.png

android.permissions = INTERNET,WAKE_LOCK
android.api = 33
android.minapi = 21
android.ndk = 25b
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 1
