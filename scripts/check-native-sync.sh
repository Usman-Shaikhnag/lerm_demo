#!/bin/sh
# EAS builds from the committed android/ folder, not from app.json. Regenerate android/ from
# app.json and package.json, and fail if that changes anything not yet staged for commit.
cd "$(git rev-parse --show-toplevel)" || exit 1
if ! CI=1 npx expo prebuild --platform android --no-install >/dev/null 2>&1; then
    echo "check-native-sync: expo prebuild failed; run it yourself to see why:"
    echo "    npx expo prebuild --platform android --no-install"
    exit 1
fi
if ! git diff --quiet -- android; then
    echo "check-native-sync: android/ is out of step with app.json / package.json."
    echo "expo prebuild has just updated these files; review them, stage them and commit again:"
    git diff --stat -- android
    exit 1
fi
