# Rattel v0.3 Alpha 1 · Ma trận capability và gate

| Capability | Cách chạy | Evidence và tác động vào gate |
|---|---|---|
| SMT/Z3 | Phân tích nguồn tĩnh trên tập con hỗ trợ; mapping rule, mệnh đề và fixture đã duyệt | `FORMAL_PROOF + VERIFIED` hoặc `FORMAL_COUNTEREXAMPLE + VIOLATED` mới đủ điều kiện. Khác scope, unknown và unsupported vẫn chưa xác minh. |
| AST, contract AST | Đọc nguồn, gọi công cụ v0.2 trong worker | `STATIC_ANALYSIS`, báo quan sát và giới hạn. |
| Unit test, fuzz | Đường dẫn synthetic được tin cậy, hash fixture thực thi được duyệt và Windows Job Object bắt buộc | `OBSERVED_TEST`. Lỗi runner/tác vụ nằm ở execution status. |
| Capability thiếu, production mode, oracle chưa duyệt | Mã dự án chưa được dispatch | Thiếu capability dẫn đến BLOCKED. Mode ngoài synthetic bị từ chối khi validate. Oracle thiếu xác nhận dẫn đến review. |
| Windows Job | Windows, áp dụng cho worker trước dispatch | Có giới hạn committed memory và cleanup cây. STANDARD 2 GiB, DEEP 3 GiB, hạ theo bộ nhớ khả dụng khi có psutil. |
| Evidence v2 | Checksum và context fingerprint | So khớp evidence mới; file legacy vẫn đọc được với reader v0.2. Replay descriptor có seed, replay động chưa được hỗ trợ. |
| AI | Kiểu dữ liệu proposal | Core không cần provider. AI_PROPOSED và CODE_INFERRED không cấp quyền cho gate. |

| Điều kiện | Gate |
|---|---|
| Có vi phạm xác nhận trong nghĩa vụ áp dụng được, kể cả optional | FAIL |
| Có nghĩa vụ bắt buộc áp dụng được và tất cả đã VERIFIED với bằng chứng hợp lệ | PASS |
| Nghĩa vụ bắt buộc bị block, timeout, hủy, vượt tài nguyên, không hỗ trợ, lỗi hệ thống hoặc stale | INCOMPLETE |
| Gate còn thiếu bằng chứng và có oracle chưa xác nhận, sau khi xét lỗi execution bắt buộc | NEEDS_REVIEW |
| Không có nghĩa vụ hoặc không có nghĩa vụ được đánh giá và không rơi vào các nhánh trên | NOT_EVALUATED |
| Chỉ có bằng chứng quan sát, hoặc chỉ có nghĩa vụ optional đạt | INCOMPLETE |

Bằng chứng optional thiếu hoặc stale không làm mất PASS đã có từ toàn bộ nghĩa vụ bắt buộc. Nếu các kết quả khác nhau cùng xuất hiện, FAIL có bằng chứng được ưu tiên trước PASS, sau đó mới xét các kết quả chưa đầy đủ.
