"""Local terminal tools: executables found on PATH, small local stores, pure renderers.

Each adapter either does the real thing (runs the executable, reads the real file,
computes from its inputs) or raises ToolStateError with an honest status:

- ``unavailable``: the executable it needs is not on PATH;
- ``unconfigured``: a setting it needs is missing;
- ``offline``: the thing it talks to is not there (no MPRIS player, no gRPC server);
- ``error``: it ran and failed.

Network-backed tools live in ``public_tools.py``.
"""

from __future__ import annotations

import ast
import colorsys
import csv
import json
import logging
import math
import operator
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ascend.domain.models import (
    BibliographyDocument,
    ColorAnalysis,
    GrpcInspection,
    MathCalculationResult,
    MediaPlayerStatus,
    NetworkDevice,
    SpeciesIdentification,
    TimerStatus,
    VisidataSheetInfo,
    WatsonTimeEntry,
)

log = logging.getLogger(__name__)

MAX_OUTPUT_BYTES = 1_000_000
PROC_ARP = Path("/proc/net/arp")


class ToolStateError(RuntimeError):
    """A tool could not produce a real result; ``status`` says why."""

    def __init__(self, status: str, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def require_executable(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise ToolStateError("unavailable", f"'{name}' not found on PATH")
    return path


def run_command(
    args: list[str], timeout: float, ok_codes: tuple[int, ...] = (0,)
) -> subprocess.CompletedProcess[str]:
    """Run an external command with a timeout, bounded output and an exit-code check."""
    log.info("tool command: %s", " ".join(args[:3]))
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError as exc:
        raise ToolStateError("unavailable", f"'{args[0]}' not found") from exc
    except subprocess.TimeoutExpired as exc:
        raise ToolStateError("error", f"'{args[0]}' timed out after {timeout:.0f}s") from exc
    proc.stdout = (proc.stdout or "")[:MAX_OUTPUT_BYTES]
    proc.stderr = (proc.stderr or "")[:MAX_OUTPUT_BYTES]
    if proc.returncode not in ok_codes:
        detail = (proc.stderr or proc.stdout).strip().splitlines()
        message = detail[-1] if detail else f"exit code {proc.returncode}"
        raise ToolStateError("error", f"{Path(args[0]).name}: {message}")
    return proc


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, default=str, indent=1)
    os.replace(tmp, path)


# --- netscanner: kernel neighbour table ---


class NetworkScannerAdapter:
    """Lists neighbours from the kernel ARP/NDP table (``ip neigh``, ``arp -an`` or /proc).

    No probing and no port scan: only hosts this machine has recently talked to appear.
    """

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout

    def scan_subnet(self) -> list[NetworkDevice]:
        if shutil.which("ip"):
            proc = run_command(["ip", "-j", "neigh", "show"], self.timeout)
            return parse_ip_neigh_json(proc.stdout)
        if shutil.which("arp"):
            proc = run_command(["arp", "-an"], self.timeout)
            return parse_arp_an(proc.stdout)
        if PROC_ARP.exists():
            return parse_proc_arp(PROC_ARP.read_text(encoding="utf-8"))
        raise ToolStateError("unavailable", "neither 'ip' nor 'arp' found and no /proc/net/arp")


def parse_ip_neigh_json(text: str) -> list[NetworkDevice]:
    devices = []
    for row in json.loads(text or "[]"):
        mac = row.get("lladdr")
        if not mac:  # FAILED / INCOMPLETE entries have no link-layer address
            continue
        state = row.get("state") or []
        devices.append(
            NetworkDevice(
                ip=row["dst"],
                mac=mac,
                interface=row.get("dev"),
                state=",".join(state).lower() if isinstance(state, list) else str(state),
                source="ip neigh",
            )
        )
    return devices


_ARP_LINE = re.compile(r"\((?P<ip>[^)]+)\) at (?P<mac>[0-9a-fA-F:]{11,17})(?:.* on (?P<dev>\S+))?")


def parse_arp_an(text: str) -> list[NetworkDevice]:
    devices = []
    for line in text.splitlines():
        match = _ARP_LINE.search(line)
        if match:
            devices.append(
                NetworkDevice(
                    ip=match["ip"], mac=match["mac"], interface=match["dev"], source="arp -an"
                )
            )
    return devices


def parse_proc_arp(text: str) -> list[NetworkDevice]:
    devices = []
    for line in text.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 6 and parts[3] != "00:00:00:00:00:00":
            devices.append(
                NetworkDevice(ip=parts[0], mac=parts[3], interface=parts[5], source="/proc/net/arp")
            )
    return devices


# --- media: MPRIS via playerctl ---

MEDIA_ACTIONS = ("play", "pause", "play-pause", "next", "previous", "stop")
_PLAYERCTL_FORMAT = (
    "{{playerName}}\t{{lc(status)}}\t{{xesam:title}}\t{{xesam:artist}}\t"
    "{{xesam:album}}\t{{mpris:length}}\t{{position}}"
)


class MediaPlayerAdapter:
    """Controls whichever MPRIS player is running (Deezer desktop, Spotify, mpv...)."""

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout

    def _playerctl(self, *args: str) -> subprocess.CompletedProcess[str]:
        exe = require_executable("playerctl")
        return run_command([exe, *args], self.timeout, ok_codes=(0, 1))

    def get_status(self) -> MediaPlayerStatus:
        proc = self._playerctl("metadata", "--format", _PLAYERCTL_FORMAT)
        if proc.returncode != 0:
            if "no player" in (proc.stderr + proc.stdout).lower():
                return MediaPlayerStatus(status="no_player")
            raise ToolStateError("error", f"playerctl: {proc.stderr.strip() or 'failed'}")
        return parse_playerctl_metadata(proc.stdout)

    def control(self, action: str) -> MediaPlayerStatus:
        if action not in MEDIA_ACTIONS:
            raise ValueError(f"unknown media action '{action}'; use one of {MEDIA_ACTIONS}")
        self._check(self._playerctl(action))
        return self.get_status()

    def open_uri(self, uri: str) -> MediaPlayerStatus:
        self._check(self._playerctl("open", uri))
        return self.get_status()

    @staticmethod
    def _check(proc: subprocess.CompletedProcess[str]) -> None:
        if proc.returncode != 0:
            message = (proc.stderr or proc.stdout).strip() or "playerctl failed"
            status = "offline" if "no player" in message.lower() else "error"
            raise ToolStateError(status, message)


def parse_playerctl_metadata(text: str) -> MediaPlayerStatus:
    parts = (text.rstrip("\n").split("\t") + [""] * 7)[:7]
    player, status, title, artist, album, length_us, position_us = parts

    def seconds(value: str) -> int:
        return int(value) // 1_000_000 if value.strip().isdigit() else 0

    return MediaPlayerStatus(
        status=status or "unknown",
        player=player or None,
        track_title=title,
        artist=artist,
        album=album,
        duration_sec=seconds(length_us),
        position_sec=seconds(position_us),
    )


# --- gRPC: grpcurl reflection ---


class GrpcClientAdapter:
    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout

    def inspect_endpoint(self, endpoint: str, plaintext: bool = True) -> GrpcInspection:
        exe = require_executable("grpcurl")
        args = [exe, "-max-time", str(int(self.timeout))]
        if plaintext:
            args.append("-plaintext")
        proc = run_command([*args, endpoint, "list"], self.timeout + 5, ok_codes=tuple(range(256)))
        if proc.returncode == 0:
            services = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
            return GrpcInspection(
                endpoint=endpoint,
                status="connected",
                plaintext=plaintext,
                reflection_enabled=True,
                services=services,
            )
        message = (proc.stderr or proc.stdout).strip()
        if "does not support the reflection api" in message.lower():
            return GrpcInspection(
                endpoint=endpoint, status="connected", plaintext=plaintext, reflection_enabled=False
            )
        raise ToolStateError("offline", f"grpcurl: {message or f'exit {proc.returncode}'}")


# --- timer: a real stored countdown ---


class TimerStore:
    """One study timer persisted on disk; status is computed from the wall clock."""

    def __init__(self, path: Path):
        self.path = path

    def start(self, minutes: int, label: str = "study") -> TimerStatus:
        if not 1 <= minutes <= 24 * 60:
            raise ValueError("minutes must be between 1 and 1440")
        started = datetime.now(UTC)
        _write_json_atomic(
            self.path, {"label": label, "minutes": minutes, "started_at": started.isoformat()}
        )
        return self._status(label, minutes, started)

    def status(self) -> TimerStatus | None:
        if not self.path.exists():
            return None
        data = json.loads(self.path.read_text(encoding="utf-8"))
        started = datetime.fromisoformat(data["started_at"])
        return self._status(data["label"], int(data["minutes"]), started)

    @staticmethod
    def _status(label: str, minutes: int, started: datetime) -> TimerStatus:
        ends = started + timedelta(minutes=minutes)
        remaining = max(0, int((ends - datetime.now(UTC)).total_seconds()))
        return TimerStatus(
            label=label,
            minutes=minutes,
            started_at=started,
            ends_at=ends,
            remaining_sec=remaining,
            finished=remaining == 0,
        )


# --- watson-style time log: local JSON store ---


class TimeLogStore:
    """Work log persisted as JSON under the Ascend home (atomic writes)."""

    def __init__(self, path: Path):
        self.path = path

    def list_entries(self) -> list[WatsonTimeEntry]:
        if not self.path.exists():
            return []
        rows = json.loads(self.path.read_text(encoding="utf-8"))
        return [WatsonTimeEntry.model_validate(row) for row in rows]

    def log_time(self, project: str, minutes: int, tags: list[str]) -> WatsonTimeEntry:
        if not project.strip():
            raise ValueError("project is required")
        if minutes <= 0:
            raise ValueError("minutes must be positive")
        entry = WatsonTimeEntry(
            project=project.strip(),
            duration_minutes=minutes,
            tags=tags,
            started_at=datetime.now(UTC) - timedelta(minutes=minutes),
        )
        entries = [*self.list_entries(), entry]
        _write_json_atomic(self.path, [e.model_dump(mode="json") for e in entries])
        return entry


# --- math: qalc or a safe AST evaluator ---

_BIN_OPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type[ast.unaryop], Callable[[Any], Any]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_FUNCS: dict[str, Callable[..., Any]] = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "log": math.log,
    "ln": math.log,
    "log10": math.log10,
    "log2": math.log2,
    "exp": math.exp,
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
    "factorial": math.factorial,
}
_CONSTS = {"pi": math.pi, "e": math.e, "tau": math.tau}


def safe_eval(expression: str) -> float | int:
    """Evaluate arithmetic without eval(): numbers, + - * / // % ** ^, math functions."""
    try:
        tree = ast.parse(expression.replace("^", "**"), mode="eval")
    except SyntaxError as exc:
        raise ValueError(
            f"cannot parse '{expression}' (install qalc for units and conversions)"
        ) from exc
    value = _eval_node(tree.body)
    if not isinstance(value, int | float):
        raise ValueError(f"'{expression}' did not evaluate to a number")
    return value


def _eval_node(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left, right = _eval_node(node.left), _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 1000 or abs(left) > 1e100):
            raise ValueError("exponent too large")
        try:
            return _BIN_OPS[type(node.op)](left, right)
        except ZeroDivisionError as exc:
            raise ValueError("division by zero") from exc
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCS
        and not node.keywords
    ):
        args = [_eval_node(arg) for arg in node.args]
        if node.func.id == "factorial" and (args and args[0] > 1000):
            raise ValueError("factorial argument too large")
        try:
            return _FUNCS[node.func.id](*args)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{node.func.id}: {exc}") from exc
    name = node.id if isinstance(node, ast.Name) else type(node).__name__
    raise ValueError(f"unsupported element '{name}' (install qalc for units and conversions)")


def _format_number(value: float | int) -> str:
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    if isinstance(value, float):
        return format(value, ".12g")
    return str(value)


class QalculateMathAdapter:
    """Uses ``qalc`` when installed (units, currencies, symbolic); else safe arithmetic."""

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout

    def calculate(self, expression: str) -> MathCalculationResult:
        if not expression.strip():
            raise ValueError("expression is empty")
        exe = shutil.which("qalc")
        if exe:
            proc = run_command([exe, "-t", expression], self.timeout)
            result = proc.stdout.strip()
            if not result:
                raise ToolStateError("error", "qalc returned no result")
            return MathCalculationResult(expression=expression, result=result, engine="qalc")
        value = safe_eval(expression)
        return MathCalculationResult(
            expression=expression, result=_format_number(value), engine="builtin"
        )


# --- bibliography: .bib file or papis ---


class PapisBibliographyManager:
    def __init__(self, bib_path: Path | None, timeout: float = 15.0):
        self.bib_path = bib_path
        self.timeout = timeout

    def list_papers(self) -> list[BibliographyDocument]:
        if self.bib_path:
            path = self.bib_path.expanduser()
            if not path.is_file():
                raise ToolStateError("error", f"bibliography file not found: {path}")
            return parse_bibtex(path.read_text(encoding="utf-8"), source=str(path))
        exe = shutil.which("papis")
        if exe:
            proc = run_command([exe, "export", "--all", "--format", "json"], self.timeout)
            return parse_papis_json(proc.stdout)
        raise ToolStateError(
            "unconfigured", "set ASCEND_BIBLIOGRAPHY_PATH to a .bib file, or install papis"
        )


def _strip_braces(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("{", "").replace("}", "")).strip()


def _read_value(text: str, i: int) -> tuple[str, int]:
    """Read one BibTeX field value starting at text[i]; returns (value, next index)."""
    if text[i] == "{":
        depth, j = 0, i
        while j < len(text):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    return text[i + 1 : j], j + 1
            j += 1
        raise ValueError("unbalanced braces in .bib file")
    if text[i] == '"':
        j = i + 1
        depth = 0
        while j < len(text) and not (text[j] == '"' and depth == 0):
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            j += 1
        return text[i + 1 : j], j + 1
    match = re.match(r"[^,}\s]+", text[i:])
    token = match.group(0) if match else ""
    return token, i + len(token)


def _entry_body(text: str, open_brace: int) -> tuple[str, int]:
    depth = 0
    for j in range(open_brace, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace + 1 : j], j + 1
    raise ValueError("unterminated entry in .bib file")


def parse_bibtex(text: str, source: str = "") -> list[BibliographyDocument]:
    docs: list[BibliographyDocument] = []
    pos = 0
    for match in re.finditer(r"@(\w+)\s*\{", text):
        if match.start() < pos:
            continue
        kind = match.group(1).lower()
        body, pos = _entry_body(text, match.end() - 1)
        if kind in ("comment", "string", "preamble"):
            continue
        key, _, rest = body.partition(",")
        fields: dict[str, str] = {}
        i = 0
        while i < len(rest):
            field = re.match(r"\s*,?\s*([\w-]+)\s*=\s*", rest[i:])
            if not field:
                break
            i += field.end()
            value, i = _read_value(rest, i)
            fields[field.group(1).lower()] = _strip_braces(value)
        year_match = re.search(r"\d{4}", fields.get("year", ""))
        keywords = fields.get("keywords", "")
        docs.append(
            BibliographyDocument(
                key=key.strip(),
                title=fields.get("title", key.strip()),
                author=fields.get("author", ""),
                year=int(year_match.group(0)) if year_match else None,
                doi=fields.get("doi") or None,
                tags=[t.strip() for t in re.split(r"[,;]", keywords) if t.strip()],
                source=source,
            )
        )
    return docs


def parse_papis_json(text: str) -> list[BibliographyDocument]:
    docs = []
    for row in json.loads(text or "[]"):
        tags = row.get("tags") or []
        if isinstance(tags, str):
            tags = [t for t in re.split(r"[,\s]+", tags) if t]
        author = row.get("author") or ""
        if isinstance(author, list):
            author = " and ".join(str(a) for a in author)
        year_match = re.search(r"\d{4}", str(row.get("year", "")))
        docs.append(
            BibliographyDocument(
                key=str(row.get("ref", "")),
                title=str(row.get("title", "")),
                author=str(author),
                year=int(year_match.group(0)) if year_match else None,
                doi=row.get("doi") or None,
                tags=[str(t) for t in tags],
                source="papis",
            )
        )
    return docs


# --- birds: BirdNET-Analyzer ---


class BirdaAudioIdentifier:
    """Runs BirdNET-Analyzer (``birdnet-analyze``) on a recording and reads its CSV."""

    def __init__(self, command: str = "birdnet-analyze", timeout: float = 600.0):
        self.command = command
        self.timeout = timeout

    def identify_audio(self, audio_path: str) -> SpeciesIdentification:
        exe = require_executable(self.command)
        audio = Path(audio_path).expanduser()
        if not audio.is_file():
            raise FileNotFoundError(f"no such audio file: {audio}")
        with tempfile.TemporaryDirectory(prefix="ascend-birdnet-") as out:
            run_command([exe, str(audio), "-o", out, "--rtype", "csv"], self.timeout)
            rows: list[dict[str, str]] = []
            for csv_path in Path(out).rglob("*.csv"):
                with csv_path.open(encoding="utf-8") as handle:
                    rows.extend(csv.DictReader(handle))
        return summarize_birdnet_rows(str(audio), rows)


def summarize_birdnet_rows(audio: str, rows: list[dict[str, str]]) -> SpeciesIdentification:
    detections = [r for r in rows if r.get("Scientific name")]
    if not detections:
        return SpeciesIdentification(audio_file=audio, detections=0)
    best = max(detections, key=lambda r: float(r.get("Confidence") or 0))
    return SpeciesIdentification(
        audio_file=audio,
        species_name=best["Scientific name"],
        common_name=best.get("Common name") or None,
        confidence_pct=round(float(best.get("Confidence") or 0) * 100, 1),
        start_s=float(best["Start (s)"]) if best.get("Start (s)") else None,
        end_s=float(best["End (s)"]) if best.get("End (s)") else None,
        detections=len(detections),
    )


# --- dataset inspection ---


class VisidataInspector:
    """Counts rows and columns of a local CSV/TSV/JSON/JSONL file."""

    def inspect_dataset(self, source_path: str) -> VisidataSheetInfo:
        path = Path(source_path).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"no such file: {path}")
        suffix = path.suffix.lower()
        if suffix in (".csv", ".tsv", ".txt"):
            return self._delimited(path, suffix)
        if suffix == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                raise ValueError("JSON dataset must be a list of records")
            return VisidataSheetInfo(
                source_name=str(path),
                row_count=len(data),
                column_names=_record_keys(data),
                format="json",
            )
        if suffix in (".jsonl", ".ndjson"):
            records = [
                json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            return VisidataSheetInfo(
                source_name=str(path),
                row_count=len(records),
                column_names=_record_keys(records),
                format="jsonl",
            )
        raise ValueError(f"unsupported dataset format '{suffix}' (csv, tsv, json, jsonl)")

    @staticmethod
    def _delimited(path: Path, suffix: str) -> VisidataSheetInfo:
        with path.open(encoding="utf-8", newline="") as handle:
            sample = handle.read(65536)
            handle.seek(0)
            try:
                dialect: Any = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            except csv.Error:
                dialect = csv.excel_tab if suffix == ".tsv" else csv.excel
            reader = csv.reader(handle, dialect)
            header = next(reader, [])
            rows = sum(1 for row in reader if row)
        return VisidataSheetInfo(
            source_name=str(path),
            row_count=rows,
            column_names=header,
            format="tsv" if dialect.delimiter == "\t" else "csv",
        )


def _record_keys(records: list[Any]) -> list[str]:
    keys: dict[str, None] = {}
    for record in records:
        if isinstance(record, dict):
            keys.update(dict.fromkeys(record))
    return list(keys)


# --- pure renderers (compute only from their inputs) ---


class MandelbrotGenerator:
    """cli-mandelbrot: Terminal ASCII Mandelbrot fractal generator."""

    def render_mandelbrot(self, width: int = 40, height: int = 15) -> str:
        lines = []
        for y in range(height):
            line = ""
            for x in range(width):
                c = complex(-2.0 + (x / width) * 3.0, -1.2 + (y / height) * 2.4)
                z: complex = 0 + 0j
                n = 0
                while abs(z) <= 2 and n < 20:
                    z = z * z + c
                    n += 1
                chars = " .:-=+#%@"
                line += chars[n % len(chars)]
            lines.append(line)
        return "\n".join(lines)


class SparklineGenerator:
    """sparkly-cli: Unicode sparkline generator."""

    SPARK_CHARS = " ▂▃▄▅▆▇█"

    def generate(self, numbers: list[float]) -> str:
        if not numbers:
            return ""
        min_n = min(numbers)
        max_n = max(numbers)
        diff = max_n - min_n or 1.0

        res = ""
        for n in numbers:
            idx = int(((n - min_n) / diff) * (len(self.SPARK_CHARS) - 1))
            res += self.SPARK_CHARS[idx]
        return res


class PastelColorManipulator:
    """pastel: Color analysis and conversion."""

    def analyze_hex(self, hex_code: str) -> ColorAnalysis:
        clean = hex_code.strip().lstrip("#")
        if len(clean) == 3:
            clean = "".join(ch * 2 for ch in clean)
        if not re.fullmatch(r"[0-9a-fA-F]{6}", clean):
            raise ValueError(f"'{hex_code}' is not a hex color (#rgb or #rrggbb)")
        clean = clean.lower()
        r = int(clean[0:2], 16)
        g = int(clean[2:4], 16)
        b = int(clean[4:6], 16)

        h, lightness, sat = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
        return ColorAnalysis(
            hex_code=f"#{clean}",
            rgb=(r, g, b),
            hsl=(round(h * 360), round(sat * 100), round(lightness * 100)),
            name="custom",
        )


class LowchartsRenderer:
    """lowcharts: Low-resolution Unicode bar charts."""

    def render_barchart(self, values: list[float]) -> str:
        lines = []
        max_val = max((abs(v) for v in values), default=0.0) or 1.0
        for idx, v in enumerate(values, 1):
            length = int((max(v, 0.0) / max_val) * 24)
            bar = "█" * length
            lines.append(f" Item {idx:<2}: {bar:<24} ({v})")
        return "\n".join(lines)
