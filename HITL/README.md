# Churn Risk — Human-in-the-Loop Workflow

**Họ và tên:** Nguyễn Thừa Tuân  
**Mã sinh viên:** 2A202601330

Project xây dựng một workflow đánh giá **churn risk** của khách hàng bằng LangGraph, có kết hợp agent reasoning, confidence score, hard policy rule và cơ chế **Human-in-the-Loop (HITL)**.

Workflow có thể tự động thực hiện action khi confidence đủ cao, hoặc dừng lại để con người kiểm tra và quyết định **Approve / Reject / Edit**. Toàn bộ quyết định đều được lưu vào audit log để theo dõi lịch sử.

## Cấu trúc project

    HITL/
    ├── README.md
    ├── REFLECTIONS.md
    ├── requirements.txt
    ├── .gitignore
    └── src/
        ├── app.py            # Giao diện Streamlit để Approve / Reject / Edit
        ├── graph.py          # LangGraph workflow và các node xử lý
        ├── models.py         # AuditEntry và xử lý audit log
        ├── test_graph.py     # Các test tự động
        └── audit_log.json    # Lưu lịch sử audit

## 1. Cài dependency

Yêu cầu Python 3.10 trở lên.

Chạy từ thư mục `HITL/`:

    python -m venv .venv

Windows:

    .venv\Scripts\Activate.ps1

Sau đó cài thư viện:

    pip install -r requirements.txt

## 2. Chạy workflow

Có thể chạy trực tiếp workflow mà không cần Streamlit:

    python src/graph.py

Script sẽ:

- Build LangGraph workflow.
- Chạy thử với một khách hàng mẫu.
- In ra `proposed_action`.
- In `confidence_score`.
- In reasoning của agent.
- Cho biết action được tự động thực hiện hay workflow bị pause để chờ human review.

## 3. Chạy Streamlit UI

Chạy:

    streamlit run src/app.py

Sau đó mở:

    http://localhost:8501

Trong giao diện:

1. Chọn khách hàng ở sidebar.
2. Bấm **Run agent evaluation**.
3. Xem action mà agent đề xuất.
4. Nếu cần human review thì chọn **Approve**, **Reject** hoặc **Edit**.

## 4. Confidence threshold

Project đang sử dụng:

    CONFIDENCE_THRESHOLD = 0.85

Logic:

    confidence >= 0.85
            ↓
       Auto-execute

    confidence < 0.85
            ↓
       Human review

Tuy nhiên confidence không phải điều kiện duy nhất để quyết định action.

## 5. Hard policy rule

Trong `route_action()` có một rule được kiểm tra **trước confidence**.

Nếu:

    proposed_action == "increase_credit_limit"

thì workflow **luôn yêu cầu human review**, kể cả khi agent có confidence rất cao, ví dụ `0.99`.

Đây là **Policy Override**.

Tức là hard policy rule luôn thắng confidence của agent.

Mục đích là không cho agent tự ý thực hiện những action có rủi ro cao chỉ vì model đang có confidence cao.

## 6. Approve / Reject / Edit

Khi workflow cần human review, Streamlit sẽ hiển thị Action Card gồm:

- `customer_id`
- `proposed_action`
- `confidence`
- `reasoning`

Có 3 lựa chọn:

### Approve

Bấm **Approve**.

Workflow cập nhật:

    human_decision = "approve"

Sau đó resume graph.

Action sẽ được thực hiện đúng theo giá trị agent đề xuất.

### Reject

Bấm **Reject**.

Workflow cập nhật:

    human_decision = "reject"

Sau đó resume graph.

Action sẽ bị từ chối và **không được thực hiện**.

### Edit

Nhập số tiền mới vào **Edited amount**, sau đó bấm **Edit & Approve**.

Workflow sử dụng:

    human_decision = "edit"
    edited_amount = ...

Action sau đó được thực hiện với giá trị mới do người dùng chỉnh sửa thay vì giá trị ban đầu của agent.

Mỗi lần workflow resume, node `execute_high_risk_action` sẽ đọc `human_decision` để quyết định thực hiện hay abort action.

Sau đó quyết định cũng được ghi vào audit log.

## 7. Audit log

Audit log nằm tại:

    src/audit_log.json

Mỗi lần có quyết định mới, project sẽ thêm một `AuditEntry` mới vào log.

Các trường chính gồm:

- `timestamp`
- `agent_id`
- `action`
- `confidence`
- `reviewer_id`
- `decision`

Các trường hợp được ghi log gồm:

- Auto-approve
- Approve
- Reject
- Edit

Audit log được thiết kế theo hướng **append-only**, tức là khi ghi thêm entry mới thì lịch sử cũ không bị xóa.

## 8. Chạy test

Từ thư mục `HITL/`:

    cd src
    python -m unittest test_graph -v

Có tổng cộng 10 test, tập trung vào các trường hợp chính của workflow:

- State không bị mất khi interrupt.
- Hard policy rule luôn thắng confidence cao.
- Auto-execute khi confidence đủ cao.
- Escalation khi confidence thấp.
- Approve.
- Reject.
- Edit.
- Audit log không bị ghi đè khi ghi nhiều lần.

Test sử dụng file audit log tạm nên không ảnh hưởng đến:

    src/audit_log.json

## 9. Chạy nhanh

Nếu đã cài dependency thì chỉ cần:

    streamlit run src/app.py

Sau đó mở:

    http://localhost:8501

## 10. Lưu ý bảo mật

Project hiện tại **không sử dụng API key, token hoặc credential**.

Phần agent reasoning đang được mock nên chưa gọi LLM thật.

File `.gitignore` đã loại trừ:

    .venv/
    venv/
    __pycache__/
    *.pyc
    .env
    .env.*
    *.key
    *.pem

Mục đích là tránh commit nhầm environment hoặc secret nếu project sau này được mở rộng để sử dụng LLM thật.