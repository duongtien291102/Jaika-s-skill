# Alpha 3 · Verification delta

**ALPHA3_BLOCKED.** So với `JAIKA-V03-A3-0B6ED7D9E6BD`, các thay đổi chính là execution fail-closed, bounded capture trong RAM, kiểm context theo file digest, và minimization trước persistence.

## Regression và kiểm thử thực tế

Chạy **235 test** gồm 229 test baseline giữ nguyên và 6 test bổ sung. Full suite ghi nhận **46 lỗi assertion/error**, tính cả lỗi subtest. Đây là kết quả đỏ của baseline tương thích, không được tính thành PASS do fixture bị chặn. [Regression tối thiểu hóa](docs/alpha3-closure/regression.json) liệt kê test IDs và nhóm lỗi. Không thay test cũ nhằm thay đổi kỳ vọng.

| Suite | Test chạy | Lỗi assertion/error | Wall-time | Peak sampled RSS |
|---|---:|---:|---:|---:|
| Rattel BE | 168 | 32 | 45,061 s | 155.865.088 byte |
| Haness BE | 59 | 12 | 6,859 s | 88.158.208 byte |
| Desktop Python | 3 | 1 | 0,864 s | 62.500.864 byte |
| Workspace AI | 5 | 1 | 0,645 s | 51.154.944 byte |

Host Windows 11 Home 10.0.26300. RSS lấy mẫu theo cây tiến trình, là số đo tài nguyên, không được dùng làm chứng nhận isolation. Những nhóm test đỏ gồm legacy unit/fuzz/PBT và host replay; kiểm thử timeout/cancel dựa vào project executable tùy ý; mô phỏng Haness/Booster trước đây thực thi hay đọc file ngoài exact grant.

| Kiểm tra | Kết quả |
|---|---|
| Public + targeted privacy | 15 phương thức test đạt; thêm positive/negative controls của Haness. [Kết quả](docs/alpha3-closure/targeted.json). 15 phương thức test bao phủ nhiều control, không phải số PRIV IDs đạt. |
| DMS callable, HTTP, data | Callable Rattel-owned và 10 nghĩa vụ tích hợp synthetic PASS. Biến thể HTTP 200 trừ tồn lần hai FAIL và replay MATCH. Giữ ACTUAL_DATABASE_INTEGRITY_NOT_VERIFIED. [Pilot](docs/alpha3-closure/pilot.json). |
| CLI/HTTP/SSE và Haness | Nhất quán ở ba case: business violation, arbitrary execution blocked, protected projection blocked. Haness từ chối cả ba. Case PASS qua consumer có trong pilot. [Parity](docs/alpha3-closure/transport.json). |
| Temp/output/process | Test pipes positive, giới hạn output, timeout/cancel, Job Object và cleanup trong worker. Junction Windows bị từ chối trước read. |
| Dashboard | Guard được chạy trong Node với mock fetch; endpoint loopback chuyển đúng options, URL ngoài phạm vi bị từ chối. Chưa chạy browser thực. [Dashboard mock](docs/alpha3-closure/dashboard.json). |
| Public corpus | SHA của 4 file nguồn và fingerprint khớp bản đóng băng. Không truy cập hidden corpora. Báo riêng các ca còn INCONCLUSIVE. |

Để tái hiện, đặt PYTHONPATH vào Rattel BE, Haness BE và các thư mục tools/desktop của các SHA trong [source checkpoint](ALPHA3_SOURCE_CHECKPOINT.json). Dùng Python Windows với dependency lock của baseline. Chạy unittest discover trong tests của từng repo. Targeted tests là `test_alpha3_privacy*.py`. Pilot dùng `examples/v03-alpha3-dms/verify_pilot.py --out <tệp-mới>` từ Workspace checkpoint.

[Ma trận kênh](ALPHA3_PRIVACY_CHANNEL_MATRIX.json) · [Closure report](ALPHA3_PRIVACY_CLOSURE_REPORT.md) · [Isolation](ALPHA3_EXECUTION_ISOLATION_REPORT.md)
