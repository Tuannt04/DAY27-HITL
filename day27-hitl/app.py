import streamlit as st

from graph import CONFIDENCE_THRESHOLD, build_graph
from models import load_audit_log

MOCK_CUSTOMERS = {
    "CUST001": {"name": "Nguyễn Văn A", "toi": 150_000_000.0, "churn_probability": 0.78},
    "CUST002": {"name": "Trần Thị B", "toi": 40_000_000.0, "churn_probability": 0.35},
    "CUST003": {"name": "Lê Văn C", "toi": 90_000_000.0, "churn_probability": 0.55},
    "CUST004": {"name": "Phạm Thị D", "toi": 60_000_000.0, "churn_probability": 0.68},
}

ACTION_META = {
    "send_email": {"icon": "📧", "label": "Gửi email chăm sóc"},
    "increase_credit_limit": {"icon": "💳", "label": "Tăng hạn mức tín dụng"},
}

DECISION_META = {
    "approve": {"icon": "✅", "label": "Đã đồng ý"},
    "reject": {"icon": "❌", "label": "Đã từ chối"},
    "edit": {"icon": "✏️", "label": "Đã chỉnh sửa & đồng ý"},
    "auto_approved": {"icon": "🤖", "label": "Tự động duyệt"},
}

st.set_page_config(page_title="Churn Risk HITL", page_icon="🛡️", layout="wide")

st.markdown(
    """
    <style>
    div[data-testid="stMetric"] {
        background: rgba(127, 127, 127, 0.08);
        border-radius: 12px;
        padding: 0.75rem 1rem;
    }
    .risk-chip {
        display: inline-block;
        padding: 0.2rem 0.8rem;
        border-radius: 999px;
        font-size: 0.8rem;
        font-weight: 600;
        letter-spacing: 0.02em;
        white-space: nowrap;
    }
    .risk-chip.low { background: rgba(34, 197, 94, 0.15); color: #16a34a; }
    .risk-chip.high { background: rgba(239, 68, 68, 0.15); color: #dc2626; }
    </style>
    """,
    unsafe_allow_html=True,
)

if "graph" not in st.session_state:
    st.session_state.graph = build_graph()

graph = st.session_state.graph

st.title("🛡️ Churn Risk — Human-in-the-Loop Workflow")
st.caption(
    "Agent đề xuất hành động → chính sách cứng + độ tin cậy quyết định luồng đi → "
    "con người phê duyệt hành động rủi ro cao."
)

with st.sidebar:
    st.subheader("👤 Người vận hành")
    reviewer_id = st.text_input("Mã người vận hành", value="operator_01")

    st.divider()
    st.subheader("🧑‍💼 Khách hàng")
    customer_id = st.selectbox("Chọn khách hàng", list(MOCK_CUSTOMERS.keys()))
    customer = MOCK_CUSTOMERS[customer_id]
    st.metric("TOI", f"{customer['toi']:,.0f}")
    st.metric("Xác suất rời bỏ", f"{customer['churn_probability']:.0%}")
    run = st.button("▶️ Chạy đánh giá agent", use_container_width=True, type="primary")

config = {"configurable": {"thread_id": customer_id}}

if run:
    initial_state = {
        "customer_id": customer_id,
        "customer_name": customer["name"],
        "toi": customer["toi"],
        "churn_probability": customer["churn_probability"],
        "human_decision": None,
        "edited_amount": None,
        "reviewer_id": reviewer_id,
        "executed": False,
        "execution_note": None,
    }
    graph.invoke(initial_state, config)

snapshot = graph.get_state(config)

if snapshot.values:
    state = snapshot.values
    pending = bool(snapshot.next)
    action = state.get("proposed_action", "-")
    meta = ACTION_META.get(action, {"icon": "❓", "label": action})
    confidence = state.get("confidence_score", 0.0)

    with st.container(border=True):
        st.subheader("🧠 Kết quả đánh giá của Agent")
        header_col, chip_col = st.columns([4, 1])
        with header_col:
            st.markdown(f"### {meta['icon']} {meta['label']}")
            st.caption(f"Mã hệ thống: `{action}`")
        with chip_col:
            if pending:
                st.markdown('<span class="risk-chip high">Cần con người xem xét</span>', unsafe_allow_html=True)
            else:
                st.markdown('<span class="risk-chip low">Tự động thực hiện</span>', unsafe_allow_html=True)

        col1, col2, col3 = st.columns(3)
        col1.metric("Khách hàng", state.get("customer_id", "-"))
        col2.metric("Độ tin cậy", f"{confidence:.2f}")
        col3.metric("Ngưỡng auto-execute", f"{CONFIDENCE_THRESHOLD:.2f}")
        st.progress(min(max(confidence, 0.0), 1.0))

        st.markdown(f"**Diễn giải của agent:** {state.get('reasoning', '-')}")
        if state.get("action_amount"):
            st.markdown(f"**Số tiền đề xuất:** {state['action_amount']:,.0f}")

    if pending:
        st.warning("⏸️ Hành động rủi ro cao đang tạm dừng, chờ người vận hành quyết định.")
        with st.container(border=True):
            st.markdown("#### Quyết định của bạn")
            approve_col, reject_col, edit_col = st.columns(3)

            if approve_col.button("✅ Đồng ý", type="primary", use_container_width=True):
                graph.update_state(config, {"human_decision": "approve", "reviewer_id": reviewer_id})
                graph.invoke(None, config)
                st.rerun()

            if reject_col.button("❌ Từ chối", use_container_width=True):
                graph.update_state(config, {"human_decision": "reject", "reviewer_id": reviewer_id})
                graph.invoke(None, config)
                st.rerun()

            with edit_col:
                edited_amount = st.number_input(
                    "Số tiền sau chỉnh sửa",
                    min_value=0.0,
                    value=float(state.get("action_amount") or 0),
                    step=1_000_000.0,
                )
                if st.button("✏️ Chỉnh sửa & Đồng ý", use_container_width=True):
                    graph.update_state(
                        config,
                        {
                            "human_decision": "edit",
                            "edited_amount": edited_amount,
                            "reviewer_id": reviewer_id,
                        },
                    )
                    graph.invoke(None, config)
                    st.rerun()
    elif state.get("execution_note"):
        st.success(f"✅ {state['execution_note']}")
else:
    st.info("👈 Chọn khách hàng ở thanh bên rồi bấm **Chạy đánh giá agent** để bắt đầu.")

st.divider()
st.subheader("📋 Audit Trail — Nhật ký kiểm toán")

log = load_audit_log()
if log:
    display_rows = [
        {
            "Thời gian": entry["timestamp"],
            "Agent": entry["agent_id"],
            "Hành động": entry["action"],
            "Độ tin cậy": entry["confidence"],
            "Người duyệt": entry["reviewer_id"],
            "Quyết định": (
                f"{DECISION_META.get(entry['decision'], {'icon': '❔'})['icon']} "
                f"{DECISION_META.get(entry['decision'], {'label': entry['decision']})['label']}"
            ),
        }
        for entry in reversed(log)
    ]
    st.dataframe(display_rows, use_container_width=True, hide_index=True)
else:
    st.info("Chưa có audit entry nào.")
