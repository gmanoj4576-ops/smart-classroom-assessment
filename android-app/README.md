# ClassRecap Daily — Android Studio App

This folder (`android-app/`) is a complete **Android Studio (Kotlin + Material 3)** project for **ClassRecap Daily** so students and teachers can install it as a native Android app while sharing the exact same backend, database, Google Sign-In, and quizzes as the website.

## Features Included
- **Custom Adaptive Logo & Splash Screen** (`CR` Navy/Sky/Emerald emblem across `mdpi`–`xxxhdpi` + adaptive XML vectors).
- **Mobile-Tuned WebView** with `localStorage` & `IndexedDB` persistence, pull-to-refresh, and native Android back-button history navigation.
- **Google Sign-In & File Uploads**: Supports Firebase Google Sign-In popups/redirects and Android file picker for PDF/PPTX/DOCX/Excel uploads.
- **Report & QR Downloads**: Native Android `DownloadManager` support for `.xlsx`, `.pdf`, `.csv`, and QR `.png` files.
- **Offline Fallback & Server URL Switcher**: Connects to `https://smart-classroom-assessment.vercel.app` by default (configurable in `app/build.gradle.kts` or from the offline screen's **Server URL** button).

## How to Open & Build in Android Studio
1. Open **Android Studio** -> **Open** -> select the `android-app` folder inside this repository.
2. Wait for Gradle Sync to finish.
3. (Optional) If your Vercel URL is different from `https://smart-classroom-assessment.vercel.app`, update `DEFAULT_WEB_URL` in `android-app/app/build.gradle.kts` and `android:host` in `android-app/app/src/main/AndroidManifest.xml`.
4. Click **Run ▶** to test on a phone/emulator, or **Build → Build Bundle(s) / APK(s) → Build APK(s)** to generate an `.apk` for your students.
