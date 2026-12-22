"""Listen for Weather Station diagnostics over USB, including across resets."""
import argparse
import time

import serial


def monitor(device, seconds=100):
    deadline = time.monotonic() + seconds
    notice = time.monotonic() + 8
    received = False
    while time.monotonic() < deadline:
        if not received and time.monotonic() >= notice:
            print("No WS messages yet. Tap RESET once. Check the port if it changes.", flush=True)
            notice = deadline
        try:
            with serial.Serial(device, 115200, timeout=0.25) as link:
                while time.monotonic() < deadline:
                    if not received and time.monotonic() >= notice:
                        print("No WS messages yet. Tap RESET once.", flush=True)
                        notice = deadline
                    line = link.readline().strip()
                    if line.startswith(b"WS "):
                        print(line.decode("ascii", "replace"), flush=True)
                        received = True
                        if line.startswith(b"WS sleep "):
                            return
        except serial.SerialException as exc:
            if "Permission denied" in str(exc):
                raise SystemExit("Check your serial port permissions.") from exc
            time.sleep(0.25)
    if not received:
        raise SystemExit("No diagnostics received. Check python -m serial.tools.list_ports -v")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device")
    monitor(parser.parse_args().device)
