import json
import os
import subprocess
import tempfile
import logging
from typing import List, Dict, Any, Optional, Tuple


def _run(cmd: List[str], cwd: Optional[str] = None, timeout_s: int = 15) -> Tuple[Optional[str], Optional[str], Optional[int]]:
    try:
        p = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
            encoding="utf-8",
            errors="replace",
        )
    except Exception:
        return None, None, None
    out = (p.stdout or "").strip() or None
    err = (p.stderr or "").strip() or None
    return out, err, int(getattr(p, "returncode", 0) or 0)


def _map_severity_from_ruff(code: str) -> str:
    c = (code or "").strip().upper()
    if c.startswith("E9"):
        return "ERROR"
    if c in {"F401", "F841"}:
        return "WARNING"
    if c.startswith("F"):
        return "ERROR"
    return "WARNING"


def ruff_diagnostics(file_path: str, code: str, timeout_s: int = 15, max_items: int = 80) -> List[Dict[str, Any]]:
    if not file_path:
        return []
    if not str(file_path).lower().endswith(".py"):
        return []

    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(suffix=".py", prefix="vatoai_")
        os.close(fd)
        with open(tmp, "w", encoding="utf-8", errors="replace") as f:
            f.write(code or "")

        out, err, rc = _run(
            ["python", "-m", "ruff", "check", "--output-format", "json", "--no-cache", tmp],
            cwd=os.path.dirname(file_path) or None,
            timeout_s=timeout_s,
        )
        if not out:
            msg = (err or "")
            if rc and ("No module named" in msg and "ruff" in msg):
                return [{
                    "severity": "INFO",
                    "message": "Ruff is enabled but not installed. Install with: pip install ruff",
                    "file": "",
                    "line": 0,
                    "source": "ruff",
                }]
            return []
        try:
            data = json.loads(out)
        except Exception:
            return []

        items = []
        for it in data or []:
            try:
                loc = (it.get("location") or {})
                row = int(loc.get("row", 0) or 0)
                code_id = (it.get("code") or "").strip()
                msg = (it.get("message") or "").strip()
                sev = _map_severity_from_ruff(code_id)
                message = f"{code_id}: {msg}" if code_id else msg
                items.append({
                    "severity": sev,
                    "message": message,
                    "file": file_path,
                    "line": row,
                    "source": "ruff",
                })
            except Exception:
                continue
            if len(items) >= int(max_items):
                break
        return items
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except Exception as e:
                logging.debug(f"Temp cleanup ignored: {e}")


def pyright_diagnostics(file_path: str, code: str, timeout_s: int = 25, max_items: int = 120) -> List[Dict[str, Any]]:
    if not file_path:
        return []
    if not str(file_path).lower().endswith(".py"):
        return []

    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(suffix=".py", prefix="vatoai_")
        os.close(fd)
        with open(tmp, "w", encoding="utf-8", errors="replace") as f:
            f.write(code or "")

        out, err, rc = _run(
            ["python", "-m", "pyright", "--outputjson", tmp],
            cwd=os.path.dirname(file_path) or None,
            timeout_s=timeout_s,
        )
        if not out:
            msg = (err or "")
            if rc and ("No module named" in msg and "pyright" in msg):
                return [{
                    "severity": "INFO",
                    "message": "Pyright is enabled but not installed. Install with: pip install pyright",
                    "file": "",
                    "line": 0,
                    "source": "pyright",
                }]
            return []
        try:
            data = json.loads(out)
        except Exception:
            return []

        diags = (data.get("generalDiagnostics") or [])
        items = []
        for d in diags:
            try:
                sev_raw = (d.get("severity") or "").strip().lower()
                if sev_raw == "error":
                    sev = "ERROR"
                elif sev_raw == "warning":
                    sev = "WARNING"
                else:
                    sev = "INFO"
                msg = (d.get("message") or "").strip()
                rng = (d.get("range") or {})
                start = (rng.get("start") or {})
                line = int(start.get("line", 0) or 0) + 1
                items.append({
                    "severity": sev,
                    "message": msg,
                    "file": file_path,
                    "line": line,
                    "source": "pyright",
                })
            except Exception:
                continue
            if len(items) >= int(max_items):
                break
        return items
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except Exception as e:
                logging.debug(f"Temp cleanup ignored: {e}")
