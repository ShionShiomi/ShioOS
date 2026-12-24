# M41 first physical boot diagnostic

The owner reported flashing M41 followed by a black screen, with bootloader Fastboot still reachable. No operating-system boot or display result has been confirmed.

This is a replacement **diagnostic-only** init_boot image, bound to the exact M41 boot image and root image. It does not try to start NixOS or alter any persistent filesystem. It checks the command line, discovers the exact userdata GPT partition, reads the expected ext4 UUID and magic, mounts it read-only with noload, and checks the two exact system-generation and AI files. Failure stages and final status are printed to the kernel log/console, and a single USB CDC ACM function attempts to expose the status in its USB product string and an output-only status report. No shell, USB network service or persistent logging is provided. The device may not initialize UDC or display; absence of enumeration is not proof of a kernel failure.

Build on a host with Python 3 and liblz4:
`python3 pack.py /path/to/verified-M41/init_boot.img init output.img`

The input init_boot is verified against its already published SHA-256. The existing ARM64 BusyBox and all other CPIO entries are preserved. The new image is independently unpacked and compared to expected entries, verified deterministic by two builds, and the script's syntax and required applets were checked using the actual ARM64 BusyBox in user-mode. No new full-system or physical boot test was performed. The binary is privately distributed as directed; the underlying BusyBox corresponding source and notices are provided with the original M41 release. No privileged access to an actual device is performed by the build script.

Do not mix with M43 or flash to any other partition. Return the original M41 init_boot to resume the experimental system. Keep the matching stock boot-related and userdata backups elsewhere.
