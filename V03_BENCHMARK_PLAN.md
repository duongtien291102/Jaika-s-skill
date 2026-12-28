# Benchmark v0.3 — kế hoạch

Dùng fixture tổng hợp, seed cố định và expected độc lập do domain reviewer duyệt. Mỗi dòng có mẫu đúng, mẫu lỗi kiểm soát và state kiểm tra được. Không lấy nội dung từ DMS hoặc dữ liệu bệnh viện thật.

|Nhóm|Oracle độc lập và fixture đúng|Fixture lỗi kiểm soát|
|---|---|---|
|DMS kho/đơn|Bảng tồn, đặt và hủy; tổng nhập–xuất–giữ khớp, không âm|Bỏ trừ tồn, cho xuất quá số lượng, lặp thao tác trừ|
|Chấm công|Bảng ca, nghỉ và rounding rõ; dùng clock giả và ca qua ngày|Tính trùng ca, làm tròn sai, lệch mốc ngày|
|Cơm bệnh viện|Bảng suất/quota/cutoff giả; đặt, sửa và hủy giữ quota|Vượt quota, chưa hủy chỗ, nhận sau giờ|
|Phân quyền|Ma trận persona–resource–action; deny không đổi state|Nhánh fixture trả allow khi expected deny; chỉ dùng tài khoản tổng hợp|
|API/DB|HTTP loopback + SQLite tạm, schema và constraint độc lập|Bản ghi mồ côi, commit một nửa, trạng thái API/DB lệch|
|Concurrency|Lịch có seed, hai thao tác trên cùng nguồn, đếm side effect|Lost update, duplicate apply trong fixture|
|Fault/recovery|Seam báo lỗi được cấu hình, retry/restart quan sát state, idempotency|Thiếu rollback, replay tạo bản ghi trùng, phục hồi sai checkpoint|

Đo theo host Windows, phiên bản lock, profile, case ID, seed, source/spec/oracle hash. 1 warm-up và ít nhất 5 lần đo workload nhỏ; ghi median/p95, số case, cold startup riêng, peak RSS mẫu cây tiến trình, số worker, dung lượng evidence, timeout/cancel và cleanup. Ngưỡng performance regression phải chốt sau pilot. Không cộng peak của các job khác nhau.

|Profile đề xuất|Run / task timeout|RSS giám sát|Ngân sách workload|
|---|---|---|---|
|QUICK|60 s / 20 s|2.048 MiB|25 case/obligation, 2 worker nội bộ tối đa, 1 MiB log, 8 MiB evidence/job|
|STANDARD|300 s / 120 s|2.048 MiB|100 case, 2 worker, 2 MiB log, 16 MiB evidence|
|DEEP opt-in|900 s / 240 s|3.072 MiB|300 case, 4 worker, 4 MiB log, 32 MiB evidence|

Giới hạn case tính cả retry và shrink. Chạy tuần tự giữa các job, chỉ adapter đang xài được khởi tạo. Không chạy local LLM. Kiểm thử hủy và cleanup riêng. Nếu đo RSS không khả dụng ghi rõ; hard limit chỉ được công bố nếu cưỡng chế được và có test chứng minh. Ngân sách log và evidence tách riêng.

FP là fixture đúng bị verdict VIOLATED; FN là fixture lỗi bị VERIFIED hoặc qua gate dù nghĩa vụ bắt lỗi là required. UNKNOWN, INCOMPLETE, UNSUPPORTED và môi trường lỗi báo thành nhóm riêng, giữ mẫu số đầy đủ. Pilot required nhắm 0 FP/0 FN trên matrix nhỏ đã duyệt, không suy rộng sang workload khác.
