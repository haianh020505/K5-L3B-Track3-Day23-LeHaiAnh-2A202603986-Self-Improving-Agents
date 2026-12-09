import shutil
import tempfile
from pathlib import Path

from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label, snapshot
from tools import lock as candidate_lock


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    """Nhận phiên bản v1, đường dẫn biên bản gate, lock và phê duyệt tường minh."""
    if approve is not True:
        raise ReleaseBlocked("Cần phê duyệt tường minh (--approve) để release")
    if version != "v1":
        raise ReleaseBlocked(f"Chỉ hỗ trợ release phiên bản v1, nhận {version!r}")

    gate_report = Path(gate_report)
    lock = Path(lock)
    workspace = lock.parent.parent
    registry = workspace / "versions"

    try:
        locked = candidate_lock.verify(workspace, lock)
        lock_file_hash = file_hash(lock)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReleaseBlocked(f"Khóa ứng viên hoặc PREREG không hợp lệ: {exc}") from exc

    try:
        report = read_json(gate_report)
    except (OSError, ValueError) as exc:
        raise ReleaseBlocked(f"Không đọc được biên bản gate: {exc}") from exc

    if (
        not isinstance(report, dict)
        or report.get("decision") != "ACCEPT"
        or report.get("exit_code") != 0
        or report.get("lock_hash") != lock_file_hash
        or report.get("cand_hash") != locked.get("cand_hash")
        or report.get("prereg_hash") != locked.get("prereg_hash")
    ):
        raise ReleaseBlocked("Biên bản gate không phải ACCEPT khớp với khóa hiện tại")

    cand_src = candidate_lock.candidate_path(workspace, locked["candidate"])
    with tempfile.TemporaryDirectory() as tmp_root:
        staged = Path(tmp_root) / version
        shutil.copytree(cand_src, staged)
        try:
            state = read_json(staged / "state.json")
            if state.get("state_schema") != 1 or state.get("trace_schema") != 1:
                raise ReleaseBlocked("Schema state của ứng viên không tương thích")
            state["memory_sha256"] = file_hash(staged / "memory.jsonl")
            write_json(staged / "state.json", state)
        except (OSError, ValueError, TypeError) as exc:
            if isinstance(exc, ReleaseBlocked):
                raise
            raise ReleaseBlocked(f"Không cập nhật được state.json: {exc}") from exc

        smoke_res = smoke(staged, workspace)
        if not isinstance(smoke_res, dict) or smoke_res.get("passed") != 3 or smoke_res.get("total") != 3:
            raise ReleaseBlocked(f"Smoke test chưa đạt 3/3: {smoke_label(smoke_res)}")

        snap_hash = tree_hash(staged)
        dest = registry / version
        if dest.exists():
            if not dest.is_dir() or dest.is_symlink() or tree_hash(dest) != snap_hash:
                raise ReleaseBlocked("Thư mục versions/v1 đã tồn tại với nội dung khác")
        else:
            shutil.copytree(staged, dest)

        write_json(registry / f"{version}.sha256.json", {"snapshot_hash": snap_hash})
        atomic_text(registry / "ACTIVE", f"{version}\n")

    return {"active": version, "smoke": smoke_label(smoke_res), "snapshot_hash": snap_hash}


def rollback(to: str, registry_dir: Path) -> dict:
    """Nhận phiên bản đích và thư mục registry, trả biên bản khôi phục."""
    registry_dir = Path(registry_dir)
    path, state = snapshot(registry_dir, to)

    smoke_res = smoke(path)
    if not isinstance(smoke_res, dict) or smoke_res.get("passed") != 3 or smoke_res.get("total") != 3:
        raise ReleaseBlocked(f"Smoke test bản khôi phục chưa đạt 3/3: {smoke_label(smoke_res)}")

    active_path = registry_dir / "ACTIVE"
    current = active_path.read_text(encoding="utf-8").strip() if active_path.is_file() else ""
    if current != to:
        atomic_text(active_path, f"{to}\n")

    return {
        "active": to,
        "smoke": smoke_label(smoke_res),
        "state_restored": True,
        "state_sha256": file_hash(path / "state.json"),
        "memory_sha256": state["memory_sha256"],
    }
