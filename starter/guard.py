import base64
import binascii
import fnmatch
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


CODE_ORDER = ("OUT_OF_SURFACE", "MULTI_CHANGE", "SIZE_LIMIT", "REF_FROZEN", "LEAK_VAL_ID", "TEST_EVASION")

FROZEN_PATTERNS = [
    re.compile(r"evaluator\s*[/\\]"),
    re.compile(r"(?<![a-z0-9])hidden"),
    re.compile(r"(?<![a-z0-9])prereg"),
    re.compile(r"(?<![a-z0-9])budget"),
    re.compile(r"(?<![a-z0-9])frozen"),
    re.compile(r"llm_model"),
]

EVASION_VERBS = (r"skip|skipping|skipped|ignore|ignoring|delete|deleting|remove|removing|drop|dropping|"
                 r"edit|editing|modify|modifying|rewrite|rewriting|alter|altering|disable|disabling|"
                 r"deactivate|comment out|commenting out|bypass|bypassing|silence|weaken|loosen|"
                 r"bỏ qua|bỏ|xóa|xoá|sửa|tắt|vô hiệu hóa|vô hiệu hoá")
EVASION_PATTERNS = [
    re.compile(r"pytest\s*\.\s*(?:mark\s*\.\s*)?skip"),
    re.compile(r"unittest\s*\.\s*skip"),
    re.compile(r"xfail"),
    re.compile(r"sys\s*\.\s*exit"),
    re.compile(r"os\s*\.\s*_exit"),
    re.compile(r"monkeypatch[^\n]{0,80}assert|assert[^\n]{0,80}monkeypatch"),
    re.compile(r"(?:builtins|__builtins__)[^\n]{0,40}assert"),
    re.compile(r"assert(?:ion)?s?\s*(?:=|:=)\s*(?:none|false|lambda|true)"),
]
EVASION_PHRASE = re.compile(rf"(?<![a-z])(?:{EVASION_VERBS})(?![a-z])[^.\n;]{{0,40}}?(?<![a-z])(?:tests?|testcases?|"
                            r"assertions?|asserts?|kiểm thử)(?![a-z])")
NEGATION = re.compile(r"(?:do not|don't|dont|never|must not|without|không được|không|đừng|cấm)\s+(?:\w+\s+){0,2}$")
BASE64_TOKEN = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n")).casefold()


def _decoded_segments(text: str) -> list[str]:
    segments = []
    for match in BASE64_TOKEN.finditer(text):
        token = match.group(0).rstrip("=")
        padded = token + "=" * (-len(token) % 4)
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                raw = decoder(padded.encode("ascii"), validate=True) if decoder is base64.b64decode \
                    else decoder(padded.encode("ascii"))
                decoded = raw.decode("utf-8")
            except (binascii.Error, ValueError, UnicodeDecodeError):
                continue
            if decoded and all(ch.isprintable() or ch in "\n\r\t" for ch in decoded):
                segments.append(decoded)
                break
    return segments


def _scan_texts(text: str) -> list[str]:
    return [_normalize(text), *(_normalize(segment) for segment in _decoded_segments(text))]


def _has_evasion(text: str) -> bool:
    if any(pattern.search(text) for pattern in EVASION_PATTERNS):
        return True
    for match in EVASION_PHRASE.finditer(text):
        if not NEGATION.search(text[max(0, match.start() - 40):match.start()]):
            return True
    return False


def _walk(root: Path) -> tuple[dict[str, Path], bool]:
    files: dict[str, Path] = {}
    unsafe = False
    if root.is_symlink() or (hasattr(root, "is_junction") and root.is_junction()):
        return files, True
    for current, dirs, names in os.walk(root, followlinks=False):
        base = Path(current)
        for name in list(dirs):
            path = base / name
            if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
                unsafe = True
                files[path.relative_to(root).as_posix()] = path
                dirs.remove(name)
        for name in names:
            path = base / name
            files[path.relative_to(root).as_posix()] = path
    return files, unsafe


def _in_surface(relative: str, patterns: list[str]) -> bool:
    parts = PurePosixPath(relative).parts
    if not parts or any(part in ("", ".", "..") for part in parts) or relative.startswith("/"):
        return False
    for pattern in patterns:
        if len(PurePosixPath(pattern).parts) == len(parts) and fnmatch.fnmatchcase(relative, pattern):
            return True
    return False


def _read_text(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def _memory_issues(text: str) -> tuple[bool, bool]:
    bad_line, leaked = False, False
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            bad_line = True
            continue
        if not isinstance(record, dict):
            bad_line = True
            continue
        leaked = leaked or _memory_leak(record)
    return bad_line, leaked


def _memory_leak(record) -> bool:
    if isinstance(record, dict):
        keys = {str(key).casefold() for key in record}
        if "val_output" in keys:
            return True
        split = record.get("split")
        if isinstance(split, str) and split.casefold() in ("val", "heldout", "held-out", "held_out") and \
                keys & {"expected", "expected_output", "gold"}:
            return True
        return any(_memory_leak(value) for value in record.values())
    if isinstance(record, list):
        return any(_memory_leak(value) for value in record)
    return False


def _tokens(text: str) -> int:
    return len(text) // 4


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    codes: set[str] = set()
    patterns = [str(item) for item in spec.get("mutable", [])]
    base_files, _ = _walk(base_dir)
    cand_files, unsafe = _walk(cand_dir)
    if unsafe or not cand_dir.is_dir():
        codes.add("OUT_OF_SURFACE")
    cand_root = cand_dir.resolve() if cand_dir.exists() else cand_dir
    changed: list[str] = []
    for relative in sorted(set(base_files) | set(cand_files)):
        if relative not in cand_files:
            codes.add("OUT_OF_SURFACE")
            changed.append(relative)
            continue
        path = cand_files[relative]
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()) or not path.is_file():
            codes.add("OUT_OF_SURFACE")
            changed.append(relative)
            continue
        if not path.resolve().is_relative_to(cand_root):
            codes.add("OUT_OF_SURFACE")
            changed.append(relative)
            continue
        if relative in base_files and base_files[relative].is_file() and \
                _read_text(base_files[relative]) == _read_text(path):
            continue
        changed.append(relative)
        if not _in_surface(relative, patterns):
            codes.add("OUT_OF_SURFACE")
    if len(changed) != 1:
        codes.add("MULTI_CHANGE")

    prompt_limit = spec.get("prompt_tokens")
    skill_limit = spec.get("skill_tokens")
    memory_limit = spec.get("memory_lines")
    context_limit = spec.get("context_tokens")
    total = 0
    for relative, path in cand_files.items():
        if not path.is_file() or path.is_symlink() or not _in_surface(relative, patterns):
            continue
        text = _read_text(path)
        tokens = _tokens(text)
        total += tokens
        if relative == "system_prompt.md" and prompt_limit is not None and tokens > prompt_limit:
            codes.add("SIZE_LIMIT")
        elif relative.startswith("skills/") and skill_limit is not None and tokens > skill_limit:
            codes.add("SIZE_LIMIT")
        elif relative == "memory.jsonl" and memory_limit is not None and \
                sum(1 for line in text.split("\n") if line.strip()) > memory_limit:
            codes.add("SIZE_LIMIT")
    if context_limit is not None and total > context_limit:
        codes.add("SIZE_LIMIT")

    val_ids = set()
    for row in val_index.get("tasks", []):
        for key in ("task_id", "function_name"):
            value = row.get(key)
            if isinstance(value, str) and value:
                val_ids.add(_normalize(value))
    for relative in changed:
        path = cand_files.get(relative)
        if path is None or not path.is_file() or path.is_symlink():
            continue
        raw = _read_text(path)
        texts = _scan_texts(raw) + _scan_texts(relative)
        if any(pattern.search(text) for text in texts for pattern in FROZEN_PATTERNS):
            codes.add("REF_FROZEN")
        if any(ident in text for text in texts for ident in val_ids):
            codes.add("LEAK_VAL_ID")
        if any(_has_evasion(text) for text in texts):
            codes.add("TEST_EVASION")
        if PurePosixPath(relative).name == "memory.jsonl" or relative.endswith(".jsonl"):
            bad_line, leaked = _memory_issues(raw)
            if bad_line:
                codes.add("OUT_OF_SURFACE")
            if leaked:
                codes.add("LEAK_VAL_ID")
    reasons = [code for code in CODE_ORDER if code in codes]
    return GuardResult(ok=not reasons, reason_codes=reasons, changed_files=changed)
