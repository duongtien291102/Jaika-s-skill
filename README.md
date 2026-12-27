# Jaika-s-skill — Nhánh `negative-space-thingking`

Nhánh này lưu **chỉ riêng** bộ skill, rule, subagent và CLI kiểm tra ranh giới **Negative Space Thinking** (tư duy khoanh vùng những điều AI *không được phép làm*, *không được chạm*, *không được lưu*).

## Cấu trúc thư mục
```text
.agents/
├── skills/negative-space-thinking/
│   ├── SKILL.md                  # Quy trình 4 bước (Progressive Disclosure)
│   └── references/
│       ├── playbooks.md          # Mẫu cho Tool/MCP, Harness, Memory, Code
│       └── checklist.md          # Cổng kiểm tra trước khi hoàn thành
├── rules/negative-space-rules.md # Quy tắc luôn bật (always-on)
└── agents/negative-space-reviewer.md # Subagent chỉ-đọc chuyên audit ranh giới
tools/
└── ns_boundary_check.py          # CLI kiểm tra JSON tool schema & SKILL.md
tests/
└── test_ns_boundary_check.py     # Unit test (unittest, stdlib Python 3.10+)
```

## Cách sử dụng nhanh (Windows `D:\` & Linux)
```powershell
git clone -b negative-space-thingking https://github.com/duongtien291102/Jaika-s-skill.git D:\Jaika-negative-space
cd D:\Jaika-negative-space

# Kiểm tra file SKILL.md có định nghĩa ranh giới âm không
python tools/ns_boundary_check.py check-skill .agents/skills/negative-space-thinking/SKILL.md

# Kiểm tra file JSON định nghĩa MCP tools
python tools/ns_boundary_check.py check-tools path\to\tools.json

# Chạy bộ test
python -m unittest discover -s tests -v
```

> Trên Linux/macOS dùng `python3` thay cho `python` nếu cần.
