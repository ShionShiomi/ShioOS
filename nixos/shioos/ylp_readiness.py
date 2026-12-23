"""One bounded read-only snapshot of a selected YLP-W00 sysfs interface.

The production command accepts only a kind. Fake sysfs roots are a private
Python testing API, never a CLI option. Observations are not hardware tests.
"""
import json
import os
from pathlib import Path
import re
import stat
import sys

KINDS = ("touch", "sensors", "usb")
SCOPE = "ylp-w00-fixed-sysfs"
LIMIT = 128
TOUCH_NODE = "firmware/devicetree/base/soc@0/geniqup@ac0000/spi@a88000/touchscreen@0"
TOUCH_DRIVER = "bus/spi/drivers/ylp-t174-input"
TOUCH_NAME = "Honor YLP-W00 T174 Touchscreen"
SENSOR_FW_NAME = "qcom/kaanapali/ylp/adsp.mdt"  # compares a string, never opens firmware
CHANNEL_NODE = "firmware/devicetree/base/soc@0/remoteproc@6800000/glink-edge/fastrpc"
CHANNEL_NAME = "fastrpcglink-apps-dsp"
SENSOR_DRIVER = "bus/platform/drivers/qcom,fastrpc-cb"
BANKS = frozenset(f"{CHANNEL_NODE}/compute-cb@{i}" for i in range(3, 8))
USB_DEVICE = "class/udc/a600000.usb"
USB_STATES = frozenset(("not attached", "attached", "powered", "reconnecting",
                        "unauthenticated", "default", "addressed", "configured",
                        "suspended"))


class Unavailable(RuntimeError):
    pass


def result(kind, observation, **facts):
    return {"scope": SCOPE, "kind": kind, "observation": observation,
            "proves_end_to_end": False, **facts}


def contained(path, boundary):
    try:
        current = path.resolve(strict=True)
    except FileNotFoundError:
        return None
    try:
        current.relative_to(boundary)
    except ValueError as exc:
        raise Unavailable("non-sysfs target") from exc
    return current


def entries(path, root, pattern=None):
    current = contained(path, root)
    if current is None:
        return []
    out = []
    with os.scandir(current) as directory:
        for i, entry in enumerate(directory):
            if i == LIMIT:
                raise Unavailable("scan limit")
            if pattern is None or re.fullmatch(pattern, entry.name):
                out.append(current / entry.name)
    return out


def device(path, root):
    return contained(path, root / "devices")


def fixed_text(parent, basename, root, cap=256):
    # Never follow an attribute symlink, accept sockets/FIFOs or read outside sysfs.
    parent = device(parent, root)
    if parent is None:
        raise Unavailable("device vanished")
    try:
        fd = os.open(parent / basename, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
    except FileNotFoundError as exc:
        raise Unavailable("attribute vanished") from exc
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Unavailable("not a sysfs attribute")
        raw = os.read(fd, cap + 1)
    finally:
        os.close(fd)
    if not raw or len(raw) > cap:
        raise Unavailable("empty or oversized attribute")
    return raw.decode("ascii", errors="strict").strip()


def links_to(path, root, expected):
    if not path.is_symlink():
        return False
    return contained(path, root) == root / expected


def touch(root):
    kind = "touch"
    matching = []
    for p in entries(root / "bus/spi/devices", root, r"spi[0-9]{1,6}\.0"):
        spi = device(p, root)
        if spi is not None and links_to(spi / "of_node", root, TOUCH_NODE):
            matching.append(spi)
    if not matching:
        return result(kind, "not-observed")
    if len(matching) != 1:
        return result(kind, "ambiguous")
    spi = matching[0]
    if not links_to(spi / "driver", root, TOUCH_DRIVER):
        return result(kind, "device-observed", driver_bound=False)
    registered = sum(fixed_text(p, "name", root) == TOUCH_NAME
                     for p in entries(spi / "input", root, r"input[0-9]{1,6}"))
    if registered > 1:
        return result(kind, "ambiguous")
    # No rearm_status poll, event device read, or inferred touch delivery.
    return result(kind, "input-registered-observed" if registered else "driver-bound-observed",
                  touch_stream_checked=False)


def sensors(root):
    kind = "sensors"
    processors = [
        rp for entry in entries(root / "class/remoteproc", root, r"remoteproc[0-9]{1,6}")
        if (rp := device(entry, root)) is not None
        and fixed_text(rp, "firmware", root) == SENSOR_FW_NAME
    ]
    if not processors:
        return result(kind, "not-observed")
    if len(processors) != 1:
        return result(kind, "ambiguous")
    rp, = processors
    state = fixed_text(rp, "state", root)
    if state not in {"running", "offline", "suspended", "crashed", "attached", "detached"}:
        return result(kind, "unavailable")
    if state != "running":
        return result(kind, "processor-observed-not-running")
    channels = []
    for entry in entries(root / "bus/rpmsg/devices", root):
        ch = device(entry, root)
        if ch is not None and links_to(ch / "of_node", root, CHANNEL_NODE):
            if fixed_text(ch, "name", root) == CHANNEL_NAME:
                channels.append(ch)
    if not channels:
        return result(kind, "processor-running-observed")
    if len(channels) != 1:
        return result(kind, "ambiguous")
    ch, = channels
    banks = set()
    for entry in entries(ch, root):
        # The upstream compares the actual platform driver and the bank's DT node.
        if not links_to(entry / "driver", root, SENSOR_DRIVER):
            continue
        node = contained(entry / "of_node", root)
        if node is not None and str(node.relative_to(root)) in BANKS:
            banks.add(node)
    # Never call upstream insert/secure callbacks, wait for events or read samples.
    return result(kind, "compute-bank-observed" if banks else "channel-observed",
                  bound_compute_banks=len(banks), secure_channel_checked=False)


def usb(root):
    kind = "usb"
    udc = device(root / USB_DEVICE, root)
    if udc is None:
        return result(kind, "not-observed")
    state = fixed_text(udc, "state", root, cap=64)
    if state not in USB_STATES:
        return result(kind, "unavailable")
    # Just the UDC's cached state, not telemetry/GLINK, NCM, or /run markers.
    return result(kind, "gadget-configured-observed" if state == "configured" else "gadget-state-observed",
                  controller_state=state, host_network_checked=False)


def snapshot(kind, root=Path("/sys")):
    if kind not in KINDS:
        raise ValueError("unknown readiness scope")
    try:
        root = root.resolve(strict=True)
        return {"touch": touch, "sensors": sensors, "usb": usb}[kind](root)
    except (OSError, UnicodeError, RuntimeError):
        return result(kind, "unavailable")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in KINDS:
        sys.exit(2)
    print(json.dumps(snapshot(sys.argv[1]), ensure_ascii=True, allow_nan=False,
                     separators=(",", ":")))
