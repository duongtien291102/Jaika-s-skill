# Ma trận capability v0.3

|ID|Đã có ở v0.2|Phạm vi cần bổ sung|Giới hạn dự kiến|
|---|---|---|---|
|RV03-01|Hypothesis runner riêng, fuzz Python/JS|Generator theo profile, shrinking, seed replay, JS/TS adapter|Không tái lập qua mọi version/toolchain|
|RV03-02|Hợp đồng Python và tập con spec|Invariant hàm, đối tượng, collection, API, database, chuỗi thao tác|Chỉ fixture và adapter được duyệt|
|RV03-03|SMT và bằng chứng witness, test AI|Oracle riêng và so sánh differential|Không suy ra đặc tả từ code hiện tại|
|RV03-04|Gate, history, file hash, trust, governor|Schema nghĩa vụ required/optional, evidence, replay|Report v0.2 thiếu provenance giữ trạng thái chưa xác minh|
