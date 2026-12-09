# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from math import comb, isfinite

from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    if not isinstance(lock, dict) or not isinstance(lock.get("tasks"), dict) or not lock["tasks"]:
        raise EvidenceError("Lock thiếu danh sách tác vụ")
    for key in ("base_hash", "cand_hash", "evaluator_hash", "budget_hash", "lock_hash"):
        if not isinstance(lock.get(key), str) or not lock[key]:
            raise EvidenceError(f"Lock thiếu {key}")
    expected_ids = set(lock["tasks"])
    identity = None
    for rows, version, config_key in ((base, "v0", "base_hash"), (cand, "v1", "cand_hash")):
        if not isinstance(rows, list):
            raise EvidenceError(f"Trace {version} không phải danh sách")
        seen: set[str] = set()
        for row in rows:
            try:
                trace = TraceRow.from_dict(row)
            except (TypeError, ValueError, KeyError, AttributeError) as exc:
                raise EvidenceError(f"Dòng trace {version} sai hợp đồng: {exc}") from exc
            if trace.task_id in seen:
                raise EvidenceError(f"Trùng task_id {trace.task_id} ở {version}")
            seen.add(trace.task_id)
            if trace.task_id not in expected_ids:
                raise EvidenceError(f"task_id {trace.task_id} không có trong lock ({version})")
            if trace.split != "val" or trace.version != version:
                raise EvidenceError(f"Sai split hoặc version ở {trace.task_id} ({version})")
            entry = lock["tasks"][trace.task_id]
            if trace.config_hash != lock[config_key]:
                raise EvidenceError(f"config_hash khác {config_key} ở {trace.task_id}")
            if (trace.task_hash != entry.get("sha256") or trace.family != entry.get("family")
                    or trace.protected != entry.get("protected")):
                raise EvidenceError(f"task_hash, family hoặc protected khác lock ở {trace.task_id}")
            for key in ("evaluator_hash", "budget_hash", "lock_hash"):
                if getattr(trace, key) != lock[key]:
                    raise EvidenceError(f"{key} khác lock ở {trace.task_id} ({version})")
            calls = trace.usage.get("call_ids")
            if (not isinstance(calls, list) or not 1 <= len(calls) <= 3
                    or any(not isinstance(call, str) or not call for call in calls) or len(set(calls)) != len(calls)):
                raise EvidenceError(f"usage.call_ids không hợp lệ ở {trace.task_id} ({version})")
            current = (trace.mode, trace.model, trace.seed, trace.run_id)
            if identity is None:
                identity = current
            elif current != identity:
                raise EvidenceError(f"Hai nhánh khác mode, model, seed hoặc run_id ở {trace.task_id}")
            if type(trace.pair_order) is not int:
                raise EvidenceError(f"pair_order không phải số nguyên ở {trace.task_id}")
        if seen != expected_ids:
            raise EvidenceError(f"Thiếu {len(expected_ids - seen)} task_id ở {version}")
    orders = {}
    for index, task_id in enumerate(sorted(expected_ids)):
        first, second = 2 * index, 2 * index + 1
        orders[("v0", task_id)] = first if index % 2 == 0 else second
        orders[("v1", task_id)] = second if index % 2 == 0 else first
    for rows in (base, cand):
        for row in rows:
            if row["pair_order"] != orders[(row["version"], row["task_id"])]:
                raise EvidenceError(f"Sai pair_order ở {row['task_id']} ({row['version']})")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    before = {row["task_id"]: row for row in base}
    after = {row["task_id"]: row for row in cand}
    if set(before) != set(after):
        raise EvidenceError("Hai nhánh khác tập task_id")
    table = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0, "flips": []}
    for task_id in sorted(before):
        old, new = bool(before[task_id]["passed"]), bool(after[task_id]["passed"])
        is_protected = task_id in protected
        if old and new:
            table["n11"] += 1
        elif not old and not new:
            table["n00"] += 1
        else:
            direction = "b" if new else "c"
            table[direction] += 1
            if direction == "c" and is_protected:
                table["c_protected"] += 1
            table["flips"].append({"task_id": task_id, "family": before[task_id].get("family"),
                                   "direction": direction, "protected": is_protected})
    return table


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if type(b) is not int or type(c) is not int or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    tail = sum(comb(m, i) for i in range(min(b, c) + 1))
    return min(1.0, 2 * tail / 2 ** m)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    for key in ("b", "c", "c_protected", "critical", "token_increase_pct", "p_value"):
        value = stats.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
            raise ValueError(f"Thống kê thiếu hoặc sai: {key}")
    gain = stats["b"] - stats["c"]
    reasons = []
    if gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b - c = {gain} nhỏ hơn min_net_gain = {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {stats['c']} vượt max_broken = {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(f"Hồi quy protected c_protected = {stats['c_protected']} vượt "
                       f"max_protected_broken = {prereg['max_protected_broken']}")
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Lỗi nghiêm trọng critical = {stats['critical']} vượt max_critical = {prereg['max_critical']}")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(f"Token tăng {stats['token_increase_pct']:.2f} % vượt "
                       f"max_token_increase_pct = {prereg['max_token_increase_pct']} %")
    if prereg.get("require_significance") is True and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"p = {stats['p_value']:.4f} lớn hơn alpha = {prereg['alpha']}")
    return ("REJECT", reasons) if reasons else ("ACCEPT", [])
