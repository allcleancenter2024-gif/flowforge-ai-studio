"""Concurrency-bounded, per-project media lock across API and worker processes."""
import os
import re
import threading
import time
from contextlib import contextmanager
from functools import wraps

_local = threading.local()
_thread_locks_guard = threading.Lock()
_thread_locks = {}


def get_max_concurrent_media() -> int:
    raw = os.getenv("FLOWFORGE_MAX_CONCURRENT_MEDIA", "1")
    try:
        return max(1, min(16, int(raw)))
    except (TypeError, ValueError):
        return 1


def _safe_key(lock_key: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(lock_key))[:64] or "default"


def _get_thread_lock(name: str) -> threading.RLock:
    with _thread_locks_guard:
        lock = _thread_locks.get(name)
        if lock is None:
            lock = threading.RLock()
            _thread_locks[name] = lock
        return lock


def _try_lock_file(handle) -> bool:
    if os.name == "nt":
        import msvcrt
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    import fcntl
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def _unlock_file(handle) -> None:
    if os.name == "nt":
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_UN)


@contextmanager
def _acquire_file_lock(path: str):
    tlock = _get_thread_lock(path)
    with tlock:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a+b") as handle:
            while not _try_lock_file(handle):
                time.sleep(0.05)
            try:
                yield
            finally:
                _unlock_file(handle)


@contextmanager
def _acquire_concurrency_slot(locks_dir: str, max_slots: int):
    depth = getattr(_local, "slot_depth", 0)
    if depth > 0:
        _local.slot_depth = depth + 1
        try:
            yield
        finally:
            _local.slot_depth -= 1
        return

    os.makedirs(locks_dir, exist_ok=True)
    acquired_handle = None
    acquired_tlock = None
    while acquired_handle is None:
        for idx in range(max_slots):
            slot_path = os.path.join(locks_dir, f"slot_{idx}.lock")
            tlock = _get_thread_lock(slot_path)
            if not tlock.acquire(blocking=False):
                continue
            handle = open(slot_path, "a+b")
            if _try_lock_file(handle):
                acquired_handle = handle
                acquired_tlock = tlock
                break
            handle.close()
            tlock.release()
        if acquired_handle is None:
            time.sleep(0.05)

    _local.slot_depth = 1
    _local.active = True
    try:
        yield
    finally:
        _local.slot_depth = 0
        _local.active = False
        try:
            _unlock_file(acquired_handle)
        finally:
            acquired_handle.close()
            acquired_tlock.release()


@contextmanager
def media_slot(lock_key=None):
    """Acquire a bounded media concurrency slot and optional per-project lock."""
    root = os.getenv("DATA_DIR", "/app/data")
    locks_dir = os.path.join(root, "locks")
    max_slots = get_max_concurrent_media()

    active_keys = getattr(_local, "active_keys", None)
    if active_keys is None:
        active_keys = set()
        _local.active_keys = active_keys

    if lock_key:
        safe = _safe_key(lock_key)
        if safe in active_keys:
            with _acquire_concurrency_slot(locks_dir, max_slots):
                yield
            return
        proj_lock_path = os.path.join(locks_dir, f"project_{safe}.lock")
        with _acquire_file_lock(proj_lock_path):
            active_keys.add(safe)
            try:
                with _acquire_concurrency_slot(locks_dir, max_slots):
                    yield
            finally:
                active_keys.discard(safe)
    else:
        with _acquire_concurrency_slot(locks_dir, max_slots):
            yield


def serialized_media(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        lock_key = kwargs.get("project_id") or kwargs.get("id")
        with media_slot(lock_key=lock_key):
            return function(*args, **kwargs)
    return wrapped
