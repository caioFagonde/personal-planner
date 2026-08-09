#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ANDROID_DIR="$REPO_ROOT/apps/android"

required=(KEYSTORE_PATH KEYSTORE_PASSWORD KEY_ALIAS KEY_PASSWORD)
for name in "${required[@]}"; do
  if [[ -z "${!name:-}" ]]; then
    printf '[ERROR] %s is required for a signed release build.\n' "$name" >&2
    exit 2
  fi
done

if [[ ! -f "$KEYSTORE_PATH" ]]; then
  printf '[ERROR] Keystore not found: %s\n' "$KEYSTORE_PATH" >&2
  exit 2
fi

cd "$ANDROID_DIR"
./gradlew assembleRelease

APK_PATH="$ANDROID_DIR/app/build/outputs/apk/release/app-release.apk"
[[ -f "$APK_PATH" ]] || { echo "[ERROR] Release APK not found: $APK_PATH" >&2; exit 1; }
printf 'Signed release APK: %s\n' "$APK_PATH"
