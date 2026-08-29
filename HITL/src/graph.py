from datetime import datetime, timezone
from typing import Optional, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from models import AuditEntry, append_audit_entry

AGENT_ID = "churn-risk-agent"
CONFIDENCE_THRESHOLD = 0.85


class GraphState(TypedDict):
    customer_id: str
    customer_name: str
    toi: float
    churn_probability: float
    proposed_action: str
    action_amount: Optional[float]
    confidence_score: float
    reasoning: str
    human_decision: Optional[str]
    edited_amount: Optional[float]
    reviewer_id: Optional[str]
    executed: bool
    execution_note: Optional[str]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def evaluate_customer(state: GraphState) -> dict:
    """Mock agent: reasons over TOI + churn probability and proposes an action."""
    churn = state["churn_probability"]
    toi = state["toi"]

    if churn >= 0.6:
        proposed_action = "increase_credit_limit"
        action_amount = max(10_000_000.0, round(toi * 0.15, -6))
        confidence_score = round(min(0.99, 0.55 + churn * 0.45), 2)
        reasoning = (
            f"Khách hàng có xác suất rời bỏ cao ({churn:.0%}) với TOI "
            f"{toi:,.0f}. Tăng hạn mức tín dụng có thể giúp giữ chân khách hàng."
        )
    else:
        proposed_action = "send_email"
        action_amount = None
        confidence_score = round(min(0.98, 1.0 - churn), 2)
        reasoning = (
            f"Khách hàng có xác suất rời bỏ ở mức trung bình/thấp ({churn:.0%}), "
            "chưa cần thực hiện hành động tài chính rủi ro cao."
        )

    return {
        "proposed_action": proposed_action,
        "action_amount": action_amount,
        "confidence_score": confidence_score,
        "reasoning": reasoning,
    }


def route_action(state: GraphState) -> str:
    """Policy Override > Auto-Execute > Escalate/Suggest.

    Hard rules always win: increase_credit_limit must go through human review
    no matter how confident the agent is.
    """
    if state["proposed_action"] == "increase_credit_limit":
        return "high_risk"  # Policy Override
    if state["confidence_score"] >= CONFIDENCE_THRESHOLD:
        return "low_risk"  # Auto-Execute
    return "high_risk"  # Escalate/Suggest (confidence below threshold)


def execute_low_risk_action(state: GraphState) -> dict:
    append_audit_entry(
        AuditEntry(
            timestamp=_now(),
            agent_id=AGENT_ID,
            action=state["proposed_action"],
            confidence=state["confidence_score"],
            reviewer_id="system",
            decision="auto_approved",
        )
    )
    return {
        "executed": True,
        "execution_note": (
            f"Đã tự động thực hiện '{state['proposed_action']}' "
            f"(confidence {state['confidence_score']:.2f} ≥ {CONFIDENCE_THRESHOLD})."
        ),
    }


DECISION_LABELS_VI = {
    "approve": "đồng ý với",
    "edit": "chỉnh sửa và đồng ý với",
}


def execute_high_risk_action(state: GraphState) -> dict:
    """Runs only after the graph resumes from the interrupt_before pause."""
    decision = state.get("human_decision")
    action = state["proposed_action"]
    amount = state.get("edited_amount") if decision == "edit" else state.get("action_amount")

    if decision in ("approve", "edit"):
        executed = True
        note = f"Người vận hành đã {DECISION_LABELS_VI[decision]} '{action}'" + (
            f" (số tiền: {amount:,.0f})." if amount else "."
        )
    else:
        executed = False
        note = f"Người vận hành đã từ chối '{action}' — hành động bị huỷ."

    append_audit_entry(
        AuditEntry(
            timestamp=_now(),
            agent_id=AGENT_ID,
            action=action,
            confidence=state["confidence_score"],
            reviewer_id=state.get("reviewer_id") or "unknown",
            decision=decision or "pending",
        )
    )

    return {"executed": executed, "execution_note": note, "action_amount": amount}


def build_graph():
    builder = StateGraph(GraphState)
    builder.add_node("evaluate_customer", evaluate_customer)
    builder.add_node("execute_low_risk_action", execute_low_risk_action)
    builder.add_node("execute_high_risk_action", execute_high_risk_action)

    builder.set_entry_point("evaluate_customer")
    builder.add_conditional_edges(
        "evaluate_customer",
        route_action,
        {"low_risk": "execute_low_risk_action", "high_risk": "execute_high_risk_action"},
    )
    builder.add_edge("execute_low_risk_action", END)
    builder.add_edge("execute_high_risk_action", END)

    memory = MemorySaver()
    return builder.compile(
        checkpointer=memory,
        interrupt_before=["execute_high_risk_action"],
    )


if __name__ == "__main__":
    # Standalone run of the LangGraph workflow, no Streamlit involved:
    #   python graph.py
    demo_graph = build_graph()
    config = {"configurable": {"thread_id": "demo-customer"}}
    initial_state = {
        "customer_id": "CUST_DEMO",
        "customer_name": "Demo Customer",
        "toi": 120_000_000.0,
        "churn_probability": 0.72,
        "human_decision": None,
        "edited_amount": None,
        "reviewer_id": "operator_01",
        "executed": False,
        "execution_note": None,
    }

    demo_graph.invoke(initial_state, config)
    snapshot = demo_graph.get_state(config)

    print(f"Hành động đề xuất : {snapshot.values['proposed_action']}")
    print(f"Độ tin cậy        : {snapshot.values['confidence_score']}")
    print(f"Diễn giải         : {snapshot.values['reasoning']}")

    if snapshot.next:
        print(f"Graph đang TẠM DỪNG trước {snapshot.next} - chờ human review (chạy app.py).")
    else:
        print(f"Đã tự động thực hiện : {snapshot.values['execution_note']}")
