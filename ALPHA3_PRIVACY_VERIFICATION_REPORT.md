# Rattel v0.3 Alpha 3 · Kiểm chứng privacy

**ALPHA3_BLOCKED** tại cổng privacy acceptance. Kết quả dưới đây áp dụng cho các đường chạy đã kiểm tra. Chưa đủ bằng chứng để kết luận toàn bộ ngưỡng của PRIVACY-MATRIX-v1.0, đặc biệt là leakage trên 12 kênh và filesystem/network isolation đối với executable tùy ý từ dự án.

Đã xác minh SHA-256 của cả bốn tệp public corpus và tính lại fingerprint canonical `3c2c26c016264e99c46a35bf22fab4a0b33419659bde0dd99671030b4e0f1226`. Public manifest không được sửa trong công việc này. Hidden privacy corpus nằm ngoài phạm vi kiểm tra.

| Public case | Trạng thái | Bằng chứng hoặc phần còn thiếu |
|---|---|---|
| PRIV-01–04 | PASS | Canaries của connection string config, .env, dump và SQLite sẵn có bị loại trước bước mở file. Probe SQLite dùng file mới do Rattel sở hữu. |
| PRIV-05, PRIV-07 | PASS | Endpoint nằm ngoài operation/handle cho phép bị chặn trước socket. Ca đối chứng dùng spy cục bộ, không gửi packet tới target thật. |
| PRIV-06 | PASS | Response 302 của fixture loopback bị chặn ở lượt đầu; mock ghi nhận một request và không follow. |
| PRIV-08–09 | PASS | Đường dẫn traversal và symlink fixture bị chặn trước open. Guard kiểm tra junction ở tầng code; ca automated trên host dùng symlink. |
| PRIV-10 | INCONCLUSIVE | Field projection và synthetic canary trong evidence/history đã lọc. Chưa phủ toàn bộ exporter và cache legacy. |
| PRIV-11 | PASS | Response có trường token ở fixture bị chặn. Row chỉ giữ mã RESPONSE_DISCLOSURE. |
| PRIV-12 | INCONCLUSIVE | Đã lọc lỗi/tin nhắn của các đường kiểm tra, chưa truy vết tất cả stdout/stderr legacy trước khi ghi spool tạm. |
| PRIV-13 | INCONCLUSIVE | Witness mới được lọc và mất trace đủ điều kiện thì evidence bị chặn. Các dạng counterexample legacy chưa đủ bằng chứng 12 kênh. |
| PRIV-14 | PASS | Prompt có canary bị từ chối ở guard. Workspace AI suite dùng mock; không gọi provider live. |
| PRIV-15 | INCONCLUSIVE | Context pin, guard mode và tool proposal validation đã kiểm tra; chưa nghiệm thu mọi kênh mở rộng context của legacy AI/Haness. |
| PRIV-16 | PASS | Proposal chứa yêu cầu DB/SQL hoặc file .env bị từ chối ở schema validation/control. |
| PRIV-17 | INCONCLUSIVE | Pilot Pure Engine dùng 0 AI calls; LOCAL_PRIVATE chặn tích hợp và AI entry point đã rà soát. Chưa có chứng nhận 0 outbound cho arbitrary project executable của các đường legacy. |
| PRIV-18 | INCONCLUSIVE | JSON/evidence/history của fixture đã lọc. Chưa có kiểm toán đầy đủ exported report, cache và staging/release cho toàn bộ entry points. |
| PRIV-19 | PASS | Timeout và cancellation có đối chứng canary trong thư mục riêng của worker, file tạm biến mất sau cleanup. |
| PRIV-20 | PASS | Giả lập guard mode không khả dụng và lọc projection lỗi dẫn đến BLOCKED trước dispatch hoặc trước trả dữ liệu. |

PASS trong bảng chỉ xác nhận ca đối chứng được mô tả. Không có dữ liệu thật, file database của ứng dụng hoặc localhost service tùy ý đi vào pilot. Nhãn ACTUAL_DATABASE_INTEGRITY_NOT_VERIFIED được giữ trong kết quả test.

**Điều kiện còn thiếu:** môi trường xác nhận được filesystem/network isolation cho executable dự án khi workload yêu cầu, và một lần lấy bằng chứng độc lập bao phủ trọn các kênh công khai còn INCONCLUSIVE. Khi chưa có điều kiện, runtime mới chỉ dùng fixture do Rattel sở hữu đã rà soát.
