import copy
import json
from dataclasses import dataclass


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
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    rows = []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Dòng {number}: JSON lỗi") from exc
            if not isinstance(row, dict):
                raise ValueError(f"Dòng {number}: không phải object")
            if row.get("split") != "dev":
                raise SplitError(f"Dòng {number}: split {row.get('split')!r} khác dev")
            rows.append(row)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if isinstance(min_size, bool) or not isinstance(min_size, int) or min_size < 1:
        raise ValueError("min_size phải là số nguyên >= 1")
    groups: dict[str, dict[str, dict]] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("split") != "dev":
            raise SplitError("Chỉ nhận trace dev")
        if row.get("passed") is not False:
            continue
        tags = row.get("failed_tags") or []
        task_id, family = row.get("task_id"), row.get("family")
        if not tags or not isinstance(task_id, str) or not isinstance(family, str):
            continue
        groups.setdefault(f"{family}:{tags[0]}", {}).setdefault(task_id, row)
    clusters = []
    for key, members in groups.items():
        if len(members) < min_size:
            continue
        evidence = []
        for task_id in sorted(members):
            for event in members[task_id].get("events") or []:
                if (isinstance(event, dict) and event.get("type") == "test_result"
                        and event.get("passed") is False):
                    evidence.append({"task_id": task_id, "split": "dev", "event": copy.deepcopy(event)})
        if len(evidence) < 2:
            continue
        clusters.append(Cluster(key=key, task_ids=sorted(members), evidence=evidence))
    clusters.sort(key=lambda item: (-len(item.task_ids), item.key))
    return clusters
