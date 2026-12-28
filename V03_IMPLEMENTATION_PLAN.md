# Backlog triển khai v0.3

1. RV03-04 · Chốt schema nghĩa vụ và mapping gate trước. Thêm reader tương thích cho report v0.2. Xem xét tác động trên History, CLI, API, Dashboard, Desktop và Haness trước khi đổi verdict.
2. RV03-01 · Tích hợp runner Python hiện có vào profile. Thêm ngân sách theo số ca, shrinking và lưu witness tối thiểu. Kiểm tra replay từ evidence trước khi chọn adapter JS/TS.
3. RV03-02 · Bắt đầu bằng function/object/collection. Tách adapter pre/post state cho chuỗi thao tác. Chỉ mở API và database sau khi test được giao dịch, rollback và tác động tài nguyên.
4. RV03-03 · Chọn một spec thực tế có oracle độc lập, phát hiện mutant, kiểm tra drift. Gắn provenance của oracle và hash vào nghĩa vụ thay vì thêm pipeline riêng.
5. Thử tích hợp Haness qua API đã version, kiểm tra Windows, đo wall time và cây RSS trên fixture cố định. Chỉ nâng profile mặc định khi có số đo lặp lại.

Mỗi mục cần người duyệt spec, người duyệt adapter khi có I/O và review chéo evidence. Giữ từng thay đổi nhỏ, chạy targeted test trước rồi regression liên engine sau. Khoá ID và acceptance trước khi nhận kết quả.
