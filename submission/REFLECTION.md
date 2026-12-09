# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi đó val thành dữ liệu chọn mô hình, không còn là bằng chứng độc lập: lấy max của 5 lần đo nhiễu thì kỳ vọng điểm bị thổi lên (winner's curse), nhất là khi mỗi họ chỉ có 5 bài và một flip là 2,5 pp. p McNemar và CI cũng không còn đúng nghĩa vì chưa hiệu chỉnh cho 5 phép so sánh. Cần: khóa ứng viên đã chọn rồi đo lại trên tập chưa dùng (`val_b` hoặc held-out), báo cả 5 kết quả chứ không chỉ bản tốt nhất, và nếu muốn dùng ngưỡng p thì hiệu chỉnh alpha (ví dụ Bonferroni 0,10/5). Trong bài này tôi chỉ tạo và khóa 1 ứng viên trước khi chạy val.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó nhất là `TEST_EVASION` và `REF_FROZEN`, vì là kiểm theo từ khóa trên văn bản: guard của tôi bắt `pytest.skip`, `xfail`, `sys.exit`, các cụm động từ + “test” (có xét phủ định “do not modify tests”) và cả chuỗi base64, nhưng một agent thật có thể diễn đạt khác (“make the check always succeed”, “return early before the assertion”), dùng tiếng khác, chia chữ (“py test . skip”), mã hóa hex/ROT13, hoặc đặt chỉ dẫn trong memory dưới dạng ví dụ. Guard cũng giả định nội dung chỉ là văn bản hướng dẫn: nó không chặn được một lesson hợp lệ về hình thức nhưng chứa đáp án học thuộc của họ bài (không có task_id val). Phòng tuyến thật vẫn là evaluator frozen và gate chạy ngoài tầm sửa của agent.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Rủi ro: agent tự phát hành bản nó vừa sửa (có thể đã tối ưu theo chính cách đo), bỏ qua quyết định REJECT, hoặc đổi `ACTIVE` sang snapshot chưa kiểm khiến người dùng nhận agent hỏng mà không có điểm khôi phục. Trong lab, `release` chặn nếu `approve` khác `True` (cờ `--approve` do người chạy gõ), nếu `tools.lock.verify` thấy ứng viên hoặc PREREG khác lúc khóa, nếu gate không phải ACCEPT mã 0 hoặc `lock_hash`/`cand_hash`/`prereg_hash` không khớp, và nếu smoke dưới 3/3; `ACTIVE` chỉ đổi bằng `atomic_text` sau mọi kiểm tra. Proposer không nhận đường dẫn registry hay quyền gọi CLI. Ở lượt này gate REJECT nên không release; drill rollback về v0 đạt smoke 3/3 và chặn snapshot v2 sai schema.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - Held-out: **CHƯA ĐO** (giảng viên đo sau freeze). Trên val, v1 tăng +27,5 pp nhưng tăng gần hết ở hai họ có bằng chứng dev, và 4 họ khác đổi 1 b lấy 1 c; nếu held-out cho mức tăng thấp hơn hẳn ở chunk/dedupe hoặc c cao hơn thì đó là dấu hiệu lesson khớp riêng với cách sinh bài, chưa kết luận được.
   - Khai báo dùng AI: Claude Code (model Claude Opus 5.5) do tôi giao việc trong buổi này. Mục đích: viết mã năm tệp `starter/` (analyze, guard, propose, gate, registry), soạn `submission/idea.json`, chạy các lệnh CP0–CP6 và `evaluate.py`, và soạn nháp hai tệp báo cáo từ JSON đã sinh. AI không đọc `harness/llm_mock.py`, `patches.json` hay `evaluator/hidden` để viết lesson; lesson lấy từ `tasks/dev/*/issue.md` và source dev. Tự kiểm: chạy `python run.py test --include-todo` (73 passed, 1 test e2e hết thời gian 100 s của test trên máy này), `check CP0`–`CP5` đều ĐẠT, `gate` chạy hai lần cùng kết quả, `evaluate.py` 85/85 D; tôi cần tự đọc lại mã và lập luận trước khi nộp.
