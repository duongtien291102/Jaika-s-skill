# Rattel v0.3 Alpha 2 · Báo cáo kiểm chứng

**ALPHA2_READY_FOR_INDEPENDENT_AUDIT** · **JAIKA-V03-A2-54F2A641CA68**. Kết quả bên triển khai, bàn giao cho Anti. [SHA đầy đủ và manifest](ALPHA2_SOURCE_CHECKPOINT.json).

- Source fingerprint `54f2a641ca68ed4322ec1a6804fbf3ecd8bcc870f3e3db9255d26653a619a5e1`.
- Evidence manifest fingerprint `dbb0a149c380664142ba1bc161ff0d14b0fda2071125351b0921265f4ac3439e`.
- Baseline Alpha 1 `JAIKA-V03-A1-3F8AACF59589`. Release `rattel-v0.2.0` tiếp tục trỏ commit `99f11c918fe912e80e7a36684b8adc0f99d9f680`.

## Regression Windows

**214/214 đạt**, gồm đủ 197 test baseline và 17 test thêm. Trong baseline, 12 case Alpha 1 vẫn hiện diện và ca only-optional được điều chỉnh theo A2-R01. Windows 11, Python 3.13.14, Hypothesis 6.179.0, psutil 7.2.2, Z3 5.5.0.0. [Kết quả và số đo](docs/alpha2/regression.json).

| Suite | Đạt | Thời gian wall | Peak sampled RSS của cây |
|---|---:|---:|---:|
| Rattel BE | 147/147 | 36,518 s | 207.892.480 byte |
| Haness BE | 59/59 | 10,438 s | 92.585.984 byte |
| Desktop Python | 3/3 | 1,814 s | 75.968.512 byte |
| Workspace AI | 5/5 | 1,261 s | 122.134.528 byte |

Peak RSS lấy mẫu khoảng 50 ms và có thể đếm trùng các trang bộ nhớ chia sẻ trong cây. Peak của một obligation trong pilot đúng là 103.149.568 byte sampled RSS. Pilot đúng mất 3.985 ms, biến thể sai 3.622 ms, cross-run replay 763 ms. [Evidence của pilot](docs/alpha2/pilot-final.json).

## Delta và nghiệm thu

| Tiêu chí | Bằng chứng |
|---|---|
| Preflight F-A1-02 và AC-10 | Trước thay đổi, báo cáo Anti ghi adapter worker có thể hoàn tất dù child lỗi khi kết quả child bị bỏ qua. Suite preflight 14/14 sau hardening. Child bắt buộc thoát lỗi trả ERROR, MemoryError có tín hiệu exit quy ước trả RESOURCE_LIMIT. Payload có nhãn formal từ adapter khác SMT bị Core loại. Lỗi có chủ đích thuộc scenario so sánh qua expected/actual hoặc negative vector, tách khỏi child exit lỗi. |
| AC-01 | Legacy và Alpha 1 tiếp tục đạt. Core chưa có import Haness/Desktop; Pure Engine chạy standalone và không cần credential. |
| AC-02/03/05 | Biên bắt buộc, ca Hypothesis sinh, stateful nhiều bước, shrink và invariant. Test mutant stateful cho trace một bước với delta=2. All-guards-skipped giữ INCOMPLETE. Replay mismatch lưu UNCONFIRMED_FINDING; thay nguồn làm stale. |
| AC-04/06 | Reference model thuần dữ liệu từ rule và vector độc lập. Fixture đúng đạt cả năm nghĩa vụ. Fixture lỗi từ chối lần lặp đặt hàng dù đã đặt thành công, FAIL ở bước 2. Cùng key A, qty 1 và context, replay mới trả MATCH. Discovery thiếu oracle trả OBSERVED_TEST, không gắn vi phạm. |
| AC-07 | Năm test AI và Unit Test có kiểm soát. Mock Gemini xác minh shape request và limit, negative controls phát hiện đúng assertion; Unit Test thành công chỉ đóng vai trò quan sát. [Chất lượng AI và giới hạn](ALPHA2_AI_TEST_QUALITY_REPORT.md). |
| AC-08 | CLI/HTTP/SSE trả cùng gate, context và verdict ở ca DMS-cấu trúc synthetic có counterexample và ở ca child MemoryError. SSE hủy worker nghiệp vụ thật trong lúc chạy rồi trả CANCELLED/INCOMPLETE. Only-optional không có required áp dụng trả NOT_EVALUATED khi thiếu vi phạm xác nhận. |
| AC-09 | Thử manifest đổi assertion/expected, file test và rename. Haness thật gọi Rattel qua HTTP loopback trên fixture đúng đã ghim, trả PASS. Bỏ approval cả năm rule giữ NEEDS_REVIEW và Haness từ chối auto-accept. |
| AC-10 | Child thật xin cấp phát 128 MiB dưới giới hạn committed memory 72 MiB và nhận MemoryError. Test timeout, cancel, đóng Job, failed assignment và dọn process tree đạt. Peak sampled RSS trong allocation probe là 36.188.160 byte. Peak Job counter ở ca bị từ chối là 150.482.944 byte, số này không được dùng làm bằng chứng OOM. [Resource/status parity](docs/alpha2/resource-status.json). |
| AC-11 | Manifest khóa SHA source và artifact; hướng dẫn tái hiện bên dưới. Phần live provider để nguyên NOT_VERIFIED/BLOCKED theo từng provider. Không truy cập bộ benchmark kín của Anti. |

## Tái hiện

Dùng checkout theo manifest, Python Windows và dependency versions trong `desktop/requirements-rc.lock`. Từ PowerShell, chạy theo thứ tự sau khi đặt `$RattelBe`, `$HanessBe` và `$Workspace` theo các checkout.

~~~powershell
$env:PYTHONPATH = "$RattelBe;$HanessBe;$Workspace/desktop;$Workspace/tools"
$env:PYTHONDONTWRITEBYTECODE = "1"
python -m unittest discover -s "$RattelBe/tests" -v
python -m unittest discover -s "$HanessBe/tests" -v
python -m unittest discover -s "$Workspace/desktop" -v
python -m unittest discover -s "$Workspace/tools" -p test_alpha2_ai.py -v
python "$Workspace/examples/v03-alpha-dms/verify_pilot.py" --out "$env:TEMP/alpha2-pilot.json"
~~~

Các phép thử chỉ dùng fixture tổng hợp và output tạm. Trace replay cần đúng context và policy trust. Do thiếu credential, không có kết luận về live Gemini. [Giới hạn implementation](ALPHA2_IMPLEMENTATION_REPORT.md#ranh-giới-còn-lại).
