# Rattel v0.3 Alpha 1 · Báo cáo kiểm chứng

**ALPHA1_READY_FOR_INDEPENDENT_AUDIT** · checkpoint **JAIKA-V03-A1-3F8AACF59589**. [Manifest source với SHA đầy đủ](docs/alpha1/SOURCE_CHECKPOINT.json). Fingerprint source `3f8aacf59589d191a89c3b8b57b6254c88509d00237ff6c4e011fa821b0c73da`. Kết luận này bàn giao cho Anti để kiểm toán độc lập.

## Hồi quy Windows

Windows 11, Python 3.13.14 x64, z3-solver 5.5.0.0, Hypothesis 6.179.0, psutil 7.2.2. Ba suite chạy tuần tự, trong profile kiểm thử riêng, với mã thoát 0. [Số đo thô](docs/alpha1/regression.json), SHA-256 `db93bbc74310152b9505a554698c9fe06bff75565266b7dc11906762c071bcaa`.

| Suite | Test đạt | Thời gian wall | Peak sampled RSS của cây |
|---|---:|---:|---:|
| Rattel BE | 137/137 · 125 legacy + 12 Alpha 1 | 24,833 s | 208.068.608 byte |
| Haness BE | 57/57 | 8,793 s | 92.024.832 byte |
| Desktop Python | 3/3 | 1,639 s | 75.423.744 byte |

Tổng **197/197** gồm **185/185 legacy** với inventory legacy giữ đủ. Chạy riêng Alpha 1 đạt 12/12, không cộng lượt targeted vào tổng. Peak RSS là tổng tiến trình lấy mẫu khoảng 50 ms và có thể đếm trùng trang chia sẻ. Desktop chạy test Python hiện có theo yêu cầu hồi quy; nghiệm thu giao diện Windows nằm ngoài Alpha 1.

| Phép thử | Bằng chứng |
|---|---|
| Gate | Matrix kiểm tra zero obligations, only optional, optional confirmed violation, smoke-only, oracle pending, status lỗi và stale. Registry rỗng thực chạy trả NOT_EVALUATED. |
| Dependency | Z3 bị ẩn ở metadata discovery trong negative control và capability trả BLOCKED; kiểm tra thêm dependency DAG bị chặn và cycle bị từ chối. |
| Evidence | App đúng và bản cố ý làm sai trả hai context khác nhau. Đổi seed trên input giữ nguyên context. Kiểm tra sửa payload, bằng chứng legacy và fixture/revision khác. |
| CLI, HTTP, SSE | Cùng gate FAIL, verdict và context trên fixture có phản ví dụ; CLI pilot còn kiểm tra qua entry point đóng gói. SSE thực hủy unittest đang chạy và trả CANCELLED/INCOMPLETE. |
| Trust | Mã synthetic chưa trust hoặc chưa có hash thực thi được phê duyệt không chạm marker. Runtime control chạy sau khi cả trust lẫn approval được thiết lập. |
| Windows Job | Tiến trình thật, 128 MiB bị từ chối với MemoryError dưới Job 72 MiB. Cây con được dọn ở timeout, hủy và khi worker kết thúc. Test riêng đóng handle khi worker đang sống, test yêu cầu breakaway vẫn xác nhận không còn tiến trình con, test gán Job thất bại chặn dispatch. |
| Tương thích và ranh giới | Reader legacy vẫn đọc item cũ. V3 từ chối nâng bản ghi cũ thành evidence mới. Core chạy mà không gọi provider, và test ranh giới import Haness/Desktop. |

## Pilot và giới hạn đo

[Bằng chứng JSON](docs/alpha1/pilot-evidence.json) có SHA-256 `cf6b452e111691b3e45eaa05f60f57cbd01faac7d8131fed1b5d7dc10fa76e3c`.

- Fixture đúng · PASS, context `4078018c62021c886f94b030e2a4e88e48e36f76df769c21ed0bbf81cd4cd6b5`.
- Fixture lỗi · FAIL, context `df345a641ed1d7338b6dd8399f9326817c2c176fef8d55a27ffbcdf4efaec666`. Phản ví dụ `x=0`, `result=0`, hợp đồng đòi kết quả bằng 1.
- Job allocation probe mất 228 ms. Windows báo peak job counter 150.417.408 byte trong phép thử cố ý cấp phát quá mức. Sampled RSS của cây đạt 39.108.608 byte. Bằng chứng enforcement là phép cấp phát 134.217.728 byte trả MemoryError dưới giới hạn cấu hình 75.497.472 byte; counter Windows của ca bị từ chối không được dùng làm số byte đã cấp thành công.
- ADV-01–08 không được chạy lại ở mốc này. Báo cáo không kết luận finding mới của Anti. [Giới hạn còn mở](ALPHA1_IMPLEMENTATION_REPORT.md#giới-hạn-còn-mở).

## Tái hiện

Checkout các SHA trong manifest vào worktree riêng. Dùng Python 3.13 với dependencies theo lock v0.2. Từ PowerShell, trỏ `PYTHONPATH` vào các checkout đó và chạy lần lượt.

~~~powershell
$env:PYTHONPATH = "$RattelBe;$HanessBe;$Workspace/desktop;$Workspace/tools"
$env:PYTHONDONTWRITEBYTECODE = "1"
python -m unittest discover -s "$RattelBe/tests" -p test_alpha1_core.py -v
python -m unittest discover -s "$RattelBe/tests" -v
python -m unittest discover -s "$HanessBe/tests" -v
python -m unittest discover -s "$Workspace/desktop" -v
python -m rattel_verify verify-v3 "$Workspace/examples/v03-alpha-inventory" --registry registry.json --require-job
~~~

Đặt `$RattelBe`, `$HanessBe` và `$Workspace` theo đường dẫn worktree đã checkout. Dùng một bản sao tạm của bài mẫu khi tạo đối chứng sai. Các testcase Windows cần chạy trên Windows với quyền tạo tiến trình con.
