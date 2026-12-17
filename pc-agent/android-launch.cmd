@echo off
rem Real Android 16 (Google Play x86_64 image, API 36) in the official
rem emulator — replaces BlueStacks as the modern-Android card (Dec 16, 2026).
rem SDK + AVD live on Y: because C: is nearly full.
set ANDROID_HOME=Y:\Android\Sdk
set ANDROID_SDK_ROOT=Y:\Android\Sdk
set ANDROID_AVD_HOME=Y:\Android\avd
start "" "Y:\Android\Sdk\emulator\emulator.exe" -avd AndrewAndroid -gpu swiftshader_indirect -crash-report-mode disabled
