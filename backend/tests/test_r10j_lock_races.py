import os
import time
from contextlib import contextmanager

import pytest
import core
import selected_apply


@contextmanager
def hold_empty_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    with path.open("a+b", buffering=0) as other:
        other.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(other.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            other.seek(0)
            if os.name == "nt":
                msvcrt.locking(other.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(other.fileno(), fcntl.LOCK_UN)


def test_cap_guard_waits_on_empty_locked_file():
    # Buffered first-byte writes must be replaced by unbuffered writes
    # that tolerate PermissionError and proceed to the retry loop.
    path = core.DB_PATH.with_name(core.DB_PATH.name + ".cap.lock")
    with hold_empty_lock(path):
        start = time.monotonic()
        with pytest.raises(TimeoutError):
            with selected_apply._cap_guard(timeout=0.2):
                pytest.fail("lock acquired while held")
        assert time.monotonic() - start >= 0.15


def test_site_accounts_waits_on_empty_locked_file(tmp_path):
    # Unbuffered initialization must tolerate a locked first byte.
    import site_accounts
    path = tmp_path / "site_accounts.json.lock"
    with hold_empty_lock(path):
        start = time.monotonic()
        with pytest.raises(TimeoutError):
            with site_accounts.file_lock(path, timeout=0.2):
                pytest.fail("lock acquired while held")
        assert time.monotonic() - start >= 0.15
