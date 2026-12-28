> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# RV02 · Bổ sung bằng chứng · Chưa nghiệm thu

Giữ checkpoint RV02-20261229-005039. Đã đối chiếu lại 2393 file theo manifest trước và sau, sai lệch 0. Source a2c36ad657d70f54575a57627b2dbac2ac18dce4e43b8f970d18cd52a2dfb888. EXE 3d732c4d1349f786a1fe5e32625eb784ec7909a419590b6961ac53f4340d335a. Kế thừa 123/123 Rattel, 57/57 Haness ở checkpoint. Không chạy lại full suite. Không có commit, push hay phát hành mới.

ZIP 9ae412fb8b8ee5531c3ad7a476df4f289596bf91a090c240886be5280d5615cd. Đã kiểm tra đường dẫn, CRC 23 mục và giải nén riêng tại [local path]

[Đối chiếu ADV](ADV_REGRESSION_REPORT.md) · [Windows](WINDOWS_VERIFICATION_REPORT.md) · [Kết quả](round_results.json) · [Bằng chứng RAM](resources.json)

|Tiến trình đo riêng|Giây|RSS lấy mẫu cao nhất (MiB)|
|---|---:|---:|
|static|0.249|34.45|
|solver|0.287|56.89|
|runner|0.411|62.66|
|fuzzer|0.327|53.08|
|trust|0.728|77.24|
|tree|2.718|99.79|

Lấy mẫu 10 ms, Python và tiến trình con, gồm chi phí khởi tạo. Static 60 vòng, solver 12 vòng, runner 1 test, fuzz 30 ca. Số liệu riêng từng tiến trình thử. Desktop local 160.52 MiB và Desktop AI 160.91 MiB chỉ tính tiến trình chính, chu kỳ 50 ms. Governor báo hard_memory_limit=false. Theo dõi RSS định kỳ có thể bỏ lỡ đỉnh hoặc đếm trùng trang bộ nhớ. Không xác nhận hard limit hoặc mức tối đa trên workload lớn.

Cần quyết định cho phép mở nhánh sửa lỗi sau checkpoint nếu muốn khắc phục Desktop AI, nhãn test và proof scope. Cần Anti xác minh các probe còn lại trên môi trường cách ly. Bản này giữ nguyên để đối chiếu độc lập.
