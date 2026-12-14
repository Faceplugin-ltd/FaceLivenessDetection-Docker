#!/usr/bin/env python3
"""Face Liveness HTTP API — Flask + sdk.py.

Endpoints and response envelopes match
`_dropped/Face-Recognition-LivenessDetection-Windows` (liveness surface).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from flask import Flask, Response, request
from werkzeug.exceptions import HTTPException

import http_body
import license_ux
import sdk

ROOT = Path(__file__).resolve().parent
app = Flask(__name__)


def envelope(success: bool, code: int, message: str, data=None, status: int = 200):
    return Response(
        json.dumps(
            {
                "success": success,
                "code": code,
                "message": message,
                "request_id": None,
                "data": data,
            }
        ),
        status=status,
        mimetype="application/json",
    )


def sdk_json(result):
    raw = result if isinstance(result, (bytes, bytearray)) else str(result).encode()
    return Response(raw, mimetype="application/json")


def activate_checked(license_path: str) -> int:
    """Activate and require the liveness feature bit (rejects wrong-tier keys)."""
    res = sdk.activate(license_path)
    if res != 0:
        return res
    if not sdk.get_license_status().get("liveness"):
        return -1
    return 0


def require_liveness():
    """Block inference when the loaded license lacks liveness."""
    status = sdk.get_license_status()
    if status.get("liveness"):
        return None
    return envelope(
        False,
        -1,
        "Invalid license",
        {"activated": bool(status.get("licensed")), "license": status},
    )


@app.after_request
def cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


@app.route("/api/<path:_unused>", methods=["OPTIONS"])
def options(_unused):
    return Response(status=204)


@app.get("/api/health")
def health():
    return envelope(True, 0, "OK", {"status": "ok"})


@app.get("/api/machinecode")
def machinecode():
    return envelope(True, 0, "OK", {"machinecode": sdk.get_machine_code()})


@app.get("/api/licenseStatus")
def license_status():
    return envelope(True, 0, "OK", sdk.get_license_status())


@app.get("/api/backend")
def backend():
    name = sdk.backend()
    return envelope(
        True,
        0,
        "OK",
        {
            "product": "FaceLivenessSDK",
            "sdk_version": "1.0.0",
            "backend": name or "cpu",
            "lib_dir": f"lib/{name}",
        },
    )


@app.post("/api/activate")
def activate():
    raw = http_body.activate_license_bytes()
    if not raw:
        return envelope(False, -1, "Empty license", None)
    path = license_ux.save_license(ROOT, raw)
    res = activate_checked(str(path))
    mc = sdk.get_machine_code()
    status = sdk.get_license_status()
    if res != 0:
        return envelope(
            False,
            -1,
            "Invalid license",
            {"activated": False, "machinecode": mc, "license": status},
        )
    if sdk.init_sdk() != 0:
        return envelope(
            False,
            -1,
            "Invalid license",
            {"activated": False, "machinecode": mc, "license": status},
        )
    return envelope(
        True, 0, "Successfully activated", {"activated": True, "machinecode": mc}
    )


def _image_call(call):
    blocked = require_liveness()
    if blocked is not None:
        return blocked
    data = http_body.parse_body()
    image = data.get("image")
    if not image:
        return envelope(False, -19, "Image not suitable", None)
    try:
        return sdk_json(call(image))
    except RuntimeError as ex:
        return envelope(False, -19, str(ex), None)
    except ValueError as ex:
        return envelope(False, -19, str(ex) or "Image not suitable", None)


@app.post("/api/liveness")
@app.post("/api/check_liveness")
def liveness():
    return _image_call(sdk.liveness)


@app.post("/api/deepfake")
@app.post("/api/check_deepfake")
def deepfake():
    return _image_call(sdk.deepfake)


@app.post("/api/liveness_deepfake")
@app.post("/api/check_liveness_deepfake")
def liveness_deepfake():
    return _image_call(sdk.liveness_deepfake)


@app.errorhandler(HTTPException)
def http_error(ex: HTTPException):
    if ex.code == 404:
        return envelope(False, -10, "Not found", None, 404)
    return envelope(False, -19, ex.description or str(ex), None, ex.code or 500)


@app.errorhandler(Exception)
def fail(ex: Exception):
    if isinstance(ex, HTTPException):
        return http_error(ex)
    return envelope(False, -19, str(ex), None, 500)


def _require_docker_launch(example: str) -> None:
    """Refuse a plain docker run so the license binds to the host machine id."""
    if not os.path.isfile("/.dockerenv"):
        return
    ok = os.path.ismount("/etc/machine-id")
    try:
        shm = os.statvfs("/dev/shm")
        if shm.f_blocks * shm.f_frsize < 1900000 * 1024:
            ok = False
    except OSError:
        ok = False
    try:
        cap = int(Path("/proc/1/status").read_text(encoding="utf-8").split("CapEff:")[1].split()[0], 16)
        if not cap & (1 << 21):
            ok = False
    except (OSError, IndexError, ValueError):
        ok = False
    if ok:
        return
    print(
        "ERROR: Do not start this image with a plain docker run.\n"
        "That uses the container's own machine id, so the license machine code is wrong.\n\n"
        + example,
        file=sys.stderr,
    )
    raise SystemExit(1)


def main() -> None:
    _require_docker_launch(
        "docker run -d --name faceplugin-face-liveness \\\n"
        "  --shm-size=2gb --privileged \\\n"
        "  -p 8093:8093 \\\n"
        "  -v /etc/machine-id:/etc/machine-id:ro \\\n"
        "  faceplugin/face-liveness:latest"
    )
    license_ux.bootstrap(
        ROOT,
        get_machine_code=sdk.get_machine_code,
        activate=activate_checked,
        init_sdk=sdk.init_sdk,
    )
    port = int(os.environ.get("PORT", os.environ.get("FACESDK_PORT", "8093")))
    host = os.environ.get("FACESDK_BIND_HOST", "0.0.0.0")
    print("API listening on http://{0}:{1}".format(host, port))
    app.run(host=host, port=port, threaded=True)


if __name__ == "__main__":
    main()
