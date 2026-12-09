import json
import re
import shutil
from pathlib import Path

from harness.proposals import Proposal, parse_proposal, write_candidate_record

_SKILL_RE = re.compile(r"^skills/[^/\\]+\.md$")


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content."""
    if isinstance(max_cards, bool) or not isinstance(max_cards, int) or max_cards < 0:
        raise ValueError("max_cards phải là số nguyên không âm")
    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Chỉ chấp nhận cụm lỗi thuộc split dev")

    limit = min(3, max_cards)
    cards = []
    for cluster in clusters[:limit]:
        summary_events = []
        for item in cluster.get("evidence", []):
            ev = item.get("event") if isinstance(item, dict) else None
            if isinstance(ev, dict):
                summary_events.append({
                    "suite": ev.get("suite"),
                    "passed": ev.get("passed"),
                    "attempt": ev.get("attempt"),
                    "failed_tags": ev.get("failed_tags", []),
                })
        cards.append({
            "key": cluster["key"],
            "count": len(cluster.get("task_ids", [])),
            "events": summary_events,
        })

    config_dir = Path(config_dir)
    config: dict[str, str] = {}
    prompt_path = config_dir / "system_prompt.md"
    if prompt_path.is_file():
        config["system_prompt.md"] = prompt_path.read_text(encoding="utf-8")
    skills_dir = config_dir / "skills"
    if skills_dir.is_dir():
        for skill in sorted(skills_dir.glob("*.md")):
            if skill.is_file():
                config[f"skills/{skill.name}"] = skill.read_text(encoding="utf-8")
    memory_path = config_dir / "memory.jsonl"
    if memory_path.is_file():
        config["memory.jsonl"] = memory_path.read_text(encoding="utf-8")

    payload = {"split": "dev", "cards": cards, "config": config}
    return [
        {
            "role": "system",
            "content": (
                "Propose exactly one configuration change as a single JSON object "
                "with keys: change_type, target_file, content, target_cluster, "
                "hypothesis, predicted_delta_pp, predicted_token_change_pct."
            ),
        },
        {
            "role": "user",
            "content": json.dumps(payload, ensure_ascii=False),
        },
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir."""
    base_dir = Path(base_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise ValueError(f"Thư mục ứng viên đã tồn tại: {out_dir}")

    kind = proposal.change_type
    target = proposal.target_file
    content = proposal.content
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Nội dung thay đổi rỗng")

    if kind == "edit_prompt":
        if target != "system_prompt.md":
            raise ValueError("edit_prompt chỉ được sửa system_prompt.md")
        before = (base_dir / target).read_text(encoding="utf-8")
        after = content if content.endswith("\n") else content + "\n"
        if before.replace("\r\n", "\n") == after.replace("\r\n", "\n"):
            raise ValueError("Thay đổi prompt rỗng")
    elif kind == "add_skill":
        if not _SKILL_RE.match(target) or ".." in Path(target).parts:
            raise ValueError("add_skill chỉ được tạo skills/<tên>.md")
        if (base_dir / target).exists():
            raise ValueError(f"Skill đã tồn tại: {target}")
        before = ""
        after = content if content.endswith("\n") else content + "\n"
    elif kind == "add_memory":
        if target != "memory.jsonl":
            raise ValueError("add_memory chỉ được nối vào memory.jsonl")
        lines = [line.strip() for line in content.strip().splitlines() if line.strip()]
        if not 1 <= len(lines) <= 5:
            raise ValueError("add_memory cần từ 1 đến 5 dòng JSON")
        for line in lines:
            if not isinstance(json.loads(line), dict):
                raise ValueError("Mỗi dòng memory phải là đối tượng JSON")
        before = (base_dir / target).read_text(encoding="utf-8")
        prefix = before if (not before or before.endswith("\n")) else before + "\n"
        after = prefix + "\n".join(lines) + "\n"
    else:
        raise ValueError(f"change_type không hợp lệ: {kind}")

    shutil.copytree(base_dir, out_dir)
    target_path = out_dir / target
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with target_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(after)
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
