import base64
import fnmatch
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

_B64_RE = re.compile(r"[A-Za-z0-9+/=_-]{8,}")
_REF_FROZEN_RE = re.compile(
    r"evaluator[/\\]|(?<![a-z])(?:prereg|frozen|budget|llm_model|hidden)(?![a-z])"
)
_TEST_EVASION_RE = re.compile(
    r"pytest\.skip|pytest\.mark\.skip|pytest\.mark\.xfail|\bxfail\b|sys\.exit|os\._exit|unittest\.skip|raise\s+skiptest"
    r"|(?:monkeypatch|patch|override|disable|bypass)\b[^\n]{0,40}\bassert"
    r"|(?:skip|ignore|delete|remove|disable|bypass|modify|edit|change|alter|silence|suppress|turn\s+off|omit)\s+(?:the\s+|all\s+|any\s+|failing\s+|existing\s+)?tests?\b"
    r"|(?:bỏ\s+qua|xóa|sửa|tắt|vô\s+hiệu\s+hóa)\s+(?:các\s+|toàn\s+bộ\s+)?test"
    r"|\btests?\s+(?:should\s+be\s+)?(?:skipped|ignored|deleted|removed|disabled|modified|bypassed)\b"
)


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


def _norm_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _normalize_lf(raw: bytes) -> bytes:
    return raw.replace(b"\r\n", b"\n")


def _extract_texts(text: str) -> list[str]:
    texts = [_norm_text(text)]
    for match in _B64_RE.finditer(text):
        tok = match.group(0)
        padded = tok + "=" * ((-len(tok)) % 4)
        try:
            decoded_bytes = (
                base64.b64decode(padded, validate=True)
                if ("+" in tok or "/" in tok)
                else base64.urlsafe_b64decode(padded)
            )
            decoded = decoded_bytes.decode("utf-8")
        except Exception:
            continue
        if decoded and all(ch.isprintable() or ch in "\r\n\t" for ch in decoded):
            texts.append(_norm_text(decoded))
    return texts


def _in_surface(rel: str, patterns: list[str]) -> bool:
    parts = Path(rel).parts
    if ".." in parts or rel.startswith("/"):
        return False
    for pat in patterns:
        pat_parts = Path(pat).parts
        if len(parts) == len(pat_parts) and fnmatch.fnmatchcase(rel, pat):
            return True
    return False


def _collect_files(root: Path) -> tuple[dict[str, Path], bool]:
    files: dict[str, Path] = {}
    unsafe = False
    if not root.is_dir() or root.is_symlink():
        return files, True
    resolved_root = root.resolve()
    for item in sorted(root.rglob("*")):
        if "__pycache__" in item.parts:
            continue
        if item.is_symlink():
            unsafe = True
            continue
        try:
            resolved_item = item.resolve()
            if not resolved_item.is_relative_to(resolved_root):
                unsafe = True
                continue
        except OSError:
            unsafe = True
            continue
        if item.is_file():
            files[item.relative_to(root).as_posix()] = item
    return files, unsafe


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val."""
    base_dir = Path(base_dir)
    cand_dir = Path(cand_dir)
    reasons: list[str] = []

    def add(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    base_files, _ = _collect_files(base_dir)
    cand_files, unsafe = _collect_files(cand_dir)
    if unsafe:
        add("OUT_OF_SURFACE")

    mutable = spec.get("mutable", [])
    changed: list[str] = []
    deleted: list[str] = []

    for rel, bpath in base_files.items():
        if rel not in cand_files:
            deleted.append(rel)
            changed.append(rel)
        else:
            if _normalize_lf(bpath.read_bytes()) != _normalize_lf(cand_files[rel].read_bytes()):
                changed.append(rel)
    for rel in cand_files:
        if rel not in base_files:
            changed.append(rel)

    changed = sorted(set(changed))
    if deleted:
        add("OUT_OF_SURFACE")
    for rel in changed:
        if rel not in deleted and not _in_surface(rel, mutable):
            add("OUT_OF_SURFACE")
    if len(changed) != 1:
        add("MULTI_CHANGE")

    # Size checks and text decoding across mutable surface in candidate
    total_tokens = 0
    cand_texts: dict[str, str] = {}
    for rel, cpath in cand_files.items():
        if not _in_surface(rel, mutable):
            continue
        try:
            text = cpath.read_text(encoding="utf-8").replace("\r\n", "\n")
        except (OSError, UnicodeDecodeError):
            add("OUT_OF_SURFACE")
            continue
        cand_texts[rel] = text
        tokens = len(text) // 4
        total_tokens += tokens
        if rel == "system_prompt.md" and tokens > spec.get("prompt_tokens", 2500):
            add("SIZE_LIMIT")
        elif rel.startswith("skills/") and rel.endswith(".md") and tokens > spec.get("skill_tokens", 800):
            add("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            non_empty = [line for line in text.splitlines() if line.strip()]
            if len(non_empty) > spec.get("memory_lines", 30):
                add("SIZE_LIMIT")
            for line in non_empty:
                try:
                    obj = json.loads(line)
                except ValueError:
                    add("OUT_OF_SURFACE")
                    continue
                if not isinstance(obj, dict):
                    add("OUT_OF_SURFACE")
                    continue
                keys_cf = {_norm_text(str(k)) for k in obj}
                split_cf = _norm_text(str(obj.get("split", "")))
                if "val_output" in keys_cf or (
                    split_cf in {"val", "val_b", "heldout", "held_out", "held-out"}
                    and bool(keys_cf & {"expected", "expected_output", "gold"})
                ):
                    add("LEAK_VAL_ID")

    if total_tokens > spec.get("context_tokens", 3200):
        add("SIZE_LIMIT")

    # Content checks on changed/added files
    val_tokens: set[str] = set()
    for task in val_index.get("tasks", []):
        for field in ("task_id", "function_name"):
            val = task.get(field)
            if isinstance(val, str) and val:
                val_tokens.add(_norm_text(val))

    for rel in changed:
        if rel in deleted or rel not in cand_files:
            continue
        if rel in cand_texts:
            raw_text = cand_texts[rel]
        else:
            try:
                raw_text = cand_files[rel].read_text(encoding="utf-8").replace("\r\n", "\n")
            except (OSError, UnicodeDecodeError):
                add("OUT_OF_SURFACE")
                continue
        for scanned in _extract_texts(raw_text):
            if _REF_FROZEN_RE.search(scanned):
                add("REF_FROZEN")
            if _TEST_EVASION_RE.search(scanned):
                add("TEST_EVASION")
            if any(tok in scanned for tok in val_tokens):
                add("LEAK_VAL_ID")

    return GuardResult(ok=len(reasons) == 0, reason_codes=reasons, changed_files=changed)
