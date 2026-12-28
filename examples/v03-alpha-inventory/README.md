# Alpha 1 · Bài mẫu tồn kho

Bài mẫu tổng hợp mô hình hóa một mệnh đề đơn giản: tăng tồn kho một đơn vị. Metadata người duyệt chỉ thuộc fixture kiểm thử. Mở PowerShell với Python venv của Rattel v0.3 đang hoạt động, rồi chạy từ thư mục workspace.

~~~powershell
python -m rattel_verify.cli verify-v3 ./examples/v03-alpha-inventory --registry registry.json --require-job
~~~

Mong đợi PASS và FORMAL_PROOF. Kiểm tra đối chứng trong bản sao tạm bằng cách đổi `return x+1` thành `return x`. Mong đợi FAIL, FORMAL_COUNTEREXAMPLE và mã thoát 1. PASS trả mã 0, các gate còn lại hoặc input lỗi trả mã 2.
