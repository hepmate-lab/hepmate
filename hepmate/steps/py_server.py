"""Persistent Python process for flavio / smelli (standalone: it must not import hepmate).

    python3 py_server.py SESSION_DIR

``SESSION_DIR/config.json`` has ``module`` (``flavio_run`` or ``smelli_run``, found next to this file or
in the optional ``path``), the settings of the module (``include``, ``fix_ckm``, ...) and ``stale_after``.
The module provides ``session_open(cfg)`` (the expensive part, run once: for smelli the
GlobalLikelihood) and ``session_point(state, request)`` (one parameter point).

Protocol, the same as the persistent Mathematica kernel of the Matchete step:
    req/<id>.req   the request, JSON (written under another name and renamed)
    res/<id>.res   the answer, JSON (also renamed into place); ``{"error": ...}`` if the point failed
    quit           stop
    alive          touched by hepmate every few seconds; the server quits if it gets older than stale_after
It prints ``HEPMATE_READY <seconds> <memory GB>`` when it is ready and ``HEPMATE_QUIT`` when it stops.
"""
import importlib
import json
import os
import sys
import time
import traceback


def _mem_gb():
    """Peak memory of this process in GB (0 if it cannot be read)."""
    try:
        import resource                                     # Linux and macOS
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return rss / (1024.0 ** 3 if sys.platform == "darwin" else 1024.0 ** 2)     # bytes on macOS, KB on Linux
    except ImportError:
        pass
    try:                                                    # Windows: the peak working set
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        get = ctypes.windll.psapi.GetProcessMemoryInfo
        get.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if get(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return c.PeakWorkingSetSize / 1024.0 ** 3
    except Exception:
        pass
    return 0.0


def main(sdir):
    cfg = json.load(open(os.path.join(sdir, "config.json"), encoding="utf-8"))
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (here, os.environ.get("HEPMATE_PY_PATH"), cfg.get("path")):     # the last one wins
        if p:
            sys.path.insert(0, p)
    mod = importlib.import_module(cfg["module"])
    req_dir, res_dir = os.path.join(sdir, "req"), os.path.join(sdir, "res")
    quit_f, alive_f = os.path.join(sdir, "quit"), os.path.join(sdir, "alive")
    stale = float(cfg.get("stale_after", 300))
    t0 = time.time()
    state = mod.session_open(cfg)
    print("HEPMATE_READY %.1f %.2f" % (time.time() - t0, _mem_gb()), flush=True)
    try:
        while not os.path.exists(quit_f):
            try:
                if time.time() - os.path.getmtime(alive_f) > stale:
                    print("HEPMATE_STALE", flush=True)
                    break
            except OSError:
                break
            names = sorted(f for f in os.listdir(req_dir) if f.endswith(".req"))
            if not names:
                time.sleep(0.02)
                continue
            f = os.path.join(req_dir, names[0])
            try:
                req = json.load(open(f, encoding="utf-8"))
            finally:
                os.remove(f)
            t1 = time.time()
            try:
                out = mod.session_point(state, req)
            except Exception as e:                     # one bad point must not kill the session
                out = {"error": f"{type(e).__name__}: {e}"[:300], "traceback": traceback.format_exc()[-1500:]}
            out["server_seconds"] = round(time.time() - t1, 3)
            out["memory_gb"] = round(_mem_gb(), 2)
            dst = os.path.join(res_dir, names[0][:-4] + ".res")
            with open(dst + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(out, fh)
            os.rename(dst + ".tmp", dst)
    finally:
        print("HEPMATE_QUIT", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
