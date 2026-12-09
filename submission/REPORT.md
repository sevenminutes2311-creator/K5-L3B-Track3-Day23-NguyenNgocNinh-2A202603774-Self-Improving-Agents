# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` cho mọi lượt (dev, propose, val theo cặp, smoke), model ghi trong trace là `qwen/qwen3-coder-30b-a3b-instruct`, provider `mock`, 0 USD, không gọi mạng. Không dùng live vì không cần cho core. Máy Windows 11, Python 3.12.7: `tools/gen_tasks.py` ghi CRLF khi sinh lại tác vụ nên preflight báo `task_hashes_ok: false` dù checksum mọi tác vụ trong repo đúng; tôi chạy lệnh với `sitecustomize` cục bộ (trong `.work/`, không nộp) đặt `Path.write_text` mặc định LF như trên Linux, không sửa tệp frozen. |
| Lý do chọn ngưỡng trước val | Chốt trước khi có ứng viên, giữ đúng ngưỡng mẫu: `min_net_gain` = 4 (b − c ≥ 4, tức +10 pp trên 40 cặp, đủ lớn so với dao động vài bài giữa các lượt đo); `max_broken` = 2 (cho phép làm hỏng tối đa 2 bài để tăng ròng không che hồi quy); `max_protected_broken` = 0 và `max_critical` = 0 (cố định); `max_token_increase_pct` = 20 (chặn cải thiện nhờ nhồi context); `require_significance` = false, alpha 0,10 (40 cặp quá ít để bắt buộc p < 0,10, nhưng vẫn báo p và CI); `smoke_required` = 3. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. Ứng viên sinh bằng `python run.py propose` từ `submission/idea.json` (`used_example: false`, `edited_by_human: false`), không sửa tay sau propose. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | da20ce27dda036720b17b3caddefd2a07856903d5b52c78aea63691f360be57e |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 17.5 pp |
| Dự đoán Δtoken | 13.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 16 / 15 / 4 / 5 |
| Hồi quy protected | 0 |
| Δpass | 27,50 pp |
| McNemar exact p | 0,0192 |
| Khoảng tin cậy 90 % | 10,00 đến 45,00 pp |
| Δtoken | 12,61 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Lesson thêm 3 câu cuối prompt v0. (1) *Chunking: keep the final partial batch; reject empty input and nonpositive size* — `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf` qua visible nhưng trượt `edge_empty`; issue.md ghi “keep the final partial batch. Reject empty input and nonpositive size”, source dùng `range(0, len(items)-size+1, size)` nên rơi batch cuối. (2) *Moving average: reject a nonpositive window or one longer than the input* — 3 tác vụ `dev-moving-average-*` trượt `edge_window`; issue.md yêu cầu từ chối window không dương và window dài hơn input. (3) *Dedupe: keep first occurrences in encounter order, even for list items* — 3 tác vụ `dev-dedupe-*` trượt `edge_order`; issue.md yêu cầu giữ lần xuất hiện đầu theo thứ tự gặp và nhận list, source dùng `sorted(set(items))`. Prompt v0 đã có quy tắc riêng cho 5 họ còn lại nhưng không có cho 3 họ này. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | **REJECT**, `python run.py gate` thoát mã 1, chạy hai lần ra cùng JSON. Lý do duy nhất: c = 4 > `max_broken` = 2. Các ngưỡng còn lại đạt: b − c = 11 ≥ `min_net_gain` = 4; c_protected = 0 = `max_protected_broken`; critical = 0 = `max_critical`; Δtoken 12,61 % ≤ `max_token_increase_pct` = 20 %; `require_significance` = false nên p = 0,0192 chỉ để báo. `versions/ACTIVE` giữ v0. |
| Δpass và Δtoken: dự đoán so với đo thật | Δpass dự đoán +17,5 pp, đo được +27,5 pp (v0 20/40 → v1 31/40), cao hơn 10 pp: tôi tưởng chỉ khoảng 2/3 bài của ba họ được sửa, thực tế chunk và dedupe 10/10 được sửa nhưng moving_average 0/5, cộng thêm 5 flip b ở họ khác. Δtoken dự đoán +13,0 %, đo được +12,61 % (466,55 → 525,40 token/tác vụ), lệch 0,4 điểm: ước lượng dựa trên tỷ lệ ~3,7 ký tự/token của trace dev v0 và độ dài lesson 226 ký tự là sát. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | 19 flip. **b = 15**: chunk 5/5 (`edge_empty`, có `val-chunk-89d0ae5397` protected), dedupe 5/5 (`edge_order`, có `val-dedupe-461eceb584` protected), và 1 bài mỗi họ merge_config (`edge_none`), normalize_name (`edge_unicode`), paginate (`edge_bounds`), parse_ts (`edge_tz`), round_money (`edge_rounding`). **c = 4**, đều không protected: `val-merge-config-49cb7a0c98` (`edge_none`), `val-normalize-name-c8e7363539` (`edge_unicode`), `val-paginate-cc75e65985` (`edge_bounds`), `val-parse-ts-4d8fba89f8` (`edge_tz`). Bốn họ có c đều có đúng 1 b bù lại (mỗi họ vẫn 4/5), và lesson không nhắc tới các họ này: nhiều khả năng prompt dài hơn làm agent đổi lời giải ở bài vốn đã có quy tắc, không phải lesson sai về nội dung. moving_average 0/5 ở cả hai nhánh (`edge_window`): câu (2) không trúng nguyên nhân (source dev dùng `range(len(items)-window)` nên thiếu cửa sổ cuối, câu của tôi chỉ nói việc từ chối đầu vào). |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | 40 cặp, mỗi họ chỉ 5 bài: một flip đổi Δpass 2,5 pp, CI 90 % bootstrap rộng [10,0; 45,0] pp. Phần tăng tập trung ở 2 họ (10/15 b), nên con số +27,5 pp phụ thuộc mạnh vào tỷ lệ họ trong val. Chỉ thử 1 ứng viên và khóa trước val nên chưa có thiên lệch chọn ứng viên; nhưng nếu giờ sửa lesson theo kết quả val (ví dụ thêm câu cho moving_average hoặc rút ngắn để giảm c) thì val không còn độc lập. Mock tất định nên không đo được dao động giữa các lượt như live (BENCHMARK ghi b dao động 2–4 với cùng ứng viên). |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO.** Giảng viên đo held-out sau freeze trên v0 và ứng viên đã khóa (`FREEZE.json`: ACTIVE = v0, candidate_hash `da20ce27…`). |
| Bước tiếp theo và cách kiểm chứng | Vì REJECT: giữ v0. Vòng sau làm trên bản sao workspace mới, xuất phát từ trace dev: (a) tách lesson thành ứng viên chỉ cho chunk và dedupe (đã có bằng chứng dev mạnh) để giảm phần prompt thêm vào và xem c ở họ khác có giảm không; (b) viết lại câu moving_average theo hợp đồng trong issue.md dev (“Return rolling means” gồm cả cửa sổ cuối) thành ứng viên riêng. Mỗi ứng viên khóa trước khi đo, dùng PREREG mới chốt trước, và đo trên tập chưa dùng (`val_b` 20 bài hoặc held-out) vì val hiện tại đã bị nhìn. ACCEPT chỉ khi c ≤ 2, b − c ≥ 4 và không hồi quy protected. |
