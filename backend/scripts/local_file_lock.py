"""Nonblocking ownership of a local file until close or process exit."""
import errno
import os

if os.name == "nt":
    import msvcrt

    def _acquire(fd):
        # All owners lock the same byte at offset zero, including on empty files.
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as error:
            if error.errno == errno.EACCES:
                raise BlockingIOError(errno.EAGAIN, "lock held") from None
            raise

    def _release(fd):
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _acquire(fd):
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _release(fd):
        fcntl.flock(fd, fcntl.LOCK_UN)


class ExclusiveFileLock:
    def __init__(self, path, busy_error):
        # Keep the lock file in place so every opener refers to the same file.
        self._fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            _acquire(self._fd)
        except BlockingIOError:
            os.close(self._fd)
            raise busy_error from None
        except BaseException:
            os.close(self._fd)
            raise

    def close(self):
        if self._fd is not None:
            try:
                _release(self._fd)
            finally:
                os.close(self._fd)
                self._fd = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
