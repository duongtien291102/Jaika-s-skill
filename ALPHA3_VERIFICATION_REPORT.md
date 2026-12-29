# Rattel v0.3 Alpha 3 · Báo cáo kiểm chứng

**ALPHA3_BLOCKED** tại cổng privacy acceptance. Pilot synthetic đã chạy, nhưng các đường legacy và toàn bộ 12 kênh leakage chưa đủ bằng chứng để đóng PRIVACY-MATRIX-v1.0. [Báo cáo privacy](ALPHA3_PRIVACY_VERIFICATION_REPORT.md).

Checkpoint triển khai và SHA đầy đủ nằm trong [source checkpoint](ALPHA3_SOURCE_CHECKPOINT.json). Baseline Alpha 2 `JAIKA-V03-A2-54F2A641CA68` và tag `rattel-v0.2.0` được giữ nguyên.

## Windows và pilot

Checkpoint triển khai **JAIKA-V03-A3-0B6ED7D9E6BD**. Source manifest SHA-256: `0b6ed7d9e6bd7b1a51d668cf1c270e30c1d8c14419fa691c7396ae1fd67ef0d7`. Evidence manifest SHA-256: `76f328668f30b460640825cbd59d49bda0269166ffb32a273706e752a1cc8245`.

Hồi quy **229/229 đạt** gồm 214 baseline và 15 test bổ sung.

| Suite | Đạt | Wall-time | Peak sampled RSS |
|---|---:|---:|---:|
| Rattel BE | 162/162 | 50.978 s | 209,403,904 byte |
| Haness BE | 59/59 | 8.991 s | 92,086,272 byte |
| Desktop Python | 3/3 | 1.972 s | 75,620,352 byte |
| Workspace AI | 5/5 | 1.364 s | 121,065,472 byte |

[Regression/results](docs/alpha3/regression.json) là số đo thực thi tuần tự trên Windows, Python 3.13. Burden lấy mẫu RSS của cây process có thể đếm trùng các trang dùng chung. Windows Job Object verified memory denial trên phép cấp phát bị từ chối trong bộ regression, timeout/cancel và cleanup fixture tạm. Sampled peak RSS tách với committed-memory enforcement.

| Case | Kết quả |
|---|---|
| Callable Alpha 2 | PASS cho năm rule pilot đã duyệt. |
| HTTP + Data Integrity Alpha 3 | PASS cho 10 nghĩa vụ tổng hợp (HTTP và Data Integrity cho mỗi rule). Mọi row tích hợp giữ ACTUAL_DATABASE_INTEGRITY_NOT_VERIFIED đối với database hiện hữu. |
| HTTP 200 + business postcondition sai | FAIL. Cùng key/payload cho reserve lặp ở bước 2. Fixture vẫn trả thành công nhưng tồn bị trừ lần nữa; expected và actual được tách trong witness. |
| Replay | MATCH ở lượt thực thi mới với context của fixture bị lỗi. |
| HTTP/SSE/Haness | [CLI, HTTP và SSE cùng gate/context](docs/alpha3/transport-parity.json) trên ca đối chứng FAIL. Consumer Haness chọn PASS chính xác cho fixture đúng và từ chối FAIL. |
| Authorization | Ca allow, tenant-b deny, bypass và disclosure đã kiểm thử với token tổng hợp. Deny đúng gặp fixture tổng hợp. Disclosure chỉ ghi reason. |
| Cross-service | Hai service fixture giao tiếp loopback. Có control khớp, mismatch và thiếu dependency ở setup. |
| API/schema | Request fixture dùng schema hữu hạn. Ca request sai dạng bị từ chối và state giữ nguyên. OpenAPI importer và schema tổng quát chưa được xác minh. |
| Privacy | Đã tích hợp các đối chứng được đánh dấu trong PRIV-01..20. Giữ INCONCLUSIVE cho phần chưa đủ evidence, không tính là PASS. |

[Bằng chứng pilot và consumer](docs/alpha3/pilot.json) chỉ chứa projections tổng hợp, verdict, replay descriptor, hashes và counters. Không lưu raw HTTP responses.

## Phạm vi theo tiêu chí

| Tiêu chí | Kết luận |
|---|---|
| A3-AC-01 | Baseline 214 được chạy cùng targeted tests mới; kiểm tra parity ở pilot. |
| A3-AC-02 | Một phần. Guard chặn các canary đã chạy; chưa đóng 12 kênh privacy và dynamic legacy isolation. |
| A3-AC-03 | STS v1 được giữ; binding v2, mode, approval, replay và dependency của fixture đã kiểm thử. |
| A3-AC-04 | Fixture API đã chạy positive/negative controls. Chưa nghiệm thu schema tổng quát ngoài binding được review. |
| A3-AC-05 | SQLite do Rattel sở hữu, integrity/FK và reject controls đã kiểm thử. Scope không bao gồm DB của service. |
| A3-AC-06 | Fixture quyền tổng hợp đã kiểm thử. Chưa có approval cho chính sách quyền nghiệp vụ mới hoặc actor matrix tổng quát của dự án. |
| A3-AC-07 | Hai service fixture chạy đúng/sai và thiếu service. Không có tuyên bố về fault injection nâng cao. |
| A3-AC-08 | Năm Rule ID, callable, HTTP, data obligations và replay có evidence. |
| A3-AC-09 | Windows fixture, Job, memory, timeout/cancel và cleanup được đo. Cô lập OS của executable tùy ý chưa được chứng minh. |
| A3-AC-10 | .NET / Node.js / Laravel / Go: CONFIG_EXAMPLE. Python synthetic fixture: VERIFIED trong phạm vi pilot. |

## Tái hiện

Checkout Rattel BE, Haness BE và Workspace theo manifest. Dùng Python Windows với lock hiện dùng của workspace. Từ PowerShell, đặt `$RattelBe`, `$HanessBe` và `$Workspace`, rồi chạy:

~~~powershell
$env:PYTHONPATH = "$RattelBe;$HanessBe;$Workspace/desktop;$Workspace/tools"
$env:PYTHONDONTWRITEBYTECODE = "1"
python -m unittest discover -s "$RattelBe/tests" -v
python -m unittest discover -s "$HanessBe/tests" -v
python -m unittest discover -s "$Workspace/desktop" -v
python -m unittest discover -s "$Workspace/tools" -p test_alpha2_ai.py -v
python "$Workspace/examples/v03-alpha3-dms/verify_pilot.py" --out "$env:TEMP/alpha3-pilot.json"
~~~

Output path của pilot cần chưa tồn tại. Không có AI request trong pilot. Không truy cập hidden privacy corpus. Các kiểm tra độc lập của Anti và Alpha 4 nằm ngoài lượt triển khai này.
