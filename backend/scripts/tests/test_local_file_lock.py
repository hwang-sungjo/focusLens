import errno
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from local_file_lock import ExclusiveFileLock


class FileLockTests(unittest.TestCase):
    def test_exclusive_across_processes_and_recoverable_after_holder_is_killed(self):
        owner = (
            "import sys\n"
            "from local_file_lock import ExclusiveFileLock\n"
            "with ExclusiveFileLock(sys.argv[1], RuntimeError('busy')):\n"
            "    print('locked', flush=True)\n"
            "    sys.stdin.read()"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "camera-0.lock")
            with subprocess.Popen([sys.executable, "-B", "-c", owner, str(path)], cwd=SCRIPTS,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
                try:
                    self.assertEqual(child.stdout.readline().strip(), "locked")
                    with self.assertRaisesRegex(RuntimeError, "busy"):
                        ExclusiveFileLock(path, RuntimeError("busy"))
                finally:
                    child.kill()
                    child.wait(timeout=10)
            with ExclusiveFileLock(path, RuntimeError("busy")) as lock:
                lock.close()  # Closing the same lease again on context exit is safe.
            with ExclusiveFileLock(path, RuntimeError("busy")):
                pass

    def test_windows_crt_uses_matching_regions_and_only_translates_lock_contention(self):
        crt = Mock(LK_NBLCK=2, LK_UNLCK=0)
        spec = importlib.util.spec_from_file_location("lock_under_test", SCRIPTS / "local_file_lock.py")
        module = importlib.util.module_from_spec(spec)
        with patch.object(os, "name", "nt"), patch.dict(sys.modules, {"msvcrt": crt}):
            spec.loader.exec_module(module)
        calls = []
        crt.locking.side_effect = lambda fd, op, count: calls.append((os.lseek(fd, 0, os.SEEK_CUR), op, count))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "queue.lock")
            path.write_bytes(b"old lock file")
            with module.ExclusiveFileLock(path, RuntimeError("queue_in_use")):
                pass
            self.assertEqual(calls, [(0, crt.LK_NBLCK, 1), (0, crt.LK_UNLCK, 1)])
            self.assertEqual(path.read_bytes(), b"old lock file")
            crt.locking.side_effect = PermissionError(errno.EACCES, "locked")
            with self.assertRaisesRegex(RuntimeError, "queue_in_use"):
                module.ExclusiveFileLock(path, RuntimeError("queue_in_use"))
            crt.locking.side_effect = OSError(errno.EBADF, "invalid descriptor")
            with self.assertRaises(OSError) as error:
                module.ExclusiveFileLock(path, RuntimeError("queue_in_use"))
            self.assertEqual(error.exception.errno, errno.EBADF)
