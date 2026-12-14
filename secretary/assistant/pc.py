"""Read-only, fixed scope metrics after one explicit secretary confirmation."""

import os
import re
import shutil
import sys
import time


def _memory():
    if sys.platform == "win32":
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                        ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
                        ("other", ctypes.c_uint64 * 5)]

        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return {"totalBytes": status.total, "availableBytes": status.available}
    elif sys.platform.startswith("linux"):
        with open("/proc/meminfo", encoding="ascii") as stream:
            fields = {key: int(value) * 1024 for key, value in
                      re.findall(r"^(MemTotal|MemAvailable):\s+(\d+) kB$", stream.read(16384), re.M)}
        if "MemTotal" in fields and "MemAvailable" in fields:
            return {"totalBytes": fields["MemTotal"], "availableBytes": fields["MemAvailable"]}
    return None


def pc_status():
    root = "/"
    if sys.platform == "win32":
        drive = os.environ.get("SystemDrive", "")
        root = drive + "\\" if re.fullmatch("[A-Za-z]:", drive) else None
        version = sys.getwindowsversion()
        system = f"Windows {version.major}.{version.minor} build {version.build}"
    else:
        version = os.uname()
        system = f"{version.sysname} {version.release}"
    disk = None
    if root:
        try:
            usage = shutil.disk_usage(root)
            disk = {"totalBytes": usage.total, "freeBytes": usage.free}
        except OSError:
            pass
    try:
        memory = _memory()
    except OSError:
        memory = None
    return {"observedAt": int(time.time() * 1000), "system": system, "logicalCpuCount": os.cpu_count(),
            "memory": memory, "systemDisk": disk}
