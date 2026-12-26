import logging
import threading
import time

from mote.purifier import one_line

logger = logging.getLogger('mote')


class Poller:
    def __init__(self, poll_seconds: int, db, purifier, locate=None):
        self.poll_seconds = poll_seconds
        self.db = db
        self.purifier = purifier
        self.locate = locate
        self._stop = threading.Event()
        self._logged = False

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                self.poll_once()
            except Exception as exc:
                logger.warning('Poll failed: %s', one_line(exc))
            remaining = self.poll_seconds - (time.monotonic() - started)
            if self._stop.wait(max(0.0, remaining)):
                return

    def poll_once(self) -> None:
        self.purifier.ensure_heartbeat()
        reading = self.purifier.read()
        if reading is None:
            self._relocate()
            return
        row = dict(reading)
        row['ts'] = int(time.time())
        self.db.insert_reading(row)
        if not self._logged:
            pm25 = row.get('pm25')
            logger.info('Stored the first reading (PM2.5 %s)', 'unknown' if pm25 is None else pm25)
            self._logged = True

    def _relocate(self) -> None:
        if self.locate is None:
            return
        try:
            ip = self.locate()
        except Exception as exc:
            logger.warning('Could not search for the purifier: %s', one_line(exc))
            return
        if ip:
            self.purifier.retarget(ip)
