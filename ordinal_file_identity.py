"""File identity for immutable ordinal research readers.

Use the same handle-based identity on Windows for both path and descriptor.
No weakening to size/timestamps only. Ordinary mutation detection, not a
concurrent writer lock. POSIX retains device, inode, size, mtime and ctime.
"""
import os

if os.name == "nt":
    import ctypes
    from ctypes import wintypes
    import msvcrt

    class FileIdInfo(ctypes.Structure):
        _fields_ = [("volume", ctypes.c_uint64), ("identifier", ctypes.c_ubyte * 16)]

    class FileBasicInfo(ctypes.Structure):
        _fields_ = [("creation", ctypes.c_int64), ("access", ctypes.c_int64),
                    ("write", ctypes.c_int64), ("change", ctypes.c_int64),
                    ("attributes", wintypes.DWORD)]

    _query = ctypes.WinDLL("kernel32", use_last_error=True).GetFileInformationByHandleEx
    _query.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _query.restype = wintypes.BOOL

    def _info(handle, kind, value):
        if not _query(handle, kind, ctypes.byref(value), ctypes.sizeof(value)):
            raise ctypes.WinError(ctypes.get_last_error())
        return value

    def signature_fd(fd):
        handle = msvcrt.get_osfhandle(fd)
        identity = _info(handle, 18, FileIdInfo())
        basic = _info(handle, 0, FileBasicInfo())
        size = os.fstat(fd).st_size
        return (identity.volume, int.from_bytes(bytes(identity.identifier), "little"),
                size, basic.write, basic.change)

    def signature_path(path):
        with open(path, "rb") as f:
            return signature_fd(f.fileno())
else:
    def _signature(st):
        return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns

    def signature_fd(fd):
        return _signature(os.fstat(fd))

    def signature_path(path):
        return _signature(os.stat(path))
