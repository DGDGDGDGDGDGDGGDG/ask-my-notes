"""Battery saver: on battery, the app does as little as it can by itself. Questions, files and
everything else asked for work as usual. Only Windows is asked about the battery; elsewhere the
computer counts as plugged in."""
import ctypes
import os

saver = True  # the setting; it changes nothing while plugged in


class _Status(ctypes.Structure):  # Windows' SYSTEM_POWER_STATUS
    _fields_ = [("ac", ctypes.c_ubyte), ("battery", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                ("flag", ctypes.c_ubyte), ("left", ctypes.c_uint32), ("full", ctypes.c_uint32)]


def _status():
    if os.name != "nt":
        return None
    status = _Status()
    return status if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)) else None


def has_battery():
    status = _status()
    return status is not None and status.battery not in (128, 255)  # none, unknown


def on_battery():
    status = _status()
    return status is not None and status.ac == 0  # 1 is plugged in, 255 unknown


def saving():
    return saver and on_battery()
