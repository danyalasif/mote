import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    ip: str | None
    token: str
    mac: str | None = None
    poll_seconds: int = 60
    port: int = 8080


def load_config(path: Path | None = None, environ: Mapping[str, str] | None = None) -> Config:
    env = os.environ if environ is None else environ
    config_path = Path.cwd() / 'config.toml' if path is None else Path(path)
    file_values: dict = {}
    if config_path.is_file():
        try:
            with config_path.open('rb') as handle:
                loaded = tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f'Could not read {config_path.name}: {exc}') from exc
        if not isinstance(loaded, dict):
            raise ConfigError(f'{config_path.name} must contain keys')
        file_values = loaded

    ip = _pick(env, file_values, 'MOTE_IP', 'ip')
    token = _pick(env, file_values, 'MOTE_TOKEN', 'token')
    mac_value = _pick(env, file_values, 'MOTE_MAC', 'mac')
    mac = None
    if _present(mac_value):
        mac = normalize_mac(str(mac_value))
        if mac is None:
            raise ConfigError('mac must be 12 hex digits, like 12:34:56:78:9A:BC. Set mac in config.toml or MOTE_MAC.')
    missing = []
    if not _present(ip) and mac is None:
        missing.append('ip (or MOTE_IP) or mac (or MOTE_MAC)')
    if not _present(token):
        missing.append('token (or MOTE_TOKEN)')
    if missing:
        joined = ' and '.join(missing)
        raise ConfigError(
            f'Missing {joined}. Set them in config.toml in the current directory, or set MOTE_IP or MOTE_MAC and MOTE_TOKEN.'
        )

    if not isinstance(token, str):
        raise ConfigError('Token must be a quoted 32-character hex string. Set token in config.toml or MOTE_TOKEN.')
    token_text = token.strip()
    if not _hex32(token_text):
        raise ConfigError('Token must be 32 hex characters. Set token in config.toml or MOTE_TOKEN.')

    ip_text = None
    if _present(ip):
        ip_text = str(ip).strip()
        if not ip_text or any(character.isspace() for character in ip_text):
            raise ConfigError('ip must be the purifier address. Set ip in config.toml or MOTE_IP.')

    poll_seconds = _integer(_pick(env, file_values, 'MOTE_POLL_SECONDS', 'poll_seconds'), 60, 'poll_seconds')
    port = _integer(_pick(env, file_values, 'MOTE_PORT', 'port'), 8080, 'port')
    if poll_seconds < 1:
        raise ConfigError('poll_seconds must be at least 1.')
    if not 1 <= port <= 65535:
        raise ConfigError('port must be from 1 to 65535.')
    return Config(ip=ip_text, token=token_text, mac=mac, poll_seconds=poll_seconds, port=port)


def normalize_mac(value: str) -> str | None:
    text = value.strip()
    if not text or any(character not in '0123456789abcdefABCDEF:-' for character in text):
        return None
    cleaned = ''.join(character for character in text if character not in ':-')
    if len(cleaned) != 12:
        return None
    return cleaned.lower()


def format_mac(mac: str) -> str:
    text = mac.upper()
    return ':'.join(text[index : index + 2] for index in range(0, 12, 2))


def _present(value) -> bool:
    if value is None:
        return False
    if isinstance(value, str) and not value.strip():
        return False
    return True


def _pick(env: Mapping[str, str], file_values: dict, env_key: str, file_key: str):
    if env_key in env and str(env[env_key]).strip() != '':
        return env[env_key]
    return file_values.get(file_key)


def _hex32(value: str) -> bool:
    return len(value) == 32 and all(character in '0123456789abcdefABCDEF' for character in value)


def _integer(value, default: int, name: str) -> int:
    if value is None or value == '':
        return default
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f'{name} must be an integer.') from exc
