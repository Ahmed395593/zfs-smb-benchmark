"""Shared helpers for the zfs-smb-benchmark skill (stdlib only)."""
import json
import logging
import re
import sys
from pathlib import Path

NOT_COLLECTED = "NOT COLLECTED"
UNKNOWN = "UNKNOWN"

_REDACT = [
    (re.compile(r"(?i)(password|passwd|pwd|token|secret|apikey|api_key)(\s*[=:]\s*)\S+"), r"\1\2<REDACTED>"),
    (re.compile(r"(?i)(-p\s+)\S+"), r"\1<REDACTED>"),
    (re.compile(r"(?i)(/user:\S+\s+)\S+"), r"\1<REDACTED>"),
]


def redact(text: str) -> str:
    """Remove credential-looking values from text destined for logs."""
    for rx, repl in _REDACT:
        text = rx.sub(repl, text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record):
        record.msg = redact(str(record.msg))
        if record.args:
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        return True


def get_logger(name, logfile=None):
    log = logging.getLogger(name)
    if log.handlers:
        return log
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    sh = logging.StreamHandler(sys.stderr)
    sh.setFormatter(fmt)
    sh.addFilter(RedactingFilter())
    log.addHandler(sh)
    if logfile:
        Path(logfile).parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(logfile, encoding="utf-8")
        fh.setFormatter(fmt)
        fh.addFilter(RedactingFilter())
        log.addHandler(fh)
    return log


def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def save_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=False, default=str)


def size_to_mib(s):
    """'4g' -> 4096, '512m' -> 512, '1t' -> 1048576. Binary units (GiB etc)."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kmgt]?)i?b?\s*", str(s).lower())
    if not m:
        raise ValueError(f"cannot parse size: {s!r}")
    n, u = float(m.group(1)), m.group(2)
    return n * {"": 1 / 1048576, "k": 1 / 1024, "m": 1, "g": 1024, "t": 1048576}[u]


def bs_to_bytes(s):
    return int(size_to_mib(s) * 1048576)


def fnum(x, nd=3):
    return None if x is None else round(float(x), nd)
