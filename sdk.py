"""ctypes bindings to libFaceLivenessSDK.so (Face Liveness, Linux).

Native call flow matches `_dropped/Face-Recognition-LivenessDetection-Windows`
liveness path: FaceSDK_liveness_all(jpeg_bytes, len, out) → JSON string.
"""

from __future__ import annotations

import base64
import ctypes
import io
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LIB = ROOT / "lib" / "cpu"
SO = LIB / "libFaceLivenessSDK.so"

os.chdir(ROOT)
_lib_path = str(LIB)
_old_path = os.environ.get("LD_LIBRARY_PATH", "")
# The dynamic linker reads LD_LIBRARY_PATH at process start. Restart once so
# `python app.py` / `python3 app.py` sees lib/cpu the way the old launch script did.
if os.environ.get("FACESDK_LIBPATH_READY") != "1" and _lib_path not in _old_path.split(":"):
    os.environ["LD_LIBRARY_PATH"] = _lib_path + ((":" + _old_path) if _old_path else "")
    os.environ["FACESDK_LIBPATH_READY"] = "1"
    os.execv(sys.executable, [sys.executable, *sys.argv])
os.environ["LD_LIBRARY_PATH"] = _lib_path + ((":" + _old_path) if _old_path else "")

if not SO.is_file():
    raise FileNotFoundError(
        f"missing {SO} — put Drive files in lib/cpu/ "
        "(export copies SDK lib/ → App lib/cpu/)"
    )

_dll = ctypes.CDLL(str(SO), mode=os.RTLD_GLOBAL)

_dll.FaceSDK_initSDK.restype = ctypes.c_int
_dll.FaceSDK_initSDK.argtypes = []
_dll.FaceSDK_activate.restype = ctypes.c_int
_dll.FaceSDK_activate.argtypes = [ctypes.c_char_p]
_dll.FaceSDK_getMachineCode.restype = ctypes.c_int
_dll.FaceSDK_getMachineCode.argtypes = [ctypes.c_char_p]
_dll.FaceSDK_liveness_all.restype = ctypes.c_int
_dll.FaceSDK_liveness_all.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p]


def _opt_sym(name, restype, argtypes):
    fn = getattr(_dll, name, None)
    if fn is None:
        return None
    fn.restype = restype
    fn.argtypes = argtypes
    return fn


_get_license_status = _opt_sym(
    "FaceSDK_getLicenseStatus", ctypes.c_int, [ctypes.c_char_p]
)
_deepfake = _opt_sym(
    "FaceSDK_deepfake_all", ctypes.c_int, [ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p]
)
_liveness_deepfake = _opt_sym(
    "FaceSDK_liveness_deepfake_all",
    ctypes.c_int,
    [ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p],
)

_MC_BUF = 768
_STATUS_BUF = 512
_OUT = 2 * 1024 * 1024
_MAX_IMG = 8 * 1024 * 1024


def _b(v) -> bytes:
    if v is None:
        raise ValueError("required")
    if isinstance(v, bytes):
        return v
    return str(v).encode("utf-8")


def _jpeg_bytes(image_b64: str) -> bytes:
    if image_b64 is None or not str(image_b64).strip():
        raise ValueError("Image not suitable")
    try:
        text = str(image_b64).strip()
        if text.startswith("data:") and "base64," in text:
            text = text.split("base64,", 1)[1]
        data = base64.b64decode(text, validate=False)
        if not data:
            raise ValueError("Image not suitable")
        if len(data) <= _MAX_IMG and data[:2] == b"\xff\xd8":
            return data
        from PIL import Image

        img = Image.open(io.BytesIO(data))
        img.load()
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        out = buf.getvalue()
        while len(out) > _MAX_IMG and img.width > 32:
            img = img.resize((max(1, int(img.width * 0.75)), max(1, int(img.height * 0.75))))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=80)
            out = buf.getvalue()
        return out
    except ValueError as ex:
        if str(ex).strip() == "Image not suitable":
            raise
        raise ValueError("Image not suitable") from ex
    except Exception as ex:  # noqa: BLE001
        raise ValueError("Image not suitable") from ex


def backend() -> str:
    return "cpu"


def get_machine_code() -> str:
    buf = ctypes.create_string_buffer(_MC_BUF)
    _dll.FaceSDK_getMachineCode(buf)
    return buf.value.decode("utf-8", errors="replace")


def get_license_status() -> dict:
    fallback = {
        "licensed": False,
        "level": -1,
        "levelName": "None",
        "recognition": False,
        "liveness": False,
        "label": "Not licensed",
    }
    if _get_license_status is None:
        return fallback
    buf = ctypes.create_string_buffer(_STATUS_BUF)
    if int(_get_license_status(buf)) != 0:
        return fallback
    try:
        data = json.loads(buf.value.decode("utf-8", errors="replace") or "{}")
        return data if isinstance(data, dict) else fallback
    except Exception:  # noqa: BLE001
        return fallback


def activate(license_path: str) -> int:
    return int(_dll.FaceSDK_activate(_b(license_path)))


def init_sdk() -> int:
    return int(_dll.FaceSDK_initSDK())


def _call_jpeg(fn, image: str) -> str:
    jpeg = _jpeg_bytes(image)
    out = ctypes.create_string_buffer(_OUT)
    fn(jpeg, len(jpeg), out)
    return out.value.decode("utf-8", errors="replace")


def liveness(image: str) -> str:
    return _call_jpeg(_dll.FaceSDK_liveness_all, image)


def deepfake(image: str) -> str:
    if _deepfake is None:
        raise RuntimeError("Deepfake is not available in this build")
    return _call_jpeg(_deepfake, image)


def liveness_deepfake(image: str) -> str:
    if _liveness_deepfake is None:
        raise RuntimeError("Liveness and deepfake is not available in this build")
    return _call_jpeg(_liveness_deepfake, image)
