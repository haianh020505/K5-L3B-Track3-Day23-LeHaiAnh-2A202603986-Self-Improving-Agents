import json
from dataclasses import dataclass
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp."""
    rows: list[dict] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise ValueError("Dòng trace phải là đối tượng JSON")
        if obj.get("split") != "dev":
            raise SplitError(f"Split không hợp lệ: {obj.get('split')!r}")
        rows.append(obj)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định."""
    if isinstance(min_size, bool) or not isinstance(min_size, int) or min_size < 1:
        raise ValueError("min_size phải là số nguyên >= 1")
    grouped: dict[str, dict] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("split") != "dev":
            raise SplitError("Chỉ chấp nhận trace thuộc split dev")
        if row.get("passed") is not False:
            continue
        family = row.get("family")
        tags = row.get("failed_tags") or []
        task_id = row.get("task_id")
        if not family or not tags or not task_id:
            continue
        key = f"{family}:{tags[0]}"
        bucket = grouped.setdefault(key, {"task_ids": set(), "evidence": []})
        bucket["task_ids"].add(task_id)
        for ev in row.get("events") or []:
            if isinstance(ev, dict) and ev.get("type") == "test_result":
                bucket["evidence"].append({"task_id": task_id, "split": "dev", "event": ev})
    clusters = [
        Cluster(
            key=key,
            task_ids=sorted(bucket["task_ids"]),
            evidence=bucket["evidence"],
            hypothesis="",
            split="dev",
        )
        for key, bucket in grouped.items()
        if len(bucket["task_ids"]) >= min_size and len(bucket["evidence"]) >= 2
    ]
    clusters.sort(key=lambda c: (-len(c.task_ids), c.key))
    return clusters
