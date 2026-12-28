# Rủi ro v0.3

|Rủi ro|Tác động|Biện pháp và tín hiệu nghiệm thu|
|---|---|---|
|Generator/shrinker chạy quá ngân sách|CPU, RAM, đĩa tăng|Chạy tuần tự, giới hạn ca và kích thước, đóng tiến trình. Test budget và giữ witness tối thiểu.|
|Oracle chia sẻ logic với code kiểm thử|False PASS|Duyệt độc lập theo spec, mutation test, phân loại provenance.|
|Invariant có I/O và state không xác định|Kết quả khó replay, dữ liệu thay đổi|Adapter fixture, rollback, seed/clock kiểm soát và cleanup khi hủy.|
|Schema mới làm lệch gate|Haness/Desktop/Dashboard hiểu sai|Version schema, fixture cũ, kiểm tra mỗi consumer.|
|Seed, dependency hoặc spec drift|Evidence sai thời điểm|Hash và version từng nghĩa vụ, stale bắt buộc khi input đổi.|
|Nhiều adapter dẫn tới scope creep|Chậm nghiệm thu và khó giữ RAM|Chốt Python trước, spike JS sau, duyệt API/DB theo từng bước.|
|Nhầm trust với sandbox|Thực thi mã hoặc thao tác ngoài dự án|Fail closed khi thiếu xác nhận. Cần định nghĩa môi trường cô lập phù hợp trước workload chưa tin cậy.|

Cần Product Owner chọn domain pilot, oracle và quy tắc quyền cho adapter API/DB trước implementation. Cần Anti phản biện schema, replay và dữ liệu lưu; chưa chọn engine JS/TS.
