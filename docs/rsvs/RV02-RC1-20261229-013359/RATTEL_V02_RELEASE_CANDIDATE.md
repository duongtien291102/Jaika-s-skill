> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# Rattel v0.2 · RV02-RC1-20261229-013359

**PENDING_INDEPENDENT_AUDIT** · Ứng viên kiểm toán trên Windows. Product Owner duyệt mở nhánh từ RV02-20261229-005039. Chưa nghiệm thu, chưa phát hành. Không chỉnh sửa RV02. Đã xác nhận lại hash manifest cũ, EXE cũ và test JSON cũ.

## Bản bàn giao Anti

- Tải bundle Windows ở máy kiểm toán [Jaika-Windows-x64.zip]([local path]). Giải nén sang thư mục trống và giữ nguyên _internal. [EXE đã chạy]([local path]).
- Rattel BE `07249f24a24c39ff60da514c865658cbbec3878a`, Dashboard `598b6d856a44e4734f56a84d84b0e2178392e16d`. [Git](GIT_SYNC_REPORT.md) · [Desktop và tools](DESKTOP_TOOLS_SOURCE.zip). Các nhánh ổn định giữ HEAD cũ. Không có GitHub Release.
- Mã nguồn SHA-256 `8557df9e1db3bc4093757020092e690054fcad7ad120148899ee9f436248b4d9`, 2397 đường dẫn. Full suite chạy trước khi tạo commit, đối chiếu lại byte sau commit và trước khi đóng gói bằng chứng. 
- EXE SHA-256 `9f969a3dd2196a597c1ad36b935afaffe682ad9801916bc45b11dd440f473156`. ZIP Windows SHA-256 `c6ca22fc71cd3b4a6aa56ee34329d28ef73e9a745fe0d58e46160e1b70a6bae1`. Bản phát cho Anti là bản sao ZIP đã đối chiếu, EXE bên trong khớp tệp đã chạy.
- JSON test SHA-256 `6e69fe0d3ede0ef013d4e86414cf98026d9ef2b29b300dfdd7be3995421e502b`. [round_results.json](round_results.json) · [manifest](SNAPSHOT_MANIFEST.json) · [file checksums](SHA256SUMS.txt).
- [Delta](IMPLEMENTATION_DELTA.md) · [Windows functional](WINDOWS_VERIFICATION_REPORT.md) · [ADV](ADV_REGRESSION_REPORT.md) · [bằng chứng chưa tổng hợp](raw/).

## Kết quả kiểm thử

|Bộ|Đạt|Giây wall|Peak RSS mẫu MiB|
|---|---:|---:|---:|
|desktop|3/3|1.333|71.26|
|haness_be|57/57|8.093|88.30|
|rattel_be|125/125|18.969|197.84|

Tổng 185 test, exit 0, không cộng trùng các lần targeted. Targeted cuối 32/32. Vòng toàn bộ chạy tuần tự bằng unittest discover, lấy mẫu khoảng 50 ms. Một lượt UI có thể mở nhiều tiến trình. RSS cộng tiến trình có thể đếm trùng bộ nhớ dùng chung.

## Kết quả theo tiêu chí

|ID|Kết quả trong phạm vi thử|Bằng chứng|
|---|---|---|
|UI-01|Đạt ca tách engine|Desktop 1/1 PASS, SMT COUNTEREXAMPLE, Gate FAIL. Contract AST_ONLY. CLI exit 1 cùng phân loại. Fuzz/PBT chưa chạy hiển thị riêng. Dashboard và History phân biệt.|
|AI-01|Đạt hai luồng thật, còn giới hạn provider|Codex trả test cho fixture đúng từ 1/1 lên 6/6. Hợp đồng lỗi 1/1 thành 1/4, từ chối. Có log trước/sau, diff, ID và cleanup. Timeout, hủy và lỗi provider được test cục bộ.|
|UI-02|Đạt ca proof và witness trong mô hình|UI Automation đọc được điều kiện sau, giả định, miền int, solver, counterexample và giới hạn. Dashboard có cả lượt chứng minh và phản ví dụ. Không coi kết quả UNSAT là đúng mọi hành vi Python.|
|EV-01|Đạt fixture tích hợp|Ba lần kiểm tra spec thật. Hash từng file nguồn, test và spec khớp khi đọc lại. Thay riêng từng loại dẫn đến STALE và khôi phục đưa về CURRENT. Xem [raw API](raw/ev07.json).|
|F-NEW-04|P0 tái hiện ở RV02, đã chặn trong tập kiểm tra|Khởi tạo module ngoài mô hình trả UNSUPPORTED. Test đối chứng hàm thuần vẫn chứng minh được. Xem [quan sát](raw/rc-extra.json) và test_candidate.py. Cần Anti xác minh độc lập.|
|ENV-01|Đạt Windows venv riêng|3.13.14, psutil 7.2.2, Z3 package 5.5.0.0, Hypothesis 6.179.0. pip check đạt. Bộ đóng gói có psutil Windows, Z3 và Hypothesis. [Dependency lock](dependencies.lock).|

## ADV và giới hạn kiểm toán

5 PASS, 2 PARTIAL, 1 NOT_VERIFIED. Đã chạy phần chức năng được rà soát bằng adapter, chưa có lượt chạy nguyên khối. 01 còn thiếu nhóm capability và phân loại đủ, 05 cần kiểm toán độc lập trong môi trường cô lập, 06 cần xác nhận chất lượng oracle. Test nội bộ có nhãn riêng. Cấu hình phê duyệt chỉ từng thư mục. Không cấp trust chung và không coi audit hook là sandbox. Báo cáo giữ riêng cột kết quả engine và cổng. Gate PASS trên demo2 vẫn kèm Fuzz INCOMPLETE, vì lượt này không có mục tiêu fuzz. Gate đó không chứng minh coverage fuzz.

## Windows và RAM

|Thử riêng|Giây|RSS mẫu MiB|
|---|---:|---:|
|fuzzer|0.329|53.08|
|runner|0.463|62.56|
|solver|0.308|56.20|
|static|0.245|34.71|
|tree|2.722|99.62|
|trust|0.669|78.06|

Peak RSS main process EXE cuối 163.76 MiB. Fixture nhỏ, dữ liệu trên từng tiến trình thử, không cộng các đỉnh của các lần chạy khác nhau. Không chứng minh mức tối đa toàn hệ thống. Ngân sách mặc định 2048 MiB và DEEP 2560 MiB được giám sát bằng lấy mẫu. **hard_memory_limit=false**. Test cây thật và cancellation đạt. [Raw](raw/resources.json). Test QUICK ở EXE CANCELLED 3028 ms, TASK_TIMEOUT 21669 ms.

## Khả năng tái lập

Dùng Python 3.13 Windows x64. Trong workspace gồm các nhánh tương ứng và gói Desktop/tools, chạy desktop/setup-rc.ps1 vào thư mục mới. Dùng python.exe trong venv cho backend và CLI, desktop/build.ps1 -Python với chính interpreter đó và -Output thư mục mới. Chạy test tuần tự bằng python -m unittest discover -s rattel_be/tests -v, rồi haness_be/tests và desktop. Dùng profile riêng và khóa quyền thực thi theo thư mục cụ thể cho fixture đã duyệt. Không chạy AI trên source thật để kiểm thử. Hash test và source không phải chữ ký số.

## Điểm cần Anti quyết định trước phát hành

1. ADV chưa đủ 8/8. Yêu cầu Anti đối chiếu bản ZIP chuẩn và phần chưa thực hiện ở môi trường độc lập.
2. Xác minh oracle AI trong ngữ cảnh dự án thật. Test sinh không tự thành bằng chứng nghiệp vụ. Chỉ hỗ trợ đề xuất dữ liệu đơn giản cho hàm Python được nhận diện, giữ diff để review. Không coi Python hook là cô lập.
3. Môi trường hỗ trợ ở đây là Windows Python 3.13 trong venv riêng. Chưa xác nhận runtime 3.14, dashboard trên trình duyệt khác hay giới hạn RAM cứng.
4. Mã Desktop, tools và binary cần lấy từ bản lưu local. Không tự tạo nhánh repository mới cho thư mục ngoài Git. Giữ checkpoint RV02, hai nhánh RC và bộ bằng chứng này cho Anti.
