import math

from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ."""
    if not isinstance(base, list) or not isinstance(cand, list) or not isinstance(lock, dict):
        raise EvidenceError("Đầu vào bằng chứng không đúng kiểu")
    lock_tasks = lock.get("tasks")
    if not isinstance(lock_tasks, dict) or not lock_tasks:
        raise EvidenceError("Khóa thiếu danh sách tác vụ")

    expected_ids = set(lock_tasks.keys())
    if len(base) != len(expected_ids) or len(cand) != len(expected_ids):
        raise EvidenceError("Số lượng dòng trace không khớp danh sách tác vụ đã khóa")

    by_branch: dict[str, dict[str, TraceRow]] = {}
    shared_meta: set[tuple] = set()

    for label, rows, expected_ver, hash_key in (
        ("base", base, "v0", "base_hash"),
        ("cand", cand, "v1", "cand_hash"),
    ):
        expected_cfg = lock.get(hash_key)
        seen: dict[str, TraceRow] = {}
        for raw in rows:
            if not isinstance(raw, dict):
                raise EvidenceError("Dòng trace không phải đối tượng JSON")
            try:
                trace = TraceRow.from_dict(raw)
            except (ValueError, TypeError, KeyError) as exc:
                raise EvidenceError(f"Trace sai schema: {exc}") from exc
            if trace.task_id in seen:
                raise EvidenceError(f"Trùng task_id trong nhánh {label}: {trace.task_id}")
            if trace.task_id not in lock_tasks:
                raise EvidenceError(f"task_id ngoài khóa trong nhánh {label}: {trace.task_id}")
            if trace.split != "val":
                raise EvidenceError(f"Sai split: {trace.split}")
            if trace.version != expected_ver:
                raise EvidenceError(f"Sai version ở nhánh {label}: {trace.version}")
            if trace.config_hash != expected_cfg:
                raise EvidenceError(f"config_hash không khớp khóa ở nhánh {label}")
            meta = lock_tasks[trace.task_id]
            if (
                trace.task_hash != meta.get("sha256")
                or trace.family != meta.get("family")
                or trace.protected is not meta.get("protected")
            ):
                raise EvidenceError(f"Metadata tác vụ không khớp khóa: {trace.task_id}")
            if (
                trace.evaluator_hash != lock.get("evaluator_hash")
                or trace.budget_hash != lock.get("budget_hash")
                or trace.lock_hash != lock.get("lock_hash")
            ):
                raise EvidenceError(f"Hash evaluator/budget/lock không khớp: {trace.task_id}")
            call_ids = trace.usage.get("call_ids")
            if (
                not isinstance(call_ids, list)
                or not 1 <= len(call_ids) <= 3
                or not all(isinstance(cid, str) and cid for cid in call_ids)
                or len(set(call_ids)) != len(call_ids)
            ):
                raise EvidenceError(f"usage.call_ids không hợp lệ: {trace.task_id}")
            if isinstance(trace.pair_order, bool) or not isinstance(trace.pair_order, int):
                raise EvidenceError(f"pair_order không hợp lệ: {trace.task_id}")
            shared_meta.add((trace.mode, trace.model, trace.seed, trace.run_id))
            seen[trace.task_id] = trace

        if set(seen.keys()) != expected_ids:
            raise EvidenceError(f"Thiếu tác vụ trong nhánh {label}")
        by_branch[label] = seen

    if len(shared_meta) != 1:
        raise EvidenceError("Hai nhánh không cùng điều kiện (mode, model, seed, run_id)")

    for i, task_id in enumerate(sorted(expected_ids)):
        order0 = by_branch["base"][task_id].pair_order
        order1 = by_branch["cand"][task_id].pair_order
        expected0, expected1 = (2 * i, 2 * i + 1) if i % 2 == 0 else (2 * i + 1, 2 * i)
        if order0 != expected0 or order1 != expected1:
            raise EvidenceError(f"Sai thứ tự xen kẽ pair_order tại {task_id}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp."""
    base_map = {row["task_id"]: row for row in base}
    cand_map = {row["task_id"]: row for row in cand}
    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []
    for task_id in sorted(base_map):
        r0 = base_map[task_id]
        r1 = cand_map[task_id]
        p0 = bool(r0["passed"])
        p1 = bool(r1["passed"])
        is_prot = task_id in protected
        if p0 and p1:
            n11 += 1
        elif not p0 and p1:
            b += 1
            flips.append({"task_id": task_id, "family": r0["family"], "direction": "b", "protected": is_prot})
        elif p0 and not p1:
            c += 1
            if is_prot:
                c_protected += 1
            flips.append({"task_id": task_id, "family": r0["family"], "direction": "c", "protected": is_prot})
        else:
            n00 += 1
    return {
        "n11": n11,
        "b": b,
        "c": c,
        "n00": n00,
        "c_protected": c_protected,
        "flips": flips,
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía."""
    if (
        isinstance(b, bool)
        or isinstance(c, bool)
        or not isinstance(b, int)
        or not isinstance(c, int)
        or b < 0
        or c < 0
    ):
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    tail = math.ldexp(sum(math.comb(m, i) for i in range(k + 1)), -m)
    return min(1.0, 2.0 * tail)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do."""
    reasons: list[str] = []
    net_gain = stats["b"] - stats["c"]
    if net_gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng {net_gain} < ngưỡng {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng {stats['c']} > ngưỡng {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(
            f"Hồi quy tác vụ protected {stats['c_protected']} > ngưỡng {prereg['max_protected_broken']}"
        )
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Lỗi nghiêm trọng {stats['critical']} > ngưỡng {prereg['max_critical']}")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Tăng token {stats['token_increase_pct']:.2f}% > ngưỡng {prereg['max_token_increase_pct']}%"
        )
    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"p-value {stats['p_value']:.4f} > alpha {prereg['alpha']}")
    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []
