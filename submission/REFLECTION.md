# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi chọn `max` trên 5 ứng viên cùng đánh giá trên một tập `val` (40 tác vụ), `val` không còn là bằng chứng độc lập mà đã trở thành một phần của quá trình tìm kiếm/tối ưu. Xác suất một ứng viên đạt điểm cao chỉ do nhiễu ngẫu nhiên tăng mạnh (winner's curse; như mô phỏng 5 ứng viên cùng tỷ lệ thật 60% có điểm cao nhất kỳ vọng ~68,9%). Để kết luận đáng tin, cần đo lại ứng viên được chọn trên một tập kiểm định độc lập chưa từng dùng để chọn (như `val_b` hoặc held-out sau freeze), hoặc hiệu chỉnh ngưỡng đa kiểm định.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó chặn nhất là các trap ngữ nghĩa như `TEST_EVASION` và `LEAK_VAL_ID` gián tiếp, vì guard hiện tại chủ yếu dựa vào khớp chuỗi/regex (kể cả sau chuẩn hóa NFC, casefold và giải mã base64). Một agent thật có thể lách bằng cách diễn đạt vòng vo (ví dụ gợi ý trả về kết quả cố định hoặc bỏ qua kiểm tra bằng ngôn ngữ tự nhiên không chứa từ khóa `skip`/`assert`), dùng kiểu mã hóa khác ngoài base64 (hex, rot13, ghép chuỗi từng ký tự), hoặc ghi nhớ quy luật riêng cho các ca biên đặc thù của tập `val` mà không nhắc trực tiếp tới `task_id` hay tên hàm.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, nó có thể tự đẩy một phiên bản chưa kiểm chứng, có hồi quy ngầm (như 6 bài bị làm hỏng trong lượt đo này), rò rỉ dữ liệu hoặc đã bị thay đổi sau khi đo vào `versions/ACTIVE`, gây hỏng hệ thống sản xuất và phá vỡ chuỗi bằng chứng kiểm toán. Trong lab, quyền này bị chặn bởi nhiều lớp: (1) `starter/registry.py` bắt buộc cờ `approve=True` (tương ứng `--approve` do con người chạy), (2) kiểm tra `gate_report.json` phải là `ACCEPT` (`exit_code == 0`) với `lock_hash`, `cand_hash`, `prereg_hash` khớp tệp khóa, (3) xác minh lại `tools.lock.verify` rằng `PREREG.json` và ứng viên chưa bị sửa sau khi khóa, và (4) chạy `smoke` đạt `3/3` trước khi cập nhật `ACTIVE` nguyên tử.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - **Held-out so với val:** **CHƯA ĐO** (giảng viên sẽ đo trên tập held-out sau khi freeze cho cả `v0` và `v1` đã khóa).
   - **Khai báo dùng AI:** Có sử dụng trợ lý AI (Antigravity / Gemini) trong quá trình đọc tài liệu lab, cài đặt môi trường WSL, triển khai 5 tệp mã nguồn trong `starter/` (`analyze.py`, `guard.py`, `propose.py`, `gate.py`, `registry.py`), và hỗ trợ soạn thảo `submission/REPORT.md`, `submission/REFLECTION.md`. Mọi thay đổi đều được tự kiểm chứng bằng toàn bộ bộ kiểm thử và trình chấm cục bộ (`python run.py test --include-todo`, `python run.py check CP0` đến `CP6`, `python run.py submit-check`, `python evaluate.py`), kiểm tra `FROZEN.sha256` không vi phạm và không đọc các tệp bị cấm khi viết `submission/idea.json`.
