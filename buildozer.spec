[app]
title = NDEF Reader
package.name = ndefreader
package.domain = org.example
source.dir = .
source.include_exts = py
version = 1.0
requirements = python3,kivy==2.3.0,pyjnius,matplotlib,numpy
orientation = portrait

android.api = 34
android.minapi = 26
android.archs = arm64-v8a
android.build_tools_version = 34.0.0

android.allow_backup = True

# Разрешения и feature для NFC — добавляются в AndroidManifest.xml
android.manifest.additions =
    <uses-permission android:name="android.permission.NFC"/>
    <uses-feature android:name="android.hardware.nfc" android:required="true"/>

# Логи при сборке/отладке
log_level = 2
warn_on_root = 1

[buildozer]
log_level = 2
