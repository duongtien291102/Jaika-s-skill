# Jaika-s-skill — Nhánh `haness_be`

Backend **Coding Agent Harness** định tuyến **Gemini Carbon + Gemini Hydrogen** để tiết kiệm token, kết hợp 4 cổng kiểm chứng tất định **0-token**, rào chắn Negative Space, bộ `.agents/` (`hooks.json`, `carbon-architect`, `hydrogen-coder`) và HTTP JSON API server (`:8766`) cho nhánh `haness_fe`.

## Cách tiết kiệm token với Carbon + Hydrogen
1. **Lớp 0-token (Python nội bộ):** Chặn đường dẫn `.env`/vượt thư mục, chặn lệnh nguy hiểm, quét secret lộ, kiểm tra cú pháp AST và chạy `unittest` hoàn toàn không tốn token LLM.
2. **Gemini Carbon (`gemini-4-carbon`, `high`):** Chỉ gọi **1 lần lúc đầu** để lập `TaskPlan` + khóa `allowed_paths`, và chỉ gọi lại khi Hydrogen thất bại **2 lần liên tiếp** (chỉ truyền *compact diff + lỗi rút gọn*, không gửi toàn bộ lịch sử chat).
3. **Gemini Hydrogen (`gemini-4-hydrogen`, `medium`):** Xử lý phần viết code, sửa nhỏ (`replace_in_file`), viết test và retry nhanh.

## 3 cách sử dụng trên Windows (`D:\`) & Linux
### Cách 1: Chạy trực tiếp trên Antigravity Orchestrator (tiện nhất)
- Trong **Antigravity App / IDE**: chọn **Orchestrator** → `Planner = Gemini Carbon (High)`, `Executor = Gemini Hydrogen (Medium/High)` *(hoặc Gemini Helium nếu gói tài khoản hỗ trợ để tối ưu token hơn nữa)*.
- Trong **`agy` CLI**: gõ `/model`, chọn **Orchestrator**, dùng mũi tên chọn Carbon (Planner) và Hydrogen (Executor).

### Cách 2: Gắn `.agents/` vào dự án
Chép `AGENTS.md` và thư mục `.agents/` cùng `ns_harness/` vào dự án trên ổ `D:` — `hooks.json` sẽ tự chặn lệnh nguy hiểm và kiểm chứng trước khi agent dừng.

### Cách 3: Chạy CLI & API server cho `haness_fe`
```powershell
git clone -b haness_be https://github.com/duongtien291102/Jaika-s-skill.git D:\Jaika-haness-be
cd D:\Jaika-haness-be

# Chạy mô phỏng tiết kiệm token (offline, 0 USD)
python -m ns_harness budget-demo
python -m ns_harness budget-demo --scenario carbon_escalation

# Kiểm chứng workspace 4 cổng (0 token)
python -m ns_harness verify --compact

# Khởi động API cho nhánh haness_fe
python -m ns_harness serve --port 8766

# Chạy với API thật (cần GEMINI_API_KEY)
set GEMINI_API_KEY=your_key_here
python -m ns_harness run "Viết hàm kiểm tra mã giảm giá và unit test"
```
