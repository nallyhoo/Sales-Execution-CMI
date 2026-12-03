"""One app-managed background sync at a time; never log session credentials."""
from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent


def tick_sync(runner, interval_seconds=300, start_date=None):
    """Schedule even a pre-update cached runner without replacing its process."""
    with runner.lock:
        now = time.monotonic()
        if runner.process and runner.process.poll() is None:
            runner.next_auto_sync = now + interval_seconds
            return False
        if now < getattr(runner, 'next_auto_sync', 0):
            return False
        runner.next_auto_sync = now + interval_seconds
    return runner.start(start_date) if start_date else runner.start()


class SyncRunner:
    def __init__(self):
        self.lock = threading.Lock()
        self.process = None
        self.logfile = None
        self.logpath = ROOT / 'output/dashboard_sync.log'
        self.next_auto_sync = 0

    def start(self, month_start=None, end_date=None):
        with self.lock:
            if self.process and self.process.poll() is None:
                return False
            if self.logfile:
                self.logfile.close()
            self.logpath.parent.mkdir(exist_ok=True)
            self.logfile = self.logpath.open('w', encoding='utf-8')
            args = [sys.executable, str(ROOT / 'sales_pipeline.py'), 'sync']
            args += ['--start', month_start] if month_start else ['--days', '1']
            if end_date:
                args += ['--end', end_date]
            self.process = subprocess.Popen(args, cwd=ROOT, stdout=self.logfile, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            return True

    def tick(self, interval_seconds=300):
        """Called by the open dashboard; wait a full interval after completion."""
        return tick_sync(self, interval_seconds)

    def status(self):
        if self.process is None:
            return 'idle', ''
        code = self.process.poll()
        tail = self.logpath.read_text(encoding='utf-8', errors='replace')[-3500:]
        return ('running' if code is None else 'success' if code == 0 else 'failed'), tail
