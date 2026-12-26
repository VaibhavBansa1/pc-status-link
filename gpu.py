"""NVIDIA GPU load, VRAM and spill (VRAM that overflowed into system RAM)."""
import ctypes
from ctypes import wintypes

try:
    import pynvml
except ImportError:
    pynvml = None

MB = 1024 * 1024
PDH_FMT_LARGE = 0x400
PDH_MORE_DATA = 0x800007D2


class _Value(ctypes.Structure):
    _fields_ = [("status", wintypes.DWORD), ("large", ctypes.c_longlong)]


class _Item(ctypes.Structure):
    _fields_ = [("name", wintypes.LPWSTR), ("value", _Value)]


class _Spill:
    """Reads the Windows "GPU Adapter Memory" counters, which nvidia-smi does not have."""

    def __init__(self):
        self.pdh = ctypes.WinDLL("pdh")
        for name in ("PdhOpenQueryW", "PdhAddEnglishCounterW", "PdhCollectQueryData",
                     "PdhGetFormattedCounterArrayW"):
            getattr(self.pdh, name).restype = wintypes.DWORD
        self.query = ctypes.c_void_p()
        self._check(self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query)))
        self.shared = self._add(r"\GPU Adapter Memory(*)\Shared Usage")
        self.dedicated = self._add(r"\GPU Adapter Memory(*)\Dedicated Usage")

    @staticmethod
    def _check(code):
        if code:
            raise OSError(f"PDH error 0x{code:08X}")

    def _add(self, path):
        counter = ctypes.c_void_p()
        self._check(self.pdh.PdhAddEnglishCounterW(
            self.query, ctypes.c_wchar_p(path), None, ctypes.byref(counter)))
        return counter

    def _values(self, counter):
        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        code = self.pdh.PdhGetFormattedCounterArrayW(
            counter, PDH_FMT_LARGE, ctypes.byref(size), ctypes.byref(count), None)
        if code != PDH_MORE_DATA:
            self._check(code)
            return {}
        buffer = ctypes.create_string_buffer(size.value)
        self._check(self.pdh.PdhGetFormattedCounterArrayW(
            counter, PDH_FMT_LARGE, ctypes.byref(size), ctypes.byref(count), buffer))
        items = ctypes.cast(buffer, ctypes.POINTER(_Item))
        return {items[i].name: items[i].value.large for i in range(count.value)}

    def read(self):
        self._check(self.pdh.PdhCollectQueryData(self.query))
        dedicated = self._values(self.dedicated)
        if not dedicated:
            return 0
        # The adapter with the most VRAM in use is the real GPU, not a virtual display.
        return self._values(self.shared).get(max(dedicated, key=dedicated.get), 0) // MB


class Gpu:
    def __init__(self):
        self.handle = None
        self.spill = None

    def read(self):
        """Return (load %, VRAM used MB, spill MB). A value that can't be read is 0."""
        load = vram = spill = 0
        if pynvml:
            try:
                if self.handle is None:
                    pynvml.nvmlInit()
                    self.handle = pynvml.nvmlDeviceGetHandleByIndex(0)
                load = pynvml.nvmlDeviceGetUtilizationRates(self.handle).gpu
                vram = pynvml.nvmlDeviceGetMemoryInfo(
                    self.handle, version=pynvml.nvmlMemory_v2).used // MB
            except pynvml.NVMLError:
                self.handle = None  # no NVIDIA GPU, or the driver restarted: try again next time
        try:
            if self.spill is None:
                self.spill = _Spill()
            spill = self.spill.read()
        except OSError:
            self.spill = None
        return load, vram, spill


if __name__ == "__main__":
    print("load %d %%, VRAM %d MB, spill %d MB" % Gpu().read())
