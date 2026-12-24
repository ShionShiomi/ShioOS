# M39 — Shio USB Probe (Android host)

This separate diagnostic app isolates the USB transfer failure observed before
the actual boot command. It is not ShioOS and cannot boot or flash a tablet.

## Usage

1. Install the signed private test APK on the **phone**, then close Dioxamine
   and any other client using its USB interface.
2. With the tablet in its known FASTBOOT&RESCUE MODE, connect using the
   current Type-C cable. Open Shio USB Probe and scan. Grant Android's USB
   permission when prompted.
3. Select 512-byte chunks and run the 4 KiB upload. If accepted, try 1 MiB
   and then the 25,710,592-byte upload (same byte count as M38 combined).
   If a transaction fails, reconnect and try a different chunk size.
4. Copy the diagnosis log. A successful result shows final OKAY,
   not just the number of bytes sent. No serial numbers or INFO text are logged.

Only the fixed getvar commands and download command are emitted. All payloads
are generated in RAM as zeroes. There is no image picker, boot/flash/erase/
unlock/slot-change operation, root requirement, storage permission, internet
permission, background service, or automatic transfer on attach. The ordinary
Android USB permission is required. The app rejects other products, fastbootd,
a reported insufficient download limit, malformed DATA response, and partial
command writes. It reports byte offset at failure and stops the transaction.
No guarantee is made for unexpected behavior in proprietary bootloader firmware.

A result proves (or disproves) the transfer route under those observed settings;
it does not prove acceptance or execution of the actual M38 Linux image.

## Build & evidence
- Android platform 35 r02, SHA1 as in Google's repository index:
  0bb560a90a7a2cbd0dd8348224d518b638fe7949.
- Android Build Tools 35.0.1 Linux, SHA1:
  e009a9b188cfeb1d2b4c318ab5cb4f1ddc368861.
- Eclipse ECJ 3.38.0, Java 21 host, min SDK 23, target SDK 35.
- Set ANDROID_JAR, BUILD_TOOLS, ECJ_JAR to the local SDK/compiler and run
  `./build.sh`. It compiles the protocol tests, application, DEX and aligned
  unsigned APK. Sign with an independently managed local signing key.
- 22 mock-transport protocol scenarios passed. The app compiled against the
  official Android SDK. The signed APK verifies v1/v2/v3 + alignment. No real
  Android UI install, USB transfer, or tablet boot has been verified yet.

References:
- https://developer.android.com/develop/connectivity/usb/host
- https://developer.android.com/reference/android/hardware/usb/UsbDeviceConnection
- https://android.googlesource.com/platform/system/core/+/refs/heads/main/fastboot/README.md
