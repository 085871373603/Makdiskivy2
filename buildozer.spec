[app]
title = TimerMaxdis kv
package.name = timermaxdis kv
package.domain = id.arinex

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,mp3,json
source.exclude_dirs = .git,.github,.buildozer,bin,__pycache__

version = 2026.11.23

requirements = python3,kivy==2.3.0,pyjnius,android

orientation = portrait
fullscreen = 0

# Opsional: hapus tanda # jika logo-192.png sudah ada di folder ini
# icon.filename = %(source.dir)s/logo-192.png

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
