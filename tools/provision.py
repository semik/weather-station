"""Set Wi-Fi and LAN display credentials over USB only. No configuration file."""
import argparse
from getpass import getpass
import ipaddress
import re
import time


def payload(address, ssid, password, token, port):
    ip = ipaddress.IPv4Address(address)
    if not any(ip in ipaddress.ip_network(net) for net in
               ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("Use a private LAN IPv4 address")
    if not 1 <= port <= 65535:
        raise ValueError("Invalid port")
    if not 1 <= len(ssid.encode()) <= 32 or len(password.encode()) > 64:
        raise ValueError("Invalid Wi-Fi credentials length")
    if any(c in ssid+password for c in "\r\n\0"):
        raise ValueError("Unsupported Wi-Fi character")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{24,96}", token):
        raise ValueError("Check your display token")
    return f"{ssid}\n{password}\nhttp://{ip}:{port}/frame.bin\n{token}\n".encode()


def wait_for(link, expected, deadline):
    """Keep reading through timeouts, fragmented lines and ESP boot diagnostics."""
    pending = b""
    while time.monotonic() < deadline:
        part = link.readline()
        if not part:
            continue
        pending = (pending + part)[-256:]
        if not pending.endswith(b"\n"):
            continue
        line, pending = pending.strip(), b""
        if line == expected:
            return True
        if line == b"INVALID":
            raise RuntimeError("Board replied INVALID. Reset once and retry with a fresh session.")
        if line == b"READY" and expected == b"SAVED":
            raise RuntimeError("Another setup request reached the board. Close other serial tools and retry.")
        if line == b"STORE_ERROR" or b"nvs_set_blob fail" in line or b"nvs_commit fail" in line:
            raise RuntimeError("Board reported a storage error while saving settings.")
        # Do not log arbitrary serial lines. They may contain private data.
    return False


def provision(link, packet, *, deadline=None):
    if deadline is None:
        deadline = time.monotonic() + 60
    # The firmware treats the next four lines after WEATHER1 as credentials.
    # Never send another probe in response to each boot log line.
    while time.monotonic() < deadline:
        link.write(b"WEATHER1\n")
        if wait_for(link, b"READY", min(deadline, time.monotonic() + 2)):
            break
    else:
        raise TimeoutError("No READY from the board. Check the port and reset once during setup.")

    print("Board replied READY. Sending settings once. Do not reset.")
    try:
        # Keep each write below the native USB packet size, including long tokens.
        for start in range(0, len(packet), 48):
            if start:
                time.sleep(0.04)
            link.write(packet[start:start+48])
        if not wait_for(link, b"SAVED", time.monotonic() + 15):
            raise RuntimeError("No SAVED after 15 seconds. Check the display before retrying.")
    except OSError as exc:
        # A reset after sending could mean the write succeeded. Don't replay secrets.
        raise RuntimeError("USB disconnected after READY. Check the display before retrying.") from exc
    print("Configuration saved. The display will now contact the app.")


def connect(device, packet):
    import serial
    from serial.tools.list_ports import comports

    def identity(info):
        if info.serial_number:
            return info.vid, info.pid, info.serial_number
        return None

    # A reset can remove ttyACM devices. Follow a changed port only if the
    # original USB identity uniquely identifies it.
    target = next((identity(p) for p in comports() if p.device == device), None)
    print("Looking for ESPink. If it doesn't reply within 3 seconds, press RESET once.")
    deadline = time.monotonic() + 60
    last_error = None
    while time.monotonic() < deadline:
        if target:
            matches = [p.device for p in comports() if identity(p) == target]
            if len(matches) != 1:
                time.sleep(0.25)
                continue
            device = matches[0]
        try:
            with serial.Serial(device, 115200, timeout=0.25, write_timeout=3) as link:
                time.sleep(0.25)
                link.reset_input_buffer()
                provision(link, packet, deadline=deadline)
                return
        except TimeoutError:
            raise
        except serial.SerialException as exc:
            last_error = exc
            if "Permission denied" in str(exc):
                raise
            time.sleep(0.25)
    raise RuntimeError(f"No connection on {device}. Check the USB port. {last_error or ''}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", help="ESPink USB serial port")
    parser.add_argument("address", help="Home Assistant LAN IPv4 address")
    parser.add_argument("--port", type=int, default=8099)
    args = parser.parse_args()
    try:
        packet = payload(args.address, input("2.4 GHz Wi-Fi SSID: "),
                         getpass("Wi-Fi password: "), getpass("Display token: "), args.port)
        connect(args.device, packet)
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"Setup stopped: {exc}\n")


if __name__ == "__main__":
    main()
