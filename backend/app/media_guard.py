"""Serialize CPU-heavy media work across API and worker processes."""
import os
import threading
from contextlib import contextmanager
from functools import wraps

_mutex = threading.RLock()
_local = threading.local()

@contextmanager
def media_slot():
    with _mutex:
        if getattr(_local, "active", False):
            yield
            return
        root = os.getenv("DATA_DIR", "/app/data")
        os.makedirs(root, exist_ok=True)
        with open(os.path.join(root, "media.lock"), "a+b") as handle:
            if os.name == "nt":
                import msvcrt
                if handle.tell() == 0:
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                # Nonblocking attempts avoid msvcrt's limited blocking retries.
                import time
                while True:
                    try:
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        time.sleep(0.1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX)
            _local.active = True
            try:
                yield
            finally:
                _local.active = False
                if os.name == "nt":
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle, fcntl.LOCK_UN)

def serialized_media(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with media_slot():
            return function(*args, **kwargs)
    return wrapped
