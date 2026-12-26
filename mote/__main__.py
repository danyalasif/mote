import sys

if sys.version_info < (3, 11):
    print('Mote needs Python 3.11 or newer.', file=sys.stderr)
    raise SystemExit(1)

import logging
import sqlite3
import threading
from pathlib import Path

from mote.config import ConfigError, format_mac, load_config
from mote.db import Database
from mote.discover import find_ip
from mote.poller import Poller
from mote.purifier import MissingLibrary, Purifier
from mote.server import local_ip, make_server

logger = logging.getLogger('mote')


def main() -> int:
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s', datefmt='%H:%M:%S')
    logging.getLogger('miio').setLevel(logging.WARNING)
    try:
        config = load_config()
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 1

    db = Database(Path.cwd() / 'mote.db')
    try:
        db.migrate()
    except sqlite3.Error as exc:
        print(f'Could not open {db.path}: {exc}', file=sys.stderr)
        return 1

    ip, locate = _resolve(config)
    if ip is None:
        return 1
    try:
        purifier = Purifier(ip, config.token)
    except MissingLibrary as exc:
        print(exc, file=sys.stderr)
        return 1

    poller = Poller(config.poll_seconds, db, purifier, locate)
    thread = threading.Thread(target=poller.run, name='mote-poll', daemon=True)
    thread.start()
    try:
        server = make_server('0.0.0.0', config.port, db, config.poll_seconds, purifier)
    except OSError as exc:
        poller.stop()
        print(f'Could not listen on port {config.port}: {exc}', file=sys.stderr)
        return 1

    print(f'Reading {ip} every {config.poll_seconds} seconds.')
    print(f'History: {db.path}')
    print(f'Open http://127.0.0.1:{config.port}')
    lan = local_ip()
    if lan and not lan.startswith('127.'):
        print(f'On this Wi-Fi: http://{lan}:{config.port}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nStopping.')
    finally:
        poller.stop()
        server.server_close()
    return 0


def _resolve(config):
    if config.mac is None:
        return config.ip, None
    label = format_mac(config.mac)
    print(f'Looking for {label} on the local network.')
    found = find_ip(config.mac, config.token)
    if found:
        print(f'Found the purifier at {found}.')
        return found, lambda: find_ip(config.mac, config.token, timeout=2)
    if config.ip:
        print(f'Could not find {label}. Using {config.ip}.')
        return config.ip, lambda: find_ip(config.mac, config.token, timeout=2)
    print(f'Could not find {label} on the local network.', file=sys.stderr)
    return None, None


if __name__ == '__main__':
    raise SystemExit(main())
