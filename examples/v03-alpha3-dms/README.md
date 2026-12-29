# Alpha 3 · Cấu hình onboarding

**CONFIG_EXAMPLE** cho .NET, Node.js, Laravel và Go. Runtime hiện chấp nhận fixture HTTP tổng hợp do Rattel sở hữu. Adapter chấp nhận executable profile tùy ý chỉ sau khi có cơ chế xác minh OS filesystem/network phù hợp. Mọi cấu hình sau đều là tài liệu giao diện, chưa được thực thi.

| Stack | Artifact chỉ định | Điều kiện trước khi kết nối |
|---|---|---|
| .NET | Manifest trỏ tới artifact test host đã build, readiness và OpenAPI JSON cục bộ | Host bind loopback, test repository tách biệt, state projection đã duyệt. |
| Node.js | Entry point đã build, argv cố định, schema JSON hoặc OpenAPI JSON | Dependency chuẩn bị trước, không npm install khi verify, state/auth tổng hợp. |
| Laravel | Entry point fixture PHP riêng, schema và catalog operation | Profile cô lập cấu hình, session/cache tổng hợp, không đọc .env dự án. |
| Go | Binary fixture đã build, flags loopback và catalog operation | Snapshot API tổng hợp, readiness và ownership service được xác nhận. |

Khi capability launch tương ứng khả dụng, trỏ manifest tới executable profile đã duyệt; cung cấp schema/operation IDs và map chúng vào STS v2 đang dùng. Không chuyển test native sang Python. Trong pilot hiện có, chạy Python Windows với PYTHONPATH trỏ vào Rattel BE development đã checkout rồi dùng:

~~~powershell
python examples/v03-alpha3-dms/verify_pilot.py --out "$env:TEMP/alpha3-pilot.json"
~~~

Đường dẫn output cần chưa tồn tại. Chỉ dùng fixture tổng hợp. SQLite nằm trong thư mục tạm do Rattel tạo. Kết quả không xác minh database hiện hữu.
