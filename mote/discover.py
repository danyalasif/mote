import logging
import socket
import subprocess
import threading
import time
from ipaddress import ip_address

from mote.config import normalize_mac

logger = logging.getLogger('mote')

HELLO = bytes.fromhex('21310020ffffffffffffffffffffffffffffffffffffffffffffffffffffffff')
MIIO_PORT = 54321


def choose_ip(mac: str, devices: list[tuple[str, str | None]]) -> str | None:
    target = normalize_mac(mac)
    if target is None:
        return None
    for ip, seen in devices:
        if seen and normalize_mac(seen) == target:
            return ip
    return None


def find_ip(mac: str, token: str, timeout: float = 3.0) -> str | None:
    matched = choose_ip(mac, _arp_devices())
    if matched:
        return matched
    devices = _collect(timeout)
    matched = choose_ip(mac, devices)
    if matched:
        return matched
    _probe_subnets()
    matched = choose_ip(mac, _arp_devices())
    if matched:
        return matched
    identified = [(ip, seen or _info_mac(ip, token)) for ip, seen in devices]
    return choose_ip(mac, identified)


def _collect(timeout: float) -> list[tuple[str, str | None]]:
    found: dict[str, str | None] = {}
    lock = threading.Lock()

    def add(ip: str, mac: str | None) -> None:
        with lock:
            current = found.get(ip)
            if current is None:
                found[ip] = mac

    mdns = threading.Thread(target=_browse_mdns, args=(timeout, add), daemon=True)
    mdns.start()
    try:
        _broadcast(timeout, add)
    finally:
        mdns.join(timeout + 1)
    return list(found.items())


def _broadcast(timeout: float, add) -> None:
    sockets = []
    for source, _mask, broadcast in _local_subnets():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(0.2)
        try:
            sock.bind((source, 0))
        except OSError:
            sock.close()
            continue
        sockets.append((sock, broadcast))
    if not sockets:
        return
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            for sock, broadcast in sockets:
                try:
                    sock.sendto(HELLO, (broadcast, MIIO_PORT))
                except OSError as exc:
                    logger.warning('Discovery broadcast failed: %s', exc)
            for sock, _broadcast_ip in sockets:
                try:
                    _data, (ip, _port) = sock.recvfrom(1024)
                except TimeoutError:
                    continue
                except OSError:
                    continue
                add(ip, None)
    finally:
        for sock, _broadcast_ip in sockets:
            sock.close()


def _probe_subnets() -> None:
    sockets = []
    targets = []
    for source, mask, _broadcast_ip in _local_subnets():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.2)
        try:
            sock.bind((source, 0))
        except OSError:
            sock.close()
            continue
        sockets.append(sock)
        network = int(ip_address(source)) & int(ip_address(mask))
        last = int(ip_address(_broadcast_address(source, mask)))
        for host in range(network + 1, last):
            address = str(ip_address(host))
            if address != source:
                targets.append((sock, address))
    try:
        for sock, address in targets:
            try:
                sock.sendto(HELLO, (address, MIIO_PORT))
            except OSError:
                continue
        time.sleep(0.6)
    finally:
        for sock in sockets:
            sock.close()


def _local_subnets() -> list[tuple[str, str, str]]:
    try:
        completed = subprocess.run(['ipconfig'], capture_output=True, text=True, timeout=3, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return []
    subnets = []
    current_ip = None
    for line in completed.stdout.splitlines():
        if 'IPv4 Address' in line and ':' in line:
            current_ip = line.split(':', 1)[1].strip().removesuffix('(Preferred)')
            continue
        if 'Subnet Mask' in line and ':' in line and current_ip:
            mask = line.split(':', 1)[1].strip()
            prefix = bin(int(ip_address(mask))).count('1') if _ip_ok(mask) else 0
            if _ip_ok(current_ip) and not current_ip.startswith('127.') and 24 <= prefix <= 30:
                subnets.append((current_ip, mask, _broadcast_address(current_ip, mask)))
            current_ip = None
    return subnets


def _broadcast_address(ip: str, mask: str) -> str:
    host = int(ip_address(ip))
    bits = int(ip_address(mask))
    return str(ip_address(host | (~bits & 0xFFFFFFFF)))


def _ip_ok(value: str) -> bool:
    try:
        ip_address(value)
    except ValueError:
        return False
    return True


def _browse_mdns(timeout: float, add) -> None:
    try:
        import zeroconf
    except ImportError:
        return
    browser = None
    zc = None

    class _Listener:
        def add_service(self, zc, type_, name):
            info = zc.get_service_info(type_, name, timeout=1000)
            if info is None:
                return
            mac = _property_mac(info.properties)
            for raw in info.addresses or []:
                try:
                    address = ip_address(raw)
                except ValueError:
                    continue
                if address.version != 4:
                    continue
                add(str(address), mac)

        def update_service(self, zc, type_, name):
            return None

        def remove_service(self, zc, type_, name):
            return None

    try:
        zc = zeroconf.Zeroconf()
        browser = zeroconf.ServiceBrowser(zc, '_miio._udp.local.', _Listener())
        time.sleep(timeout)
    except Exception as exc:
        logger.debug('mDNS discovery stopped: %s', exc)
    finally:
        if browser is not None:
            browser.cancel()
        if zc is not None:
            zc.close()


def _property_mac(properties) -> str | None:
    if not properties:
        return None
    for key, value in properties.items():
        name = key.decode('utf-8', 'replace') if isinstance(key, bytes) else str(key)
        if name.lower() != 'mac':
            continue
        text = value.decode('utf-8', 'replace') if isinstance(value, bytes) else str(value)
        return normalize_mac(text)
    return None


def _mac_for_ip(ip: str, token: str) -> str | None:
    seen = _arp_mac(ip)
    if seen:
        return seen
    return _info_mac(ip, token)


def _arp_devices() -> list[tuple[str, str | None]]:
    try:
        completed = subprocess.run(['arp', '-a'], capture_output=True, text=True, timeout=3, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return []
    devices = []
    for line in completed.stdout.splitlines():
        parts = line.split()
        if len(parts) < 2 or not _ip_ok(parts[0]):
            continue
        mac = parts[1] if normalize_mac(parts[1]) else None
        if mac and mac.lower() != 'ff-ff-ff-ff-ff-ff' and mac.lower() != 'ff:ff:ff:ff:ff:ff':
            devices.append((parts[0], mac))
    return devices


def _arp_mac(ip: str) -> str | None:
    for found, mac in _arp_devices():
        if found == ip:
            return mac
    return None


def _info_mac(ip: str, token: str) -> str | None:
    try:
        from miio import Device

        info = Device(ip, token, timeout=2).info()
    except Exception:
        return None
    mac = getattr(info, 'mac_address', None)
    if not isinstance(mac, str):
        return None
    return mac
