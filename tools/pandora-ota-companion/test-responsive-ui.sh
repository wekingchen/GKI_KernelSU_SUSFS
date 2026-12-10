#!/usr/bin/env bash
# Called from the running emulator with tools/pandora-ota-companion as cwd.
set -euo pipefail
preview=app/build/reports/androidTests/preview
# Keep the complete default emulator reports before targeted reruns.
mkdir -p "$preview/default-suite"
cp -a app/build/reports/androidTests/connected "$preview/default-suite/"
cp -a app/build/outputs/androidTest-results/connected "$preview/default-suite/results"
# Physical resolutions match the two device panels. Logical density is a
# deliberately selected stress parameter, not a claim about OEM defaults.
reset_display() {
  adb shell wm size reset
  adb shell wm density reset
  adb shell settings put system font_scale 1.0
}
trap reset_display EXIT
for spec in "xiaomi:1220x2656:480:1.0" "oneplus:1264x2780:560:1.30"; do
  IFS=: read -r profile resolution density font <<< "$spec"
  adb shell wm size "$resolution"
  adb shell wm density "$density"
  adb shell settings put system font_scale "$font"
  adb shell wm size
  adb shell wm density
  adb shell settings get system font_scale
  gradle --no-daemon :app:connectedDebugAndroidTest \
    -Pandroid.testInstrumentationRunnerArguments.class=com.wekingchen.pandoraota.ResponsiveBackupTest \
    -Pandroid.testInstrumentationRunnerArguments.layoutProfile="$profile"
  mkdir -p "$preview/$profile-suite"
  cp -a app/build/reports/androidTests/connected "$preview/$profile-suite/"
  cp -a app/build/outputs/androidTest-results/connected "$preview/$profile-suite/results"
  adb pull /sdcard/Pictures/PandoraOTATests "$preview/$profile-captures"
  test "$(find "$preview/$profile-captures" -name "responsive-$profile-*.png" | wc -l)" -ge 5
done
