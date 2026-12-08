# Releasing the app

## Android (Google Play)

1. **Labs first.** Every lab server runs the `lerm_mobile` the new app expects, and `python3 server/contract_check.py --lab <Lab>` passes against it. On a lab with an older module the app falls back to basic features (no Add Sample, Allotment, Documents or reports).
2. **Version.** Raise `"version"` in `app.json` (the name users see, e.g. `1.0.3`). Leave the build number alone: EAS keeps it (`appVersionSource: remote`, `autoIncrement`) and raises it on each production build.
3. **`android/` in step.** `android/` is committed, and EAS builds from it, not from `app.json`. After changing `app.json` or `package.json`, run `npx expo prebuild --platform android --no-install` and commit `android/` too. The pre-commit hook runs `npm run check:native` for this.
4. **Build** from `main`, pushed (the `esehat-meditech-ltd` Expo account):
   ```sh
   npx eas build -p android --profile production
   ```
   EAS signs the `.aab` with the Play key it stores; the key is not on this machine.
5. **Upload** the `.aab` from the build's expo.dev page in Play Console: a new release on Internal testing first, then promote to Production.

## Test APKs

`cd android && ./gradlew assembleRelease` (JDK 17, `ANDROID_HOME`) gives `android/app/build/outputs/apk/release/app-release.apk`. It is signed with `android/app/debug.keystore`, so it installs only where the Play version has been uninstalled, and never goes to Play.
