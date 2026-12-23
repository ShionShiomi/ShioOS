"""M8 positive control: a two-color kernel VT on the same generic virtio scanout.

No Denial or Flutter is launched in this route. Only the disposable test VM's
already-active graphical console is painted, not the shipped stage-2 image.
"""
import fcntl
import hashlib
import os
from pathlib import Path
import re
import struct
import termios
import time

_EPOCHS = ("red", "blue")
_HEADER = re.compile(rb"^P6[ \t\r\n]+([0-9]{1,4})[ \t]+([0-9]{1,4})[ \t\r\n]+255(?:\r\n|\n)")
_MARKER = re.compile(r"(?:^|\s)M8_CONTROL=(red|blue) mode=([0-9]{1,4})x([0-9]{1,4})$", re.MULTILINE)


def ppm_pixels(frame, mode):
    found = _HEADER.match(frame)
    if not found or len(frame) > 52 * 1024 * 1024:
        raise ValueError("invalid QEMU P6 for M8 control")
    actual = tuple(map(int, found.groups()))
    pixels = memoryview(frame)[found.end():]
    if actual != mode or any(n < 128 or n > 4096 for n in actual) or len(pixels) != 3 * actual[0] * actual[1]:
        raise ValueError("control pixels and guest mode disagree")
    return pixels


def check_color(frame, mode, color):
    if color not in _EPOCHS:
        raise ValueError("unknown control epoch")
    pixels = ppm_pixels(frame, mode)
    yes = 0
    indices = range(0, len(pixels), 21)
    for i in indices:
        r, g, b = pixels[i:i + 3]
        target, other = (r, b) if color == "red" else (b, r)
        yes += target >= 96 and target >= max(g, other) + 64
    return {"color": color, "mode": list(mode), "expected_pct": round(100 * yes / len(indices), 3),
            "matched": 100 * yes >= 93 * len(indices),
            "capture_sha256": hashlib.sha256(frame).hexdigest()}


def markers(serial):
    rows = [(key, (int(x), int(y))) for key, x, y in _MARKER.findall(serial.replace("\r", ""))]
    if tuple(key for key, _ in rows) != _EPOCHS[:len(rows)] or len({s for _, s in rows}) > 1:
        raise ValueError("duplicate, out-of-order, or mismatched control marker")
    return rows


def collect(read_serial, monitor, work, proc, deadline):
    observations = []
    for i, color in enumerate(_EPOCHS):
        while time.monotonic() < deadline and proc.poll() is None:
            if len(markers(read_serial())) > i:
                break
            time.sleep(.25)
        else:
            raise ValueError(f"guest did not reach {color} scanout control")
        last = None
        for n in range(5):
            rows = markers(read_serial())
            if not rows or rows[-1][0] != color or proc.poll() is not None:
                raise ValueError(f"guest advanced before {color} control was captured")
            frame = work / f"control-{color}-{n}.ppm"
            monitor.dump(frame)
            last = check_color(frame.read_bytes(), rows[-1][1], color)
            if last["matched"]:
                observations.append(last)
                break
            time.sleep(.7)
        else:
            raise ValueError(f"{color} control did not match guest pattern: {last}")
    if observations[0]["capture_sha256"] == observations[1]["capture_sha256"]:
        raise ValueError("distinct color epochs reused the same capture")
    return observations


def control_sequence(rows, cols, color):
    if color not in _EPOCHS or not 8 <= rows <= 132 or not 20 <= cols <= 246:
        raise ValueError("unexpected test VT dimensions or color")
    background = b"41" if color == "red" else b"44"
    # Write each (rows x cols-1) region without line wrap or scrolling.
    row_fill = b" " * (cols - 1)
    return (b"\x1b[?25l\x1b[0;" + background + b"m\x1b[2J" +
            b"".join(f"\x1b[{y};1H".encode("ascii") + row_fill for y in range(1, rows + 1)))


def paint_guest():
    base = Path("/sys/class/graphics/fb0")
    if (base / "name").read_text().strip() != "virtio_gpudrmfb":
        raise ValueError("the standard virtual DRM framebuffer is not on this VT")
    mode = (base / "virtual_size").read_text().strip()
    if not re.fullmatch(r"[0-9]{3,4},[0-9]{3,4}", mode):
        raise ValueError("unknown virtual framebuffer dimensions")
    width, height = map(int, mode.split(","))
    fd = os.open("/dev/tty1", os.O_WRONLY | os.O_CLOEXEC | os.O_NOCTTY)
    try:
        rows, cols, _, _ = struct.unpack("HHHH", fcntl.ioctl(fd, termios.TIOCGWINSZ, bytes(8)))
        for color in _EPOCHS:
            buf = control_sequence(rows, cols, color)
            while buf:
                n = os.write(fd, buf)
                if n <= 0:
                    raise OSError("no progress painting the test console")
                buf = buf[n:]
            print(f"M8_CONTROL={color} mode={width}x{height}", flush=True)
            time.sleep(13)
    finally:
        os.write(fd, b"\x1b[0m\x1b[2J\x1b[H\x1b[?25h")
        os.close(fd)


if __name__ == "__main__":
    paint_guest()
