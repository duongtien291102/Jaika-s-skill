# Đồng bộ phát hành v0.2

|Workspace directory|Branch tại RC1|Commit đã xác minh trên local và remote|Ahead / behind|
|---|---|---|---|
|adversarial-corpus|adversarial-corpus|bdfb188dabd31cab4b814aa8377470682d4d714a|0 / 0|
|haness_be|haness_be|5799b436ee0965bb110bae15e4cfc4d04d70aef1|0 / 0|
|haness_fe|haness_fe|074fcfbe5a62453560e348a3056ea8d15d44f1cb|0 / 0|
|negative-space-thingking|negative-space-thingking|bd9ae56c561d784d6bd7e3c05ce71b983a3ad244|0 / 0|
|phonebox|phonebox|5828d7547f56173bee78ae0fdafee030f1feef5a|0 / 0|
|rattel_be|rc/rattel-v02-rv02|07249f24a24c39ff60da514c865658cbbec3878a|0 / 0|
|rattel_fe|rc/rattel-v02-rv02-dashboard|598b6d856a44e4734f56a84d84b0e2178392e16d|0 / 0|

|Workspace root|jaika_workspace|4211cdbc4f63bd27ddbcf2557471b6abd201514f (source); commit metadata do tag rattel-v0.2.0 xác định|Đối chiếu sau push|

Workspace branch dựa trên commit main rỗng. Tệp desktop, tools, skills, examples, hướng dẫn, test ở desktop/examples và cấu hình entrypoint được quản lý theo layout gốc. Script start-demo.ps1 ở root. Không có scripts/ và tests/ độc lập ở root. Các bộ tests của component vẫn ở branch tương ứng. Không đưa nested Git, artifact build hoặc cache vào nhánh workspace. Duy nhất một ZIP Windows được công bố qua Release.

Freeze local đã kiểm tra khả năng đọc bundle của bảy component và đối chiếu byte của tệp nghiệm thu. Worktree của component sạch ngoại trừ cache Python không theo dõi trong corpus. Local root ban đầu vẫn được giữ nguyên; worktree release ở vị trí riêng. Không có merge conflict, không cập nhật stable branch sang RC và không force push.

Các commit mới được rà soát nội dung/chữ ký mẫu bí mật trước khi push. Không kiểm toán toàn bộ lịch sử cũ. Báo cáo công khai đã bỏ đường dẫn và định danh riêng. Log thô, dữ liệu thử nghiệm, backup và báo cáo gốc giữ trong bộ lưu kiểm toán local. Không đổi visibility.
