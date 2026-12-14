"""Shared test harness: builds the synthetic fixture and runs kiwix-serve + the two app origins on loopback."""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "spike"))

from app.provider import KiwixServeProvider  # noqa: E402
from app.server import make_servers  # noqa: E402
from build_fixture import build  # noqa: E402

BOOK = "synthetic-fixture"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Stack:
    """kiwix-serve (loopback) + provider + shell/content servers for one ZIM file."""

    def __init__(self, *zims: Path):
        exe = os.environ.get("KIWIX_SERVE") or shutil.which("kiwix-serve")
        if not exe:
            raise RuntimeError("kiwix-serve not found: set KIWIX_SERVE or put it on PATH")
        self.upstream = free_port()
        self.proc = subprocess.Popen([exe, "-i", "127.0.0.1", "-p", str(self.upstream), *map(str, zims)],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", self.upstream), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        self.provider = KiwixServeProvider(self.upstream)
        self.shell, self.content = make_servers(self.provider)
        for s in (self.shell, self.content):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.shell_url = f"http://127.0.0.1:{self.shell.server_port}"
        self.content_url = f"http://127.0.0.1:{self.content.server_port}"

    def close(self):
        for s in (self.shell, self.content):
            s.shutdown()
            s.server_close()
        self.proc.terminate()
        self.proc.wait(timeout=10)


def fixture_zim(filename="synthetic-fixture.zim", **kw) -> Path:
    out = ROOT / "build" / filename
    build(out, **kw)
    return out


def noindex_zim() -> Path:
    return fixture_zim("synthetic-noindex.zim", indexed=False, name="synthetic-noindex")
