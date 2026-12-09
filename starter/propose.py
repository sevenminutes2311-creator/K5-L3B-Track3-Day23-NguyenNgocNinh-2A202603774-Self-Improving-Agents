import json
import shutil
from pathlib import Path, PurePosixPath

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if any(not isinstance(cluster, dict) or cluster.get("split") != "dev" for cluster in clusters):
        raise ValueError("Proposer chỉ nhận cụm dev")
    limit = max(0, min(3, int(max_cards)))
    cards = []
    for cluster in clusters[:limit]:
        events = []
        for item in cluster.get("evidence") or []:
            if not isinstance(item, dict) or item.get("split", "dev") != "dev":
                raise ValueError("Evidence ngoài dev")
            event = item.get("event") or {}
            events.append({key: event[key] for key in EVENT_KEYS if key in event})
        cards.append({"key": cluster["key"], "count": len(cluster.get("task_ids") or []), "events": events})
    payload = {"split": "dev", "cards": cards, "config": _config(Path(config_dir))}
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True)}]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError("Thư mục ứng viên đã tồn tại")
    target = PurePosixPath(proposal.target_file)
    if target.is_absolute() or any(part in ("", ".", "..") for part in target.parts):
        raise ValueError("Đường dẫn đề xuất không an toàn")
    source = base_dir / target
    kind = proposal.change_type
    if kind == "edit_prompt" and proposal.target_file == "system_prompt.md":
        before = _read(source)
        after = _with_newline(proposal.content)
    elif kind == "add_skill" and len(target.parts) == 2 and target.parts[0] == "skills" and target.suffix == ".md":
        if source.exists():
            raise ValueError("Skill đã tồn tại")
        before, after = "", _with_newline(proposal.content)
    elif kind == "add_memory" and proposal.target_file == "memory.jsonl":
        before = _read(source) if source.exists() else ""
        lines = [line for line in proposal.content.replace(CRLF, LF).split(LF) if line.strip()]
        if not 1 <= len(lines) <= 5 or any(not isinstance(json.loads(line), dict) for line in lines):
            raise ValueError("Memory cần từ 1 đến 5 đối tượng JSON")
        after = _with_newline(before) + LF.join(lines) + LF if before.strip() else LF.join(lines) + LF
    else:
        raise ValueError("Loại thay đổi không hợp lệ")
    if not proposal.content.strip() or after == before:
        raise ValueError("Thay đổi rỗng")
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(base_dir, out_dir)
    destination = out_dir / target
    destination.parent.mkdir(parents=True, exist_ok=True)
    with open(destination, "w", encoding="utf-8", newline=LF) as handle:
        handle.write(after)
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir


CRLF, LF = chr(13) + chr(10), chr(10)
EVENT_KEYS = ("suite", "passed", "attempt", "failed_tags")
SYSTEM_PROMPT = (
    "You improve a Python bugfix agent by editing only its instructions. The user message is JSON with "
    "split (always dev), cards (recurring failures of the current agent on dev tasks: key family:tag, "
    "count of tasks, summarized test_result events) and config (current system prompt, skills, memory). "
    "Propose exactly one change that addresses one card. Answer with one JSON object and nothing else, "
    "with exactly these keys: change_type (edit_prompt, add_skill or add_memory), target_file "
    "(system_prompt.md, skills/<name>.md or memory.jsonl), content (full new prompt, new skill text, or "
    "1-5 JSONL objects), target_cluster (a card key), hypothesis, predicted_delta_pp (number) and "
    "predicted_token_change_pct (number). Keep the change short and specific to the failure."
)


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace(CRLF, LF)


def _with_newline(text: str) -> str:
    text = text.replace(CRLF, LF)
    return text if not text or text.endswith(LF) else text + LF


def _config(config_dir: Path) -> dict:
    config = {}
    prompt = config_dir / "system_prompt.md"
    if prompt.is_file():
        config["system_prompt.md"] = _read(prompt)
    skills = config_dir / "skills"
    if skills.is_dir():
        for path in sorted(skills.glob("*.md")):
            if path.is_file() and not path.is_symlink():
                config[f"skills/{path.name}"] = _read(path)
    memory = config_dir / "memory.jsonl"
    if memory.is_file():
        config["memory.jsonl"] = _read(memory)
    return config
