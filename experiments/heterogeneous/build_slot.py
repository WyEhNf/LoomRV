"""Serialize heavyweight new calibration builds and wait for sufficient host
commit headroom. An OS-owned advisory lock is released if a worker terminates."""
import contextlib,ctypes,os,time
from pathlib import Path
@contextlib.contextmanager
def slot(base):
    lock=base/"cluster-build-slot.lock";lock.parent.mkdir(parents=True,exist_ok=True)
    with lock.open("a+b") as f:
        if f.tell()==0:f.write(b".");f.flush()
        f.seek(0)
        if os.name=="nt":
            import msvcrt
            while True:
                try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);break
                except OSError:time.sleep(5)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX)
        try:
            if os.name=="nt":
                class Status(ctypes.Structure):
                    _fields_=[("length",ctypes.c_uint32),("load",ctypes.c_uint32)]+[(n,ctypes.c_uint64) for n in ("total","free","commit","avail_commit","virtual","avail_virtual","extra")]
                while True:
                    s=Status();s.length=ctypes.sizeof(s)
                    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):raise ctypes.WinError()
                    if s.free>2_200_000_000 and s.avail_commit>4_800_000_000:break
                    time.sleep(12)
            yield
        finally:
            f.seek(0)
            if os.name=="nt":msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f,fcntl.LOCK_UN)
