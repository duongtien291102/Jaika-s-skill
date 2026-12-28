# Rattel v0.3 — ARCHITECTURE_REVIEW_READY

Baseline: release tag rattel-v0.2.0 vẫn trỏ `99f11c918fe912e80e7a36684b8adc0f99d9f680`. EXE, Windows ZIP và archive corpus khớp SHA-256 đã chốt; baseline regression v0.2 là 185/185. Lượt này chỉ sửa ignore rules, bỏ hai bản coverage phát sinh khỏi nhánh phát triển và cập nhật tài liệu. Không triển khai production code v0.3.

## Tích hợp Git Hygiene

|Component|Anti commit|Parent|HEAD tích hợp|Remote branch|
|---|---|---|---|---|
|rattel_be|2888b13a34b3862b5530fdd2caa02d845cf102fb|07249f24a24c39ff60da514c865658cbbec3878a|189d73e47ccaa0371ec2287206833f8bd0275991|develop/rattel-be-v0.3|
|rattel_fe|2cc19f2d9b7d05948c6d4eb7daf8ba0a117045c0|598b6d856a44e4734f56a84d84b0e2178392e16d|da48fa4728fb51c03e1ad821f6b2a9bfa17e7d13|develop/rattel-fe-v0.3|
|haness_be|e20082fcbcd7d0ddb3edc4158fae042edb4f4bd1|5799b436ee0965bb110bae15e4cfc4d04d70aef1|6be0df01b8d1e872c92f22ca9b374d7a2e6d94c3|develop/haness-be-v0.3|
|haness_fe|788f4cb800f597a530cca0936109d2d2cdae7043|074fcfbe5a62453560e348a3056ea8d15d44f1cb|6ed94c86ec8bc9b33713c32bbaaeb2a2a097f9a5|develop/haness-fe-v0.3|
|adversarial-corpus|35443754e6fff21b78fea2c102779fb593627fe1|bdfb188dabd31cab4b814aa8377470682d4d714a|18622c4fdc3125e22accbc4f4217c9536b5378ab|maintenance/adversarial-corpus-hygiene|
|phonebox|a7ef11a64d838372ac132a8f408b2bde0c7d3855|5828d7547f56173bee78ae0fdafee030f1feef5a|eeb14e2b20dea66e3cc3a708f303938c1a765332|maintenance/phonebox-hygiene|

Mỗi HEAD khớp remote. Tích hợp fast-forward qua commit của Anti rồi thêm commit thu hẹp ignore. Các nhánh bàn giao local của Anti được giữ nguyên. Workspace dùng nhánh develop/jaika-workspace-v0.3; commit thiết kế chính `27517099ab476662deab3e1e34e382ecd33ab577`. Root phát hành jaika_workspace giữ nguyên.

**Ignore review.** Cache bytecode, pytest/Hypothesis, coverage output, dependency, IDE và build directories chỉ mang nghĩa artifact. Các bổ sung build, dist, IDE và coverage được neo đúng cấp root nơi phù hợp. Thay `*.log` bằng log trong thư mục output. Thay env wildcard bằng các tên root cục bộ cụ thể và `/.env.*.local`; example và fixture vẫn hiện. Khoá local của Python ở `/.local-keys`; rule chung không che các PEM test. PhoneBox bỏ `*.txt` cũ để text fixture/evidence thấy được. Coverage ignore của PhoneBox chỉ áp dụng các đường Cobertura do collector sinh. Workspace chỉ loại checkouts con theo đúng đường dẫn root; source, runner, spec, lock, examples, fixture và evidence ở thư mục tài liệu vẫn thấy được.

**Kiểm tra.** git check-ignore trên fixture path mẫu và danh sách tracked thực tế. Cả sáu component không có tracked path khớp ignore. Chỉ diff .gitignore và hai file coverage trùng byte; rà commit được push, không thay ref ổn định hoặc tag release. Không chạy lại regression Rattel/Haness vì runtime, test và lock không đổi. Bundle đọc được lưu ngoài workspace. Không viết lại lịch sử.

## PhoneBox — tái tạo Cobertura

Chạy `dotnet test agent/PhoneBox.Agent.Tests --filter FullyQualifiedName~RuleTests --collect:"XPlat Code Coverage" --settings tests/agent/coverage.runsettings --results-directory <temp>` trên bản sao từ Anti commit bằng SDK 10.0.301 và thư mục build riêng. Lần chạy toàn bộ agent được dừng sau khi lượt mục tiêu chứng minh khả năng tạo XML; chưa có kết quả full suite. Lượt mục tiêu đầu dùng chung output build không thu được dòng coverage, nên đã chạy lại với output riêng. Đã sinh Cobertura hợp lệ, 3614/64455 dòng, 5.60% line coverage. Kết quả runner: Passed!  - Failed:     0, Passed:   214, Skipped:     0, Total:   214, Duration: 6 s - PhoneBox.Agent.Tests.dll (net10.0). Đây là artifact mới, không yêu cầu khớp byte hoặc cùng tỷ lệ với artifact cũ. Hai path bị bỏ trước đó cùng trỏ blob `6be8e90b39649440ab7c0e64ba9022a287b19576` ở parent, vẫn đọc được từ commit đã phát hành.

Log và Cobertura giữ ở backup local. SHA-256 báo cáo mới `7bb679957c83d1421cd2074a1218a0318ebfe11b09112eeb18e16c5f3701b480`; log `c4e5e82afa7ae611168b577486c7cd341c1890d672a9fb996db3fef55c3e9d8c`. Không push log hay XML sinh lại.

## Architecture delta và quyết định

- [Kiến trúc chung](V03_ARCHITECTURE.md) và [engine interface](V03_ENGINE_INTERFACE.md) hợp nhất foundation, business, integration, resilience và quality. Planner, policy trust, governor, evidence và gate dùng chung. [Business spec](V03_BUSINESS_SPEC_DESIGN.md) chốt provenance và miền semantic cho review.
- [Mốc triển khai](V03_IMPLEMENTATION_PLAN.md) và [acceptance](V03_ACCEPTANCE_CRITERIA.md) chia Alpha 1–4, Beta, RC; mỗi mốc có fixture đúng/lỗi và raw evidence riêng. [Capability matrix](V03_CAPABILITY_MATRIX.md) giới hạn Python trước, API loopback/SQLite tạm và adapter tuỳ chọn.
- [Benchmark](V03_BENCHMARK_PLAN.md) có bảy nhóm tổng hợp, oracle độc lập, FP/FN và ngưỡng profile 2–3 GiB; [risk register](V03_RISK_REGISTER.md) nêu thứ cần trì hoãn nếu vượt ngân sách.
- Cần Product Owner chốt domain pilot và owner rule/oracle; required/optional gate policy; SQLite+loopback là mức tối thiểu; JS/TS PBT/DB ngoài SQLite là phần có điều kiện; ngân sách performance và retention; quyền thực thi scenario resilience. Chờ architectural review trước khi viết runtime.
