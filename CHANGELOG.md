# Changelog

## 0.2.0

- Tách trạng thái unit test, SMT, hợp đồng, fuzz/PBT và kết quả tổng hợp trong luồng kiểm chứng.
- Hiển thị miền, giả định, phạm vi, giới hạn và phản ví dụ từ dữ liệu solver.
- Lưu SHA-256 theo file và chỉ ra khi source, test hoặc spec đã đổi.
- Từ chối kết luận SMT khi khởi tạo module và binding động không thuộc mô hình.
- Rattel + AI nhận đề xuất dạng dữ liệu, kiểm tra trên bản sao và lưu quyết định, diff.
- Cố định môi trường Windows Python 3.13 cho build, Z3, Hypothesis và giám sát RAM.
