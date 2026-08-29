"""Automated checks mirroring section 5 ("Kiem tra ket qua") of the lab guide.

Run with:
    python -m unittest test_graph -v

Each test uses its own thread_id so checkpointed state never leaks between
cases, and the audit log path is redirected to a temp file so running the
suite never touches the real audit_log.json used by the Streamlit app.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import models
from graph import CONFIDENCE_THRESHOLD, build_graph


class HITLGraphTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self._audit_path = Path(self._tmp_dir.name) / "audit_log.json"
        self._patcher = mock.patch.object(models, "AUDIT_LOG_PATH", self._audit_path)
        self._patcher.start()
        self.addCleanup(self._patcher.stop)
        self.addCleanup(self._tmp_dir.cleanup)

        self.graph = build_graph()

    def _config(self, thread_id):
        return {"configurable": {"thread_id": thread_id}}

    def _base_state(self, **overrides):
        state = {
            "customer_id": "CUST_TEST",
            "customer_name": "Test Customer",
            "toi": 100_000_000.0,
            "churn_probability": 0.5,
            "human_decision": None,
            "edited_amount": None,
            "reviewer_id": "operator_01",
            "executed": False,
            "execution_note": None,
        }
        state.update(overrides)
        return state

    # ---- Kiem tra State ----------------------------------------------
    def test_state_has_required_fields(self):
        config = self._config("state-fields")
        self.graph.invoke(self._base_state(churn_probability=0.2), config)
        snapshot = self.graph.get_state(config)
        for key in (
            "customer_id",
            "proposed_action",
            "confidence_score",
            "reasoning",
            "human_decision",
        ):
            self.assertIn(key, snapshot.values)

    def test_state_survives_interrupt(self):
        config = self._config("state-survives")
        self.graph.invoke(self._base_state(churn_probability=0.9), config)
        snapshot = self.graph.get_state(config)
        self.assertTrue(snapshot.next, "graph should be paused before execute_high_risk_action")
        self.assertEqual(snapshot.values["customer_id"], "CUST_TEST")
        self.assertIsNotNone(snapshot.values.get("proposed_action"))

    # ---- Kiem tra Agent Reasoning --------------------------------------
    def test_agent_reasoning_output_in_range(self):
        config = self._config("reasoning-range")
        self.graph.invoke(self._base_state(churn_probability=0.4), config)
        state = self.graph.get_state(config).values
        self.assertIn("proposed_action", state)
        self.assertIn("reasoning", state)
        self.assertTrue(0.0 <= state["confidence_score"] <= 1.0)

    # ---- Kiem tra Hard Rule (Policy Override) --------------------------
    def test_hard_rule_forces_human_review_even_at_high_confidence(self):
        config = self._config("hard-rule")
        # churn_probability >= 0.6 => proposed_action becomes increase_credit_limit
        self.graph.invoke(self._base_state(churn_probability=0.98, toi=200_000_000.0), config)
        snapshot = self.graph.get_state(config)
        state = snapshot.values
        self.assertEqual(state["proposed_action"], "increase_credit_limit")
        self.assertGreaterEqual(state["confidence_score"], CONFIDENCE_THRESHOLD)
        self.assertTrue(snapshot.next, "must be paused for human review, not auto-executed")

    # ---- Kiem tra Auto-Execute ------------------------------------------
    def test_low_risk_high_confidence_auto_executes(self):
        config = self._config("auto-execute")
        # low churn -> send_email, confidence = min(0.98, 1 - churn) = 0.90 >= threshold
        self.graph.invoke(self._base_state(churn_probability=0.1), config)
        snapshot = self.graph.get_state(config)
        state = snapshot.values
        self.assertEqual(state["proposed_action"], "send_email")
        self.assertFalse(snapshot.next, "low-risk auto-execute path must not pause")
        self.assertTrue(state["executed"])

    # ---- Kiem tra Escalation ---------------------------------------------
    def test_low_confidence_send_email_still_escalates(self):
        config = self._config("escalate")
        # churn_probability = 0.18 -> confidence = min(0.98, 1-0.18) = 0.82 < 0.85
        self.graph.invoke(self._base_state(churn_probability=0.18), config)
        snapshot = self.graph.get_state(config)
        state = snapshot.values
        self.assertEqual(state["proposed_action"], "send_email")
        self.assertLess(state["confidence_score"], CONFIDENCE_THRESHOLD)
        self.assertTrue(snapshot.next, "confidence below threshold must escalate to human review")

    # ---- Kiem tra Streamlit resume flow + Audit Log ----------------------
    def test_approve_resumes_executes_and_logs(self):
        config = self._config("approve-flow")
        self.graph.invoke(self._base_state(churn_probability=0.95), config)
        self.graph.update_state(config, {"human_decision": "approve", "reviewer_id": "operator_01"})
        self.graph.invoke(None, config)

        snapshot = self.graph.get_state(config)
        self.assertFalse(snapshot.next, "graph must finish after resume")
        self.assertTrue(snapshot.values["executed"])

        entries = json.loads(self._audit_path.read_text(encoding="utf-8"))
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["decision"], "approve")
        self.assertEqual(entries[0]["reviewer_id"], "operator_01")

    def test_reject_resumes_aborts_and_logs(self):
        config = self._config("reject-flow")
        self.graph.invoke(self._base_state(churn_probability=0.95), config)
        self.graph.update_state(config, {"human_decision": "reject", "reviewer_id": "operator_02"})
        self.graph.invoke(None, config)

        state = self.graph.get_state(config).values
        self.assertFalse(state["executed"], "rejected action must be aborted")

        entries = json.loads(self._audit_path.read_text(encoding="utf-8"))
        self.assertEqual(entries[-1]["decision"], "reject")

    def test_edit_resumes_executes_with_edited_amount_and_logs(self):
        config = self._config("edit-flow")
        self.graph.invoke(self._base_state(churn_probability=0.95, toi=300_000_000.0), config)
        self.graph.update_state(
            config,
            {"human_decision": "edit", "edited_amount": 20_000_000.0, "reviewer_id": "operator_03"},
        )
        self.graph.invoke(None, config)

        state = self.graph.get_state(config).values
        self.assertTrue(state["executed"])
        self.assertEqual(state["action_amount"], 20_000_000.0)

        entries = json.loads(self._audit_path.read_text(encoding="utf-8"))
        self.assertEqual(entries[-1]["decision"], "edit")

    def test_audit_log_accumulates_without_overwriting(self):
        for i, decision in enumerate(["approve", "reject", "edit"]):
            config = self._config(f"audit-accumulate-{i}")
            self.graph.invoke(self._base_state(churn_probability=0.9), config)
            payload = {"human_decision": decision, "reviewer_id": "operator_01"}
            if decision == "edit":
                payload["edited_amount"] = 5_000_000.0
            self.graph.update_state(config, payload)
            self.graph.invoke(None, config)

        entries = json.loads(self._audit_path.read_text(encoding="utf-8"))
        self.assertEqual(len(entries), 3, "each decision must append, never overwrite history")
        self.assertEqual([e["decision"] for e in entries], ["approve", "reject", "edit"])


if __name__ == "__main__":
    unittest.main()
