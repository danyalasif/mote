import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mote.config import ConfigError, load_config
from mote.discover import choose_ip
from mote.db import READING_COLUMNS, Database
from mote.page import (
    ago,
    build_page,
    chart_svg,
    hourly_averages,
    pm25_band,
    split_segments,
)
from mote.poller import Poller
from mote.purifier import (
    HEARTBEAT_WARNING,
    Purifier,
    fetch_properties,
    level_in_range,
)
from mote.server import make_server


TOKEN = '0123456789abcdef0123456789abcdef'


class FakeDevice:
    def __init__(self, values=None, fail=False, heartbeat=None):
        self.values = {} if values is None else values
        self.fail = fail
        self.heartbeat = heartbeat
        self.calls = []
        self.writes = []

    def get_properties(self, properties, *, property_getter='get_properties', max_properties=None):
        if property_getter != 'get_properties':
            raise AssertionError(property_getter)
        self.calls.append([(prop['did'], prop['siid'], prop['piid']) for prop in properties])
        if self.fail:
            raise TimeoutError('no reply')
        out = []
        for prop in properties:
            key = (prop['siid'], prop['piid'])
            value = self.values.get(key, ('code', -4001))
            if isinstance(value, tuple) and value and value[0] == 'code':
                out.append({'did': prop['did'], 'siid': prop['siid'], 'piid': prop['piid'], 'code': value[1]})
            else:
                out.append({'did': prop['did'], 'siid': prop['siid'], 'piid': prop['piid'], 'code': 0, 'value': value})
        return out

    def set_property_by(self, siid, piid, value, *, value_type=None, name=None):
        self.writes.append((siid, piid, value))
        if isinstance(self.heartbeat, Exception):
            raise self.heartbeat
        code = 0 if self.heartbeat is None else self.heartbeat
        return [{'did': name, 'siid': siid, 'piid': piid, 'code': code}]


def sample_values(**overrides):
    values = {
        (2, 1): True,
        (2, 2): 0,
        (2, 4): 0,
        (3, 1): 41,
        (3, 4): 18,
        (3, 7): 22.5,
        (4, 1): 80,
        (4, 3): 12,
        (4, 4): 200,
        (6, 1): False,
        (8, 1): True,
        (9, 1): 640,
        (9, 11): 8,
        (9, 5): 3,
        (13, 2): 1,
    }
    values.update(overrides)
    return values


def requested(calls):
    pairs = []
    for call in calls:
        for _did, siid, piid in call:
            pairs.append((siid, piid))
    return pairs


class ConfigTests(unittest.TestCase):
    def test_missing_config_names_what_to_set(self):
        with self.assertRaises(ConfigError) as caught:
            load_config(path=Path('missing-config.toml'), environ={})
        message = str(caught.exception)
        self.assertIn('config.toml', message)
        self.assertIn('MOTE_IP', message)
        self.assertIn('MOTE_TOKEN', message)

    def test_env_overrides_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'config.toml'
            path.write_text(
                'ip = "10.0.0.2"\ntoken = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"\npoll_seconds = 15\nport = 9000\n',
                encoding='utf-8',
            )
            config = load_config(
                path=path,
                environ={'MOTE_IP': '10.0.0.9', 'MOTE_TOKEN': TOKEN, 'MOTE_PORT': '8123'},
            )
        self.assertEqual(config.ip, '10.0.0.9')
        self.assertEqual(config.token, TOKEN)
        self.assertEqual(config.poll_seconds, 15)
        self.assertEqual(config.port, 8123)

    def test_token_must_be_hex(self):
        with self.assertRaises(ConfigError):
            load_config(path=Path('missing-config.toml'), environ={'MOTE_IP': '10.0.0.2', 'MOTE_TOKEN': 'zzzz'})

    def test_defaults(self):
        config = load_config(path=Path('missing-config.toml'), environ={'MOTE_IP': '10.0.0.2', 'MOTE_TOKEN': TOKEN.upper()})
        self.assertEqual(config.poll_seconds, 60)
        self.assertEqual(config.port, 8080)
        self.assertEqual(config.token, TOKEN.upper())
        self.assertIsNone(config.mac)

    def test_mac_can_replace_ip(self):
        config = load_config(
            path=Path('missing-config.toml'),
            environ={'MOTE_MAC': '12-34-56-78-9A-BC', 'MOTE_TOKEN': TOKEN},
        )
        self.assertIsNone(config.ip)
        self.assertEqual(config.mac, '123456789abc')
        same = load_config(
            path=Path('missing-config.toml'),
            environ={'MOTE_MAC': '12:34:56:78:9a:bc', 'MOTE_TOKEN': TOKEN},
        )
        self.assertEqual(same.mac, config.mac)
        with self.assertRaises(ConfigError):
            load_config(path=Path('missing-config.toml'), environ={'MOTE_MAC': 'nope', 'MOTE_TOKEN': TOKEN})

    def test_choose_ip_matches_mac(self):
        devices = [('192.168.1.20', 'aa:bb:cc:dd:ee:ff'), ('192.168.1.4', '12-34-56-78-9A-BC')]
        self.assertEqual(choose_ip('123456789abc', devices), '192.168.1.4')
        self.assertIsNone(choose_ip('123456789abc', [('192.168.1.4', None)]))


class BandTests(unittest.TestCase):
    def test_manual_boundaries(self):
        self.assertEqual(pm25_band(0), ('Excellent', '#3DDC97'))
        self.assertEqual(pm25_band(20), ('Excellent', '#3DDC97'))
        self.assertEqual(pm25_band(21), ('Good', '#F2D43D'))
        self.assertEqual(pm25_band(35), ('Good', '#F2D43D'))
        self.assertEqual(pm25_band(36), ('Moderate', '#F59342'))
        self.assertEqual(pm25_band(55), ('Moderate', '#F59342'))
        self.assertEqual(pm25_band(56), ('Poor', '#EF5350'))
        self.assertEqual(pm25_band(600), ('Poor', '#EF5350'))


class ChartTests(unittest.TestCase):
    def test_hourly_average_and_gaps(self):
        points = [(0, 10.0), (60, 30.0), (3600, 5.0), (3600 * 5, 9.0)]
        self.assertEqual(hourly_averages(points, 0), [(0, 20.0), (3600, 5.0), (3600 * 5, 9.0)])
        groups = split_segments(points, 5400)
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[1], [(3600 * 5, 9.0)])
        svg = chart_svg([(0, 10.0), (10_000, 40.0)], '#EF5350', 'pm25', 'PM2.5')
        self.assertEqual(svg.count('<polyline'), 1)

    def test_ago(self):
        self.assertEqual(ago(3), 'just now')
        self.assertEqual(ago(45), '45 seconds ago')
        self.assertEqual(ago(60), '1 minute ago')
        self.assertEqual(ago(121), '2 minutes ago')
        self.assertEqual(ago(3600), '1 hour ago')
        self.assertEqual(ago(86400), '1 day ago')


class StoreTests(unittest.TestCase):
    def test_history_survives_reopen_and_nulls(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'mote.db'
            db = Database(path)
            db.migrate()
            db.insert_reading({'ts': 100, 'pm25': 12, 'humidity': None, 'motor_rpm': 400})
            db.insert_reading({'ts': 200, 'pm25': 30, 'motor_rpm': 400})
            again = Database(path)
            again.migrate()
            latest = again.latest()
            self.assertEqual(latest['ts'], 200)
            self.assertEqual(latest['pm25'], 30)
            self.assertIsNone(latest['humidity'])
            self.assertFalse(again.motor_rpm_varies())
            again.insert_reading({'ts': 300, 'pm25': 8, 'motor_rpm': 900})
            self.assertTrue(again.motor_rpm_varies())
            self.assertEqual(again.pm25_since(150), [(200, 30.0), (300, 8.0)])
            self.assertEqual(again.series_since('pm25', 150), again.pm25_since(150))
            self.assertEqual(again.series_since('motor_rpm', 0), [(100, 400.0), (200, 400.0), (300, 900.0)])
            with self.assertRaises(ValueError):
                again.series_since('token', 0)
        self.assertNotIn('beep', READING_COLUMNS)
        self.assertNotIn('aqi_heartbeat', READING_COLUMNS)
        self.assertIn('filter_used_days', READING_COLUMNS)


class PurifierTests(unittest.TestCase):
    def test_partial_read_keeps_values_and_locks_spec_piid(self):
        values = sample_values()
        values[(3, 4)] = ('code', -1)
        device = FakeDevice(values)
        purifier = Purifier('10.0.0.2', TOKEN, device=device)
        reading = purifier.read()
        self.assertIsNone(reading['pm25'])
        self.assertEqual(reading['humidity'], 41)
        self.assertEqual(reading['temperature'], 22.5)
        self.assertEqual(reading['power'], 1)
        self.assertEqual(reading['favorite_level'], 8)
        self.assertEqual(purifier.favorite_piid, 11)
        self.assertNotIn('beep', reading)
        first = requested(device.calls)
        self.assertIn((9, 11), first)
        self.assertIn((9, 5), first)
        device.calls.clear()
        purifier.read()
        pairs = requested(device.calls)
        self.assertIn((9, 11), pairs)
        self.assertNotIn((9, 5), pairs)
        self.assertNotIn('get_prop', str(device.calls))

    def test_library_piid_is_kept_when_spec_piid_is_empty(self):
        values = sample_values()
        values[(9, 11)] = ('code', -4001)
        values[(9, 5)] = 4
        device = FakeDevice(values)
        purifier = Purifier('10.0.0.2', TOKEN, device=device)
        reading = purifier.read()
        self.assertEqual(reading['favorite_level'], 4)
        self.assertEqual(purifier.favorite_piid, 5)
        device.calls.clear()
        purifier.read()
        pairs = requested(device.calls)
        self.assertIn((9, 5), pairs)
        self.assertNotIn((9, 11), pairs)

    def test_failed_read_and_partial_chunk(self):
        purifier = Purifier('10.0.0.2', TOKEN, device=FakeDevice(fail=True))
        self.assertIsNone(purifier.read())

        class Flaky:
            def __init__(self):
                self.n = 0

            def get_properties(self, properties, *, property_getter='get_properties', max_properties=None):
                self.n += 1
                if self.n == 2:
                    raise TimeoutError('timed out')
                return [{'did': prop['did'], 'code': 0, 'value': 1} for prop in properties]

        items = fetch_properties(Flaky(), [{'did': f'p{i}', 'siid': 1, 'piid': i} for i in range(12)])
        self.assertEqual(len(items), 10)

        class Dead:
            def get_properties(self, properties, *, property_getter='get_properties', max_properties=None):
                raise TimeoutError('no reply')

        with self.assertRaises(TimeoutError):
            fetch_properties(Dead(), [{'did': 'pm25', 'siid': 3, 'piid': 4}])

    def test_level_rejects_bool_and_out_of_range(self):
        self.assertIsNone(level_in_range(True))
        self.assertIsNone(level_in_range(15))
        self.assertEqual(level_in_range(0), 0)
        self.assertEqual(level_in_range(14), 14)


class PollerTests(unittest.TestCase):
    def test_failure_inserts_nothing_and_heartbeat_is_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / 'mote.db')
            db.migrate()
            dead = FakeDevice(fail=True, heartbeat=TimeoutError('no route'))
            purifier = Purifier('10.0.0.2', TOKEN, device=dead)
            poller = Poller(60, db, purifier)
            poller.poll_once()
            poller.poll_once()
            self.assertIsNone(db.latest())
            self.assertEqual(dead.writes, [(11, 4, 300)])
            self.assertEqual(purifier.heartbeat_warning, HEARTBEAT_WARNING)

            live = FakeDevice(sample_values(), heartbeat=1)
            purifier.device = live
            purifier._heartbeat_sent = False
            purifier.heartbeat_warning = None
            poller.poll_once()
            self.assertEqual(live.writes, [(11, 4, 300)])
            self.assertEqual(purifier.heartbeat_warning, HEARTBEAT_WARNING)
            self.assertEqual(db.latest()['pm25'], 18)
            poller.poll_once()
            self.assertEqual(len(live.writes), 1)

    def test_run_keeps_going_after_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / 'mote.db')
            db.migrate()
            device = FakeDevice(fail=True, heartbeat=TimeoutError('down'))
            poller = Poller(1, db, Purifier('10.0.0.2', TOKEN, device=device))
            thread = threading.Thread(target=poller.run, daemon=True)
            thread.start()
            thread.join(0.2)
            poller.stop()
            thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertIsNone(db.latest())


class PageTests(unittest.TestCase):
    def test_page_shows_reading_colors_and_hides_frozen_rpm(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / 'mote.db')
            db.migrate()
            now = 1_700_000_000
            db.insert_reading(
                {
                    'ts': now - 30,
                    'pm25': 12,
                    'humidity': 42,
                    'temperature': 23.44,
                    'filter_life': 86,
                    'filter_days_left': 214,
                    'filter_used_days': 20,
                    'power': 1,
                    'mode': 2,
                    'fault': 0,
                    'favorite_level': 8,
                    'brightness': 1,
                    'motor_rpm': 700,
                }
            )
            db.insert_reading(
                {
                    'ts': now - 90,
                    'pm25': 40,
                    'motor_rpm': 700,
                }
            )
            html = build_page(db, now=now, poll_seconds=60, heartbeat_warning='<script>', offset=0)
            self.assertIn('#3DDC97', html)
            self.assertIn('Excellent', html)
            self.assertIn('--band: #3DDC97', html)
            self.assertIn('42%', html)
            self.assertIn('23.4 °C', html)
            self.assertIn('Favorite · 8', html)
            self.assertIn('>On<', html)
            self.assertIn('86%', html)
            self.assertIn('214 days', html)
            self.assertIn('>None<', html)
            readings = html.split('aria-label="Readings">', 1)[1].split('</section>', 1)[0]
            self.assertNotIn('rpm', readings)
            self.assertNotIn('Motor', readings)
            self.assertIn('data-tab="temperature"', html)
            self.assertIn('data-tab="humidity"', html)
            self.assertIn('data-tab="motor_rpm"', html)
            self.assertIn('data-unit="°C"', html)
            self.assertIn('data-unit="%"', html)
            self.assertIn('23.44', html)
            self.assertIn('content="30"', html)
            self.assertNotIn('unreachable', html)
            warning = html.split('class="banner warn">', 1)[1].split('</p>', 1)[0]
            self.assertEqual(warning, '&lt;script&gt;')
            self.assertIn('<svg', html)
            self.assertIn('hourly average', html)

            db.insert_reading({'ts': now - 10, 'pm25': 80, 'motor_rpm': 1200, 'power': 0, 'mode': 1, 'fault': 2, 'humidity': 10})
            stale = build_page(db, now=now - 10 + 121, poll_seconds=60, offset=0)
            self.assertIn('The purifier is unreachable.', stale)
            self.assertIn('2 minutes ago', stale)
            self.assertIn('--band: #EF5350', stale)
            self.assertIn('Poor', stale)
            self.assertIn('1200 rpm', stale)
            self.assertIn('Motor stopped', stale)
            self.assertIn('>Off<', stale)
            self.assertIn('Sleep', stale)

            empty = Database(Path(tmp) / 'empty.db')
            empty.migrate()
            waiting = build_page(empty, now=now, poll_seconds=60, offset=0)
            self.assertIn('Waiting for the first reading', waiting)
            self.assertNotIn('unreachable', waiting)

    def test_other_bands_on_the_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / 'mote.db')
            db.migrate()
            now = 1_700_000_000
            for value, color, name in ((21, '#F2D43D', 'Good'), (36, '#F59342', 'Moderate'), (56, '#EF5350', 'Poor')):
                db.insert_reading({'ts': now, 'pm25': value})
                html = build_page(db, now=now, poll_seconds=60, offset=0)
                self.assertIn(f'--band: {color}', html)
                self.assertIn(name, html)


class ServerTests(unittest.TestCase):
    def test_http_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / 'mote.db')
            db.migrate()
            db.insert_reading({'ts': 1_700_000_000, 'pm25': 18, 'humidity': 33, 'power': 1, 'mode': 0, 'fault': 0})

            class WarningBox:
                heartbeat_warning = None

            server = make_server('127.0.0.1', 0, db, 60, WarningBox())
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            host, port = server.server_address
            try:
                with urlopen(f'http://{host}:{port}/', timeout=5) as response:
                    body = response.read().decode('utf-8')
                    cache = response.headers['Cache-Control']
                self.assertIn('18', body)
                self.assertIn('Excellent', body)
                self.assertEqual(cache, 'no-store')
                with urlopen(f'http://{host}:{port}/favicon.ico', timeout=5) as icon:
                    self.assertEqual(icon.status, 204)
                with self.assertRaises(HTTPError) as caught:
                    urlopen(f'http://{host}:{port}/other', timeout=5)
                self.assertEqual(caught.exception.code, 404)
            finally:
                server.shutdown()
                server.server_close()


class MainTests(unittest.TestCase):
    def test_main_exits_when_unconfigured(self):
        env = os.environ.copy()
        for key in ('MOTE_IP', 'MOTE_MAC', 'MOTE_TOKEN', 'MOTE_POLL_SECONDS', 'MOTE_PORT'):
            env.pop(key, None)
        env['PYTHONPATH'] = str(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, '-m', 'mote'],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn('MOTE_IP', result.stderr)
        self.assertIn('config.toml', result.stderr)
        self.assertNotIn('api.io.mi.com', result.stderr)


class LibraryTests(unittest.TestCase):
    def test_air_purifier_accepts_model_without_a_handshake(self):
        try:
            from miio.integrations.zhimi.airpurifier import AirPurifierMiot
        except ImportError:
            from miio import AirPurifierMiot
        device = AirPurifierMiot('127.0.0.1', TOKEN, model='zhimi.airp.rmb1', timeout=1)
        self.assertEqual(device.model, 'zhimi.airp.rmb1')
        self.assertTrue(callable(device.get_properties))
        self.assertTrue(callable(device.set_property_by))


if __name__ == '__main__':
    unittest.main()
