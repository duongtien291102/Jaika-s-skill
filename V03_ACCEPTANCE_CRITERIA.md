# Tiêu chí nghiệm thu v0.3

|Mốc|Điều kiện đạt|Ca âm / giới hạn|
|---|---|---|
|Alpha 1|Cùng obligation ID và bằng chứng cho CLI/API/SSE. Required thiếu capability, stale, timeout hoặc bị hủy không đạt gate. Canary thật kiểm tra stop/cleanup.|Fixtures v0.2 phải đọc được. Optional thiếu capability nêu rõ và không bị đếm là đạt. Trust revoked từ chối dispatch.|
|Alpha 2|Fixture đúng đạt; mutant tồn kho, chấm công, quota bữa ăn bị property/invariant bắt. Witness giữ seed, version, trace; replay tái hiện.|Hết ngân sách shrinking giữ witness gốc. Oracle xuất phát từ spec duyệt độc lập, không từ code.|
|Alpha 3|API loopback, DB tạm và hai stub kiểm tra schema, trạng thái cuối, policy và integrity. Deny giữ state không đổi, DB temp rollback/dọn sau lượt.|Không chạy trên tài khoản hoặc dữ liệu thật. Thiếu adapter hoặc DB ngoài scope báo UNSUPPORTED.|
|Alpha 4|Replay lịch concurrency và vị trí lỗi. Đối chiếu trace trước/sau để chứng minh restart và retry giữ đúng bất biến. Cùng idempotency key giữ một tác động.|Injected timeout phải phân biệt với timeout của governor. Không đếm retry chưa quan sát thành phục hồi. Chạy mặc định một scenario; giới hạn 4 worker trong fixture.|
|Beta|UI tách kết quả engine và gate; mutation score ghi số kill/survive/equivalent/timeout; đo performance so baseline cùng host. Các runtime còn lại chỉ cam kết theo matrix.|Coverage không chứng minh oracle. Dùng nhiều lượt lặp, ngưỡng performance do Product Owner duyệt sau baseline.|
|RC|Xác minh hash giữa source, binary, raw evidence, corpus, toolchain. Anti đánh giá độc lập theo cùng schema và phân loại các giới hạn.|Tất cả lỗi P0 hoặc false verified còn mở chặn RC. Không gom ca skipped vào số pass.|

Ở mỗi milestone, lưu source/spec/test/dependency hash, case ID, seed/lịch, expected/observed, verdict per obligation, peak RSS mẫu, wall time và trạng thái hỗ trợ. Đếm riêng FP, FN, INCOMPLETE, UNSUPPORTED và môi trường lỗi. Không truyền verdict qua boolean duy nhất.
