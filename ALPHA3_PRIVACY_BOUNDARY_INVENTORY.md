# Alpha 3 · Privacy boundary inventory

Theo dõi từ input đến thực thi, truyền và lưu dữ liệu. ENFORCED chỉ áp dụng cho seam ghi trong hàng tương ứng. PARTIALLY_ENFORCED còn kênh chưa bao phủ. BLOCKED là hành vi policy hiện hành. NOT_VERIFIED là thiếu bằng chứng runtime.

| Entry point | Input → execution → output/persistence | Trạng thái và bằng chứng |
|---|---|---|
| Rattel CLI | `check` và inspect đọc source qua guard. `verify-v3` đọc registry và witness có giới hạn, xuất JSON qua Core. | PARTIALLY_ENFORCED. Có test CLI integration và kiểm tra replay. Chưa kiểm mọi formatter CLI legacy. |
| Rattel HTTP | API hợp đồng, snippet, fuzz, history, v3. Fixture qua planner và HTTP JSON qua minimization. | PARTIALLY_ENFORCED. Pilot có đối chứng PASS/FAIL; còn route legacy chưa chạy trên đủ 12 kênh. |
| Rattel SSE | Legacy inspect giữ AST tĩnh và chặn project commands. V3 dùng cùng Core. | PARTIALLY_ENFORCED. Pilot SSE chạy thật. Phiên legacy yêu cầu project execution báo skip có lý do. |
| Desktop | Runner, external build, AI tool, history, diff và notes. | PARTIALLY_ENFORCED. Review tĩnh/parse. Rattel dùng BE, pipeline lệnh tùy ý dừng trước copy, AI đọc source theo grant. Chưa chạy GUI mới. |
| Dashboard Rattel/Haness | API base → localFetch → HTTP/SSE → text UI. | PARTIALLY_ENFORCED. Hai guard chạy trong Node với mock fetch. Đã bỏ font tải từ xa. Chưa nghiệm thu browser cache hoặc browser extension. |
| Legacy project runner | Inventory → AST/Z3 → report. Tool ngoài, project test và fuzz dừng trước dispatch. | ENFORCED ở inspect/command plan đã kiểm. |
| Legacy unit test | Command plan tại BE và Haness. | BLOCKED cho mã dự án không có OS isolation. Các test baseline mong đợi execution ghi trong delta. |
| AST/contract | Source guard → parser → findings → CLI/API/SSE/history. | PARTIALLY_ENFORCED. Có path, symlink và junction controls. Chưa đủ coverage toàn bộ formatter cũ. |
| Z3 | Symbolic solver → evidence. Replay cũ của arbitrary Python dừng. | PARTIALLY_ENFORCED. Vẫn có symbolic evidence; host replay BLOCKED. Witness/trace v3 mất dữ liệu cần cho replay không được cấp evidence. |
| Fuzz/PBT/stateful | Legacy runner hoặc v3 callable → Core. | BLOCKED với mã tùy ý. Callable tổng hợp Rattel-owned có SHA cố định, so lại tại bridge. |
| Integration | Registry/spec → loopback fixtures → projections → Evidence v2. SQLite riêng của worker. | ENFORCED trong pilot tổng hợp đã chạy. Không sử dụng database hiện hữu. |
| AI proposal/legacy AI | Context synthetic hoặc file grant → prompt pinned → provider/proposal. | PARTIALLY_ENFORCED. Có control đúng file và SHA. Codex CLI và SDK không chạy. Gemini live NOT_VERIFIED. |
| Haness | Task/AI tools/verifier → consumer Rattel → report/history. | PARTIALLY_ENFORCED. read_file/replace theo exact grant. Tool liệt kê/chạy lệnh/verify workspace bị từ chối khi không giới hạn được scope. |
| Replay | Evidence row → checksum/context/approval → adapter. | ENFORCED ở pilot v3. Hàng đã mất dữ liệu để replay bị chặn. Legacy host replay BLOCKED. |
| History | Rattel JSON/diff, Haness result và desktop record. | PARTIALLY_ENFORCED. Có đối chứng ghi/đọc JSON. Chưa xác minh tất cả history cũ và luồng GUI. |
| Cache | RAM, browser cache, cache runtime cũ. | NOT_VERIFIED toàn diện. Dashboard yêu cầu no-store; không có browser session trong lượt này. |
| Export | JSON, diff và pipeline ZIP. | PARTIALLY_ENFORCED. JSON/diff qua chính sách mới; legacy pipeline build/ZIP dừng trước tạo artifact. Chưa nghiệm thu export GUI. |
| Temporary artifacts | Worker/governor dùng pipes. SQLite và env worker trong phạm vi Job. | ENFORCED tại capture; Windows fixture cleanup đã kiểm. Không suy rộng đến ARBITRARY executable. |
| Git/release | Development diffs, evidence synthetic, manifest. | ENFORCED cho lần bàn giao này với rà soát diff/artifact. Metadata Alpha 2 và release cũ nguyên trạng. |
