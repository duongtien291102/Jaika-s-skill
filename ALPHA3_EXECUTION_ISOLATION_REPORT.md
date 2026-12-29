# Alpha 3 · Execution isolation

| Cơ chế | Vai trò đã xác minh |
|---|---|
| Privacy Guard | Chặn path/endpoint ngoài scope trước IO. Kiểm file grant, prompt digest và trường được phép đưa vào evidence. |
| Resource Governor | Deadline, RAM, byte limit, cleanup. Protocol stdout/stderr dùng bộ đệm RAM có giới hạn. |
| Windows Job Object | Gắn worker vào Job, quản lý committed-memory limit và cây tiến trình. RSS lấy mẫu riêng. |
| Filesystem/network isolation | Chưa có profile OS đã xác minh cho project executable tùy ý. Đường thực thi tương ứng fail closed. |

Host kiểm thử chạy Windows 11 Home Single Language 10.0.26300. Không thấy launcher Windows Sandbox ở đường dẫn hệ thống chuẩn. AppContainer và Windows Sandbox được đánh giá trên tài liệu; chưa provision hoặc xác minh profile hiện tại. Không thay đổi thiết lập Windows, ACL hoặc firewall. [Windows Sandbox](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/), [AppContainer isolation](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation), [Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects).

- Kiểm tra OS thực trên fixture tổng hợp: tạo symlink/junction trỏ tới thư mục fixture ngoài root và xác nhận từ chối trước read. Không đụng nguồn dữ liệu doanh nghiệp.
- Kiểm tra sao chép an toàn đường thực thi: cấp trust cho synthetic arbitrary fixture, gắn spy vào worker launch và thấy không launch. Compensation là static analysis và fixture Rattel-owned ghim SHA, không phải chạy unrestricted.
- Positive controls: capture stdout/stderr của bootstrap nội bộ, tràn byte limit, Job Object timeout/cancel và child cleanup. Bộ test dùng fixture hợp lệ, có quan sát được marker nhằm kiểm detector.
- Hành vi đọc file/SQLite ngoài quyền và outbound từ executable tùy ý không phát sinh vì launcher từ chối trước process creation. Điều này xác minh policy denial. Cơ chế filesystem/network isolation cho executable được chạy vẫn NOT_VERIFIED.

Điều kiện mở lại runtime bị chặn là một profile filesystem/network isolation có thể xác minh bằng canary kỹ thuật trong môi trường được cho phép.
