# Churn Risk — Human-in-the-Loop Workflow

LangGraph workflow đánh giá churn risk khách hàng, kết hợp agent reasoning, confidence
routing, hard policy rules, human approval qua Streamlit và audit logging.

## Cấu trúc project

```
HITL/
├── README.md
├── REFLECTIONS.md
├── requirements.txt
├── .gitignore
└── src/
    ├── app.py           # Streamlit approval interface (Approve/Reject/Edit)
    ├── graph.py         # GraphState, evaluate_customer, route_action, execute_*, compile graph
    ├── models.py        # AuditEntry (Pydantic) + đọc/ghi audit_log.json (append-only)
    ├── test_graph.py    # Test tự động
    └── audit_log.json   # Audit trail (append-only)
```

## 1. Cài dependency

Yêu cầu Python 3.10+. Chạy từ thư mục `HITL/`:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 2. Chạy LangGraph workflow (không cần UI)

```bash
python src/graph.py
```

Script này build graph, invoke với một khách hàng mẫu, rồi in ra `proposed_action`,
`confidence_score`, `reasoning`, và cho biết graph đã auto-execute hay đang **paused** chờ
human review.

## 3. Chạy Streamlit UI

```bash
pip install -r requirements.txt
streamlit run src/app.py
```

Mở `http://localhost:8501`, chọn khách hàng ở sidebar, bấm **Run agent evaluation**.

## 4. Confidence threshold đang dùng

`CONFIDENCE_THRESHOLD = 0.85` (định nghĩa ở đầu [`src/graph.py`](src/graph.py)).

- `confidence_score >= 0.85` → auto-execute.
- `confidence_score < 0.85` → escalate, bắt buộc human review.

## 5. Hard policy rule

`route_action()` trong [`src/graph.py`](src/graph.py) kiểm tra policy **trước** khi xét
confidence:

> `proposed_action == "increase_credit_limit"` → luôn route sang human review
> (`execute_high_risk_action`), **bất kể confidence cao đến đâu** (kể cả 0.99).

Đây là Policy Override — hard rule luôn thắng confidence của agent, để một model tự tin sai
không thể tự ý tăng hạn mức tín dụng.

## 6. Cách Approve, Reject, Edit

Khi graph dừng trước `execute_high_risk_action` (đang chờ review), Streamlit UI hiện Action
Card (`customer_id`, `proposed_action`, `confidence`, `reasoning`) cùng 3 nút:

- **Approve** → `graph.update_state(config, {"human_decision": "approve"})` rồi
  `graph.invoke(None, config)` để resume; action được thực thi với giá trị agent đề xuất.
- **Reject** → tương tự với `"human_decision": "reject"`; action bị abort, không thực thi.
- **Edit** → nhập số tiền mới ở ô "Edited amount" rồi bấm **Edit & Approve** →
  `human_decision="edit"` kèm `edited_amount`; action được thực thi với giá trị đã sửa thay vì
  giá trị agent đề xuất ban đầu.

Mỗi lần resume, node `execute_high_risk_action` đọc `state["human_decision"]` để quyết định
execute hay abort, rồi ghi một `AuditEntry` mới.

## 7. Audit log lưu ở đâu

Tại [`src/audit_log.json`](src/audit_log.json). Mỗi quyết định (auto-approve, approve,
reject, edit) được `append_audit_entry()` (trong `src/models.py`) đọc file hiện có, nối thêm
entry mới, rồi ghi lại toàn bộ danh sách — **không bao giờ ghi đè** lịch sử cũ. Mỗi entry gồm:
`timestamp`, `agent_id`, `action`, `confidence`, `reviewer_id`, `decision`.

## Ví dụ chạy nhanh

```bash
pip install -r requirements.txt
streamlit run src/app.py
```

## Kiểm tra tự động

```bash
cd src
python -m unittest test_graph -v
```

10 test bám theo checklist "Kiểm tra kết quả" của lab: state không mất khi interrupt, hard
rule thắng confidence cao, auto-execute, escalation khi confidence thấp, cả 3 luồng
Approve/Reject/Edit, và audit log không bị ghi đè qua nhiều lần ghi. Test dùng file audit log
tạm, không đụng vào `audit_log.json` thật.

## Lưu ý bảo mật

Project không dùng API key, token hay credential nào (agent reasoning là mock, không gọi LLM
thật). `.gitignore` loại trừ `.venv/`, `__pycache__/`, và mọi file `.env`/`*.key`/`*.pem` để
tránh commit nhầm secret trong tương lai nếu project được mở rộng để gọi LLM thật.
