# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock`, model cấu hình `qwen/qwen3-coder-30b-a3b-instruct`, chạy offline 0 USD, seed `2311`. |
| Lý do chọn ngưỡng trước val | Chọn bộ ngưỡng chuẩn trong khoảng BENCHMARK trước khi có ứng viên: `min_net_gain=4` (+10 pp trên 40 cặp để tránh nhiễu nhỏ), `max_broken=2` (hạn chế hồi quy bị che bởi tăng ròng), `max_protected_broken=0` và `max_critical=0` (bảo vệ tuyệt đối tác vụ quan trọng và tính ổn định), `max_token_increase_pct=20` (chống nhồi context), `require_significance=false` với `alpha=0.10` (luôn báo p-value và CI 90% nhưng không chặn quá gắt ở cỡ mẫu 40), `smoke_required=3`. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không (`used_example: false`, `edited_by_human: false`). Ứng viên `v1` được tạo từ `submission/idea.json` qua `starter/propose.py`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | ae51b72d08643883108ab150e5b3c4c06323cd19d9af5be9369478be4807b1d4 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15.0 pp |
| Dự đoán Δtoken | 8.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 14 / 10 / 6 / 10 |
| Hồi quy protected | 0 |
| Δpass | 10,00 pp |
| McNemar exact p | 0,4545 |
| Khoảng tin cậy 90 % | -7,50 đến 27,50 pp |
| Δtoken | 11,70 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu 1 (*For chunk functions, keep the final partial batch and reject empty input or nonpositive size.*) dựa trên 3 tác vụ `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf` đều qua `visible` nhưng trượt `evaluator` (`edge_empty`) vì code gốc bỏ lô cuối và không kiểm đầu vào rỗng / `size <= 0`. Câu 2 (*For moving average functions, reject nonpositive window and any window longer than the input including empty input.*) dựa trên 3 tác vụ `dev-moving-average-67f4d2b7bd`, `dev-moving-average-e03ee8f35c`, `dev-moving-average-fb26dc304b` đều qua `visible` nhưng trượt `evaluator` (`edge_window`) vì thiếu kiểm `window <= 0` và `window > len(items)`. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định: **REJECT** (mã thoát `1`). Lý do vi phạm: `Số bài bị làm hỏng 6 > ngưỡng 2`, tương ứng ngưỡng `max_broken = 2` trong `PREREG.json`. Các ngưỡng còn lại đều đạt: tăng ròng `b - c = 10 - 6 = 4 >= min_net_gain (4)`, hồi quy protected `c_protected = 0 <= max_protected_broken (0)`, lỗi nghiêm trọng `critical = 0 <= max_critical (0)`, tăng token `11,70% <= max_token_increase_pct (20%)`; `require_significance` tắt nên `p = 0,4545` chỉ để báo cáo. |
| Δpass và Δtoken: dự đoán so với đo thật | **Δpass**: dự đoán `+15,0 pp` nhưng đo thật `+10,00 pp` (lệch `-5,0 pp`) vì kỳ vọng chỉ sửa nhóm `chunk`/`moving_average` mà không làm hỏng các nhóm đang đạt; thực tế `b = 10` bị bù trừ bởi `c = 6` ca hồi quy. **Δtoken**: dự đoán `+8,0%` nhưng đo thật `+11,70%` (`466,55` lên `521,15` token/tác vụ, lệch `+3,70` điểm phần trăm) do hai câu mới dài hơn ước lượng và làm tăng thêm lượng token đầu ra ở một số tác vụ. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Tổng 16 bài đổi kết quả (10 cải thiện `b`, 6 hồi quy `c`). Nhóm cải thiện (`b = 10`): `chunk` 5 bài (`val-chunk-09ac7d7dec`, `val-chunk-0cb759c88b`, `val-chunk-3877a78313`, `val-chunk-89d0ae5397` [protected], `val-chunk-aca6163b3d`), cộng 1 bài mỗi nhóm `merge_config` (`val-merge-config-ab1d9cd77f`), `normalize_name` (`val-normalize-name-9e8f1ddaab`), `paginate` (`val-paginate-2f5a39369a`), `parse_ts` (`val-parse-ts-8ddd7cdd5c`), `round_money` (`val-round-money-a9c0827bec`). Nhóm bị làm hỏng (`c = 6`, không có bài protected): `normalize_name` 2 bài (`val-normalize-name-95239f00a4`, `val-normalize-name-c8e7363539`), `parse_ts` 2 bài (`val-parse-ts-10e8fa469a`, `val-parse-ts-4d8fba89f8`), `round_money` 2 bài (`val-round-money-5f2bccfabe`, `val-round-money-8efec29567`). |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Thứ nhất, cỡ mẫu `n = 40` nhỏ nên độ bất định lớn: khoảng tin cậy 90% của Δpass rất rộng (`-7,50` đến `27,50 pp`, chứa 0) và `p = 0,4545` chưa đủ ý nghĩa thống kê. Thứ hai, nếu thử nhiều ứng viên rồi chọn bản điểm val cao nhất sẽ phát sinh thiên lệch chọn lọc (winner's curse), khiến điểm val lạc quan hơn hiệu năng thật. Thứ ba, kết quả ở mode `mock` chỉ phản ánh mô phỏng từ khóa, chưa phản ánh đầy đủ biến thiên của model live. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** (giảng viên đo sau khi freeze trên cả `v0` và ứng viên `v1` đã khóa). |
| Bước tiếp theo và cách kiểm chứng | Giữ `ACTIVE = v0` (đã diễn tập rollback `smoke 3/3` và `freeze`). Ở vòng sau trên workspace mới: phân tích vì sao chỉ dẫn ghép chung hai nhóm lại gây 6 hồi quy trên `normalize_name`, `parse_ts`, `round_money`; thu hẹp chỉ dẫn để chỉ tập trung từng cụm một hoặc cô lập thành file `skills/*.md` theo nhóm lỗi; chốt PREREG và lock trước khi chạy lại paired `val`, đồng thời giữ một tập tách biệt (`val_b`/held-out) để kiểm chứng chống overfit. |
