from __future__ import annotations

import unittest

from pipeline.cloth_rig_agent_loop import (
    CLOTH_STRATEGY_ROUTES,
    ClothRigCriteria,
    agent_decide_cloth_rig_plan,
)


class ClothRigClearancePlanTests(unittest.TestCase):
    def _sample_inspection(self) -> dict:
        return {
            "garment_classification": {"type": "skirt_or_dress"},
            "arm_pose_delta_deg": 0.0,
        }

    def test_rest_penetration_triggers_rest_clearance_refit_preserving_downstream(self) -> None:
        criteria = ClothRigCriteria()
        self.assertEqual(criteria.max_rest_penetration_mm, 2.0)
        self.assertIn("rest_clearance_refit", CLOTH_STRATEGY_ROUTES)

        initial = agent_decide_cloth_rig_plan(
            self._sample_inspection(),
            attempt_history=[],
            banned_strategies=set(),
            criteria=criteria,
        )
        self.assertIsNotNone(initial)
        sid0, actions0, _ = initial

        attempt_history = [
            {
                "strategy_id": sid0,
                "actions": actions0,
                "error_analysis": {"failure_classes": ["rest_penetration"]},
            }
        ]
        next_plan = agent_decide_cloth_rig_plan(
            self._sample_inspection(),
            attempt_history=attempt_history,
            banned_strategies={sid0},
            criteria=criteria,
        )
        self.assertIsNotNone(next_plan)
        sid1, actions1, rationale = next_plan
        self.assertEqual(sid1, "rest_clearance_refit")
        self.assertGreaterEqual(actions1[0]["params"]["clearance_margin_m"], 0.021)
        self.assertEqual(actions1[0]["params"]["wrap_smooth_passes"], 2)
        self.assertEqual(actions1[1:], actions0[1:])
        self.assertIn("rest clearance", rationale.lower())

    def test_exhausted_strategies_returns_none(self) -> None:
        all_banned = set(CLOTH_STRATEGY_ROUTES.keys())
        plan = agent_decide_cloth_rig_plan(
            self._sample_inspection(),
            attempt_history=[
                {
                    "strategy_id": "rest_clearance_refit",
                    "error_analysis": {"failure_classes": ["rest_penetration"]},
                }
            ],
            banned_strategies=all_banned,
            criteria=ClothRigCriteria(),
        )
        self.assertIsNone(plan)


if __name__ == "__main__":
    unittest.main()
