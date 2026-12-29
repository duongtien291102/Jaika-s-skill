# Alpha 3 · Privacy closure report

**ALPHA3_BLOCKED.** Đợt closure tiếp nối `JAIKA-V03-A3-0B6ED7D9E6BD`. Điều kiện chính sách tĩnh và runtime đã thu hẹp; cổng nghiệm thu còn mở vì thiếu bằng chứng toàn kênh và suite baseline vẫn đỏ sau khi bỏ chạy mã dự án unrestricted. [Checkpoint và SHA](ALPHA3_SOURCE_CHECKPOINT.json).

## Sáu ca mục tiêu

| Ca | Kết luận | Bằng chứng và giới hạn |
|---|---|---|
| PRIV-10 | INCONCLUSIVE | Projection và report JSON đều có control positive/negative. Haness từ chối report chứa synthetic private witness. Chưa chạy lại tất cả legacy UI/cache/export sinks. |
| PRIV-12 | INCONCLUSIVE | Governor và worker capture stdout/stderr bằng pipes có trần RAM, đã thử positive control, full buffer, timeout/cancel và không mở spool. Chưa kiểm chứng mọi stderr/logger ở GUI, browser và plugin phụ trợ. |
| PRIV-13 | PASS trên phạm vi đối chứng public | Witness và trace không thể lưu an toàn bị BLOCKED, không phát confirmed verdict. Replay đầu vào đã lọc mất dữ liệu bị từ chối; trace tổng hợp hợp lệ vẫn MATCH sang lượt mới. History và evidence đối chứng không chứa giá trị canary gốc. |
| PRIV-15 | PASS trên seam file grant và proposal đã kiểm thử | Digest ghim workspace và từng file. File có grant đọc được, láng giềng/traversal và source đã thay đổi đều bị từ chối trước khi ra tool/provider. Tool provider không mở rộng scope. CLI Codex và SDK chưa có sandbox bị chặn; không gọi provider live. |
| PRIV-17 | INCONCLUSIVE toàn mốc; fail-closed đã xác minh | Arbitrary callable, shell/build/fuzz/unit test và host replay cần cô lập bị từ chối trước launch. Dashboard mock từ chối endpoint ngoài loopback. Không có bằng chứng OS isolation cho việc thực thi project executable tùy ý, cũng chưa có session browser/Desktop đầy đủ để khép zero outbound toàn mốc. |
| PRIV-18 | INCONCLUSIVE | History/export JSON đã kiểm đối chứng; evidence snapshot đã rà trước commit. GUI export, browser/cache và toàn bộ legacy paths vẫn chưa xác minh. |

Kết quả public dùng mẫu số **20**, gồm **16 PASS trên phạm vi đối chứng**, **4 INCONCLUSIVE**. Các bài public đóng băng và tiêu chí nghiệm thu giữ nguyên. [Ma trận 12 kênh](ALPHA3_PRIVACY_CHANNEL_MATRIX.json) phân tách kiểm tra runtime, mock, review tĩnh và phần chưa kiểm chứng. Không truy cập hidden corpus.

## Thay đổi và blocker

- Rattel BE chặn executable chưa có isolation, giữ AST/Z3 tĩnh, callable Rattel-owned ghim SHA và integration synthetic. Protocol không ghi raw payload vào spool. Replay/diff từ chối evidence mất ý nghĩa sau privacy checks.
- Haness thêm cùng file grant và kiểm report trước khi accept. Desktop dừng legacy pipeline lệnh tùy ý trước copy/launched process; snapshot không tuyên bố đã test GUI.
- Rattel và Haness dashboard bỏ font ngoài mạng, giới hạn transport loopback, chặn redirect và dùng no-store. Mock Node xác nhận request loopback thực sự được chuyển cấu hình đúng trong khi URL khác bị từ chối.
- Pilot DMS chỉ dùng fixture synthetic, giữ database hiện hữu ở ACTUAL_DATABASE_INTEGRITY_NOT_VERIFIED. Nghiệm thu đầy đủ cần đóng các kênh còn INCONCLUSIVE và xử lý các kỳ vọng legacy đang đòi execution mà policy mới từ chối.

[Bằng chứng kỹ thuật và số đo](ALPHA3_VERIFICATION_DELTA.md) · [Boundary inventory](ALPHA3_PRIVACY_BOUNDARY_INVENTORY.md) · [Execution isolation](ALPHA3_EXECUTION_ISOLATION_REPORT.md)
