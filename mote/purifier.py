import logging
import math
from dataclasses import dataclass, replace

logger = logging.getLogger('mote')

MODEL = 'zhimi.airp.rmb1'
HEARTBEAT_SECONDS = 300
HEARTBEAT_WARNING = 'The air-quality heartbeat was not set. PM2.5 may stop updating while the fan is off.'

# Spec v2 puts favorite level at siid 9 piid 11. python-miio still sends piid 5.
FAVORITE_PIIDS = (11, 5)


class MissingLibrary(Exception):
    pass


@dataclass(frozen=True)
class Prop:
    name: str
    siid: int
    piid: int
    kind: str
    writable: bool = False
    stored: bool = False


# Filter used time is days in the spec. python-miio calls that field hours.
PROPS: tuple[Prop, ...] = (
    Prop('power', 2, 1, 'bool', writable=True, stored=True),
    Prop('fault', 2, 2, 'uint8', stored=True),
    Prop('mode', 2, 4, 'uint8', writable=True, stored=True),
    Prop('humidity', 3, 1, 'uint8', stored=True),
    Prop('pm25', 3, 4, 'uint16', stored=True),
    Prop('temperature', 3, 7, 'float', stored=True),
    Prop('filter_life', 4, 1, 'uint8', stored=True),
    Prop('filter_used_days', 4, 3, 'uint16', stored=True),
    Prop('filter_days_left', 4, 4, 'uint16', stored=True),
    Prop('beep', 6, 1, 'bool', writable=True),
    Prop('child_lock', 8, 1, 'bool', writable=True),
    Prop('motor_rpm', 9, 1, 'uint16', stored=True),
    Prop('favorite_level', 9, 11, 'uint8', writable=True, stored=True),
    Prop('aqi_heartbeat', 11, 4, 'uint16', writable=True),
    Prop('brightness', 13, 2, 'uint8', writable=True, stored=True),
)

BY_NAME = {prop.name: prop for prop in PROPS}


def open_device(ip: str, token: str):
    try:
        from importlib.metadata import version

        installed = version('python-miio')
    except Exception:
        installed = ''
    if installed.startswith('0.5.'):
        raise MissingLibrary(
            f'python-miio {installed} is installed. Mote needs the pre-release.\nInstall it with: pip install --pre python-miio'
        )
    try:
        from miio.integrations.zhimi.airpurifier import AirPurifierMiot
    except ImportError:
        try:
            from miio import AirPurifierMiot
        except ImportError as exc:
            raise MissingLibrary(
                'Mote needs the python-miio pre-release.\nInstall it with: pip install --pre python-miio'
            ) from exc
    return AirPurifierMiot(ip, token, model=MODEL)


class Purifier:
    def __init__(self, ip: str, token: str, device=None):
        self.ip = ip
        self.token = token
        self.device = device if device is not None else open_device(ip, token)
        self.favorite_piid: int | None = None
        self.heartbeat_warning: str | None = None
        self._heartbeat_sent = False
        self._favorite_warned = False

    def retarget(self, ip: str) -> None:
        if ip == self.ip:
            return
        logger.info('Purifier is now at %s', ip)
        self.ip = ip
        self.device = open_device(ip, self.token)

    def prop_for(self, name: str) -> Prop:
        prop = BY_NAME[name]
        if name == 'favorite_level' and self.favorite_piid is not None:
            return replace(prop, piid=self.favorite_piid)
        return prop

    def set_named(self, name: str, value):
        prop = self.prop_for(name)
        if not prop.writable:
            raise ValueError(f'{name} is read-only')
        return self.device.set_property_by(prop.siid, prop.piid, coerce_write(prop, value))

    def ensure_heartbeat(self) -> None:
        if self._heartbeat_sent:
            return
        self._heartbeat_sent = True
        try:
            result = self.set_named('aqi_heartbeat', HEARTBEAT_SECONDS)
        except Exception as exc:
            self.heartbeat_warning = HEARTBEAT_WARNING
            logger.warning('Could not set air quality heartbeat: %s', one_line(exc, self._secret()))
            return
        if write_ok(result):
            logger.info('Set air quality heartbeat to %s seconds', HEARTBEAT_SECONDS)
            return
        self.heartbeat_warning = HEARTBEAT_WARNING
        logger.warning('Air quality heartbeat was rejected')

    def read(self) -> dict | None:
        probing = self.favorite_piid is None
        try:
            items = fetch_properties(self.device, self._requests(include_favorite=not probing))
        except Exception as exc:
            logger.warning('Purifier read failed: %s', one_line(exc, self._secret()))
            return None
        raw = parse_items(items)
        if probing:
            raw['favorite_level'] = self._probe_favorite()
        stored = {}
        any_value = False
        for prop in PROPS:
            if not prop.stored:
                continue
            if prop.name == 'favorite_level' and probing:
                value = raw.get('favorite_level')
            else:
                value = coerce_value(prop, raw.get(prop.name))
            stored[prop.name] = value
            if value is not None:
                any_value = True
        if not any_value:
            logger.warning('Purifier returned no property values')
            return None
        return stored

    def _requests(self, include_favorite: bool) -> list[dict]:
        requests = []
        for prop in PROPS:
            if prop.name == 'aqi_heartbeat':
                continue
            if prop.name == 'favorite_level' and not include_favorite:
                continue
            piid = self.favorite_piid if prop.name == 'favorite_level' and self.favorite_piid is not None else prop.piid
            requests.append({'did': prop.name, 'siid': prop.siid, 'piid': piid})
        return requests

    def _probe_favorite(self) -> int | None:
        found: dict[int, int | None] = {}
        for piid in FAVORITE_PIIDS:
            try:
                raw = self._read_value(f'favorite_level_{piid}', 9, piid)
            except Exception as exc:
                logger.warning('Favorite level piid %s failed: %s', piid, one_line(exc, self._secret()))
                found[piid] = None
                continue
            found[piid] = level_in_range(raw)
        chosen = next((piid for piid in FAVORITE_PIIDS if found.get(piid) is not None), None)
        if chosen is None:
            if not self._favorite_warned:
                logger.warning('Favorite level did not return a value from 0 to 14')
                self._favorite_warned = True
            return None
        self.favorite_piid = chosen
        logger.info('Favorite level uses siid 9 piid %s', chosen)
        return found[chosen]

    def _secret(self) -> str | None:
        token = getattr(self.device, 'token', None)
        return token if isinstance(token, str) and token else None

    def _read_value(self, did: str, siid: int, piid: int):
        items = fetch_properties(self.device, [{'did': did, 'siid': siid, 'piid': piid}])
        return parse_items(items).get(did)


def fetch_properties(device, requests: list[dict]) -> list:
    collected: list = []
    for start in range(0, len(requests), 10):
        chunk = requests[start : start + 10]
        try:
            part = device.get_properties(chunk, property_getter='get_properties', max_properties=10)
        except Exception as exc:
            if not collected:
                raise
            logger.warning('Purifier read was partial: %s', one_line(exc))
            break
        collected.extend(normalize_chunk(chunk, part))
    return collected


def normalize_chunk(chunk: list[dict], part) -> list:
    if part is None:
        return []
    if isinstance(part, dict):
        part = [part]
    if not isinstance(part, list):
        logger.warning('Purifier returned %s instead of a property list', type(part).__name__)
        return []
    if part and not isinstance(part[0], dict):
        return [{'did': req['did'], 'code': 0, 'value': value} for req, value in zip(chunk, part)]
    normalized = []
    for index, item in enumerate(part):
        if isinstance(item, dict) and 'did' not in item and index < len(chunk):
            item = {**item, 'did': chunk[index]['did']}
        normalized.append(item)
    return normalized


def parse_items(items) -> dict:
    found = {}
    if not isinstance(items, list):
        return found
    for item in items:
        if not isinstance(item, dict):
            continue
        did = item.get('did')
        if did is None:
            continue
        code = item.get('code', 0)
        if code not in (0, None):
            found[str(did)] = None
            continue
        found[str(did)] = item.get('value') if 'value' in item else None
    return found


def coerce_value(prop: Prop, value):
    if value is None:
        return None
    if prop.kind == 'bool':
        if isinstance(value, str):
            return 1 if value.strip().lower() in {'1', 'true', 'on', 'yes'} else 0
        return 1 if value else 0
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if prop.kind == 'float':
        return number
    return int(round(number))


def coerce_write(prop: Prop, value):
    if prop.kind == 'bool':
        return bool(value)
    if prop.kind == 'float':
        return float(value)
    return int(value)


def level_in_range(value) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or not 0 <= number <= 14:
        return None
    return int(round(number))


def write_ok(result) -> bool:
    if result == 'ok' or result == ['ok']:
        return True
    if isinstance(result, dict):
        result = [result]
    if not isinstance(result, list) or not result:
        return False
    for item in result:
        if not isinstance(item, dict):
            return False
        if item.get('code', 0) not in (0, None):
            return False
    return True


def one_line(exc: BaseException, secret: str | None = None) -> str:
    text = ' '.join(str(exc).split())
    if not text:
        text = exc.__class__.__name__
    if secret:
        text = text.replace(secret, '***')
    return text.encode('ascii', 'replace').decode('ascii')[:300]
