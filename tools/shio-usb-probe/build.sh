#!/bin/sh
set -eu
# Set these three paths to the official SDK 35 and Linux Build Tools, and Eclipse ECJ compiler.
: "${ANDROID_JAR:?set ANDROID_JAR}"
: "${BUILD_TOOLS:?set BUILD_TOOLS}"
: "${ECJ_JAR:?set ECJ_JAR}"
BUILD_TOOLS=$(realpath "$BUILD_TOOLS")
ANDROID_JAR=$(realpath "$ANDROID_JAR")
ECJ_JAR=$(realpath "$ECJ_JAR")
cd "$(dirname "$0")"
mkdir -p build/classes build/dex build/tests
java -jar "$ECJ_JAR" -source 1.8 -target 1.8 -proc:none -d build/tests src/shio/usbprobe/Protocol.java test/shio/usbprobe/ProtocolTest.java
java -cp build/tests shio.usbprobe.ProtocolTest
java -jar "$ECJ_JAR" -source 1.8 -target 1.8 -proc:none -classpath "$ANDROID_JAR" -d build/classes src/shio/usbprobe/*.java
"$BUILD_TOOLS/d8" --min-api 23 --lib "$ANDROID_JAR" --output build/dex $(find build/classes -name '*.class' | sort)
"$BUILD_TOOLS/aapt2" link -I "$ANDROID_JAR" --manifest AndroidManifest.xml -o build/manifest.apk
(cd build/dex && zip -q -X ../manifest.apk classes.dex)
"$BUILD_TOOLS/zipalign" -f 4 build/manifest.apk build/unsigned.apk
echo "Unsigned APK: build/unsigned.apk. Sign locally using apksigner."
