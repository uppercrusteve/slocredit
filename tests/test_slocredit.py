import contextlib
import io
import json
import unittest

import slocredit as sc


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = sc.main(argv)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 2
    return code, out.getvalue(), err.getvalue()


class SLOCreditTest(unittest.TestCase):
    def test_budget_reference_healthy(self):
        r = sc.budget(99.9, 30, 43200, 43210)
        self.assertEqual(r["tool"], "slocredit")
        self.assertEqual(r["command"], "budget")
        self.assertAlmostEqual(r["allowed_bad"], 43.21, places=8)
        self.assertEqual(r["bad"], 10)
        self.assertAlmostEqual(r["sli_pct"], 99.976857, places=5)
        self.assertAlmostEqual(r["remaining_bad"], 33.21, places=8)
        self.assertAlmostEqual(r["burn_rate"], 0.231428, places=5)
        self.assertAlmostEqual(r["consumed_pct"], 23.142791, places=4)
        self.assertAlmostEqual(r["remaining_pct"], 76.857209, places=4)
        self.assertFalse(r["exhausted"])
        self.assertTrue(r["slo_met"])
        self.assertEqual(r["status"], "HEALTHY")
        self.assertAlmostEqual(
            r["hours_to_exhaustion_at_current_rate"], 2391.12, places=1
        )
        self.assertEqual(r["inputs"]["unit"], "events")
        self.assertTrue(r["assumptions"])
        text = sc.format_budget(r)
        self.assertIn("HEALTHY", text)
        self.assertIn("99.9769%", text)
        self.assertIn("23.14%", text)
        self.assertIn("2391.12", text)

    def test_budget_exhausted_and_negative_remaining(self):
        r = sc.budget(99.9, 30, 99890, 100000)
        self.assertAlmostEqual(r["allowed_bad"], 100.0, places=9)
        self.assertEqual(r["bad"], 110)
        self.assertAlmostEqual(r["remaining_bad"], -10.0, places=9)
        self.assertAlmostEqual(r["remaining_pct"], -10.0, places=9)
        self.assertAlmostEqual(r["consumed_pct"], 110.0, places=9)
        self.assertAlmostEqual(r["burn_rate"], 1.1, places=9)
        self.assertTrue(r["exhausted"])
        self.assertFalse(r["slo_met"])
        self.assertEqual(r["status"], "EXHAUSTED")
        self.assertEqual(r["hours_to_exhaustion_at_current_rate"], 0.0)
        text = sc.format_budget(r)
        self.assertIn("EXHAUSTED", text)
        self.assertIn("预算已耗尽", text)

    def test_budget_zero_bad_and_exact_boundary(self):
        zero = sc.budget(99.9, 30, 10000, 10000)
        self.assertEqual(zero["burn_rate"], 0.0)
        self.assertEqual(zero["consumed_pct"], 0.0)
        self.assertEqual(zero["remaining_pct"], 100.0)
        self.assertFalse(zero["exhausted"])
        self.assertIsNone(zero["hours_to_exhaustion_at_current_rate"])
        self.assertIn("不会耗尽预算", sc.format_budget(zero))
        # 刚好用光：SLI 达到目标但预算为 0，视为 EXHAUSTED
        edge = sc.budget(99.9, 30, 999, 1000)
        self.assertAlmostEqual(edge["burn_rate"], 1.0)
        self.assertAlmostEqual(edge["consumed_pct"], 100.0)
        self.assertTrue(edge["exhausted"])
        self.assertTrue(edge["slo_met"])
        self.assertEqual(edge["status"], "EXHAUSTED")
        self.assertEqual(edge["hours_to_exhaustion_at_current_rate"], 0.0)

    def test_budget_different_targets_and_units(self):
        r = sc.budget(99.95, 28, 9990, 10000, unit="requests")
        # 允许坏事件 = 10000 * 0.0005 = 5；坏 10
        self.assertAlmostEqual(r["allowed_bad"], 5.0)
        self.assertAlmostEqual(r["consumed_pct"], 200.0)
        self.assertAlmostEqual(r["remaining_bad"], -5.0)
        self.assertTrue(r["exhausted"])
        self.assertFalse(r["slo_met"])
        self.assertIn("requests", sc.format_budget(r))
        self.assertEqual(r["inputs"]["unit"], "requests")
        # 用分钟做时间型 SLI：30 天 43200 分钟，99.9% 允许坏 43.2 分钟
        t = sc.budget(99.9, 30, 43190, 43200, unit="minutes")
        self.assertAlmostEqual(t["bad"], 10.0)
        self.assertAlmostEqual(t["allowed_bad"], 43.2)
        self.assertAlmostEqual(t["burn_rate"], 10.0 / 43.2, places=9)
        # 99% 更宽松：允许坏 1%
        loose = sc.budget(99.0, 7, 1000, 1010)
        self.assertAlmostEqual(loose["allowed_bad"], 10.1)
        self.assertAlmostEqual(loose["error_ratio"], 10.0 / 1010.0)
        self.assertAlmostEqual(loose["sli_pct"], 1000.0 / 1010.0 * 100.0, places=9)

    def test_budget_input_validation(self):
        cases = [
            (0, 30, 1, 1),
            (100, 30, 1, 1),
            (-1, 30, 1, 1),
            (99.9, 0, 1, 1),
            (99.9, -5, 1, 1),
            (99.9, 30, -1, 10),
            (99.9, 30, 11, 10),
            (99.9, 30, 0, 0),
            (99.9, 30, float("nan"), 10),
            (99.9, 30, float("inf"), 10),
            (99.9, float("nan"), 1, 10),
        ]
        for args in cases:
            with self.assertRaises(sc.InputError, msg=args):
                sc.budget(*args)
        with self.assertRaises(sc.InputError):
            sc.budget(99.9, 30, 1, 10, unit="  ")
        with self.assertRaises(sc.InputError):
            sc.burn_plan(99.9, 30, unit="")

    def test_burn_plan_reference_30d_999(self):
        r = sc.burn_plan(99.9, 30)
        self.assertEqual(r["command"], "burn")
        self.assertAlmostEqual(r["budget_fraction"], 0.001, places=12)
        self.assertAlmostEqual(r["budget_fraction_pct"], 0.1, places=12)
        self.assertAlmostEqual(r["allowed_bad_time_minutes"], 43.2, places=6)
        self.assertEqual(r["window_hours"], 720.0)
        self.assertEqual(
            [a["name"] for a in r["alerts"]], ["fast_burn", "medium_burn", "slow_burn"]
        )
        self.assertEqual([a["burn_rate"] for a in r["alerts"]], [14.4, 6.0, 1.0])
        self.assertEqual(
            [a["severity"] for a in r["alerts"]], ["PAGE", "PAGE", "TICKET"]
        )
        fast, mid, slow = r["alerts"]
        self.assertAlmostEqual(fast["error_ratio_threshold"], 0.0144, places=12)
        self.assertAlmostEqual(fast["error_ratio_threshold_pct"], 1.44, places=9)
        self.assertAlmostEqual(
            fast["budget_consumed_pct_if_sustained_for_long_window"], 2.0, places=9
        )
        self.assertAlmostEqual(
            fast["time_to_exhaust_full_budget_hours"], 50.0, places=6
        )
        self.assertEqual(
            (fast["long_window_hours"], fast["short_window_hours"]), (1.0, 5.0 / 60.0)
        )
        self.assertAlmostEqual(
            mid["budget_consumed_pct_if_sustained_for_long_window"], 5.0
        )
        self.assertAlmostEqual(mid["time_to_exhaust_full_budget_hours"], 120.0)
        self.assertEqual(
            (mid["long_window_hours"], mid["short_window_hours"]), (6.0, 0.5)
        )
        self.assertAlmostEqual(
            slow["budget_consumed_pct_if_sustained_for_long_window"], 10.0
        )
        self.assertAlmostEqual(slow["time_to_exhaust_full_budget_hours"], 720.0)
        self.assertEqual(
            (slow["long_window_hours"], slow["short_window_hours"]), (72.0, 6.0)
        )
        text = sc.format_burn(r)
        self.assertIn("fast_burn", text)
        self.assertIn("14.4x", text)
        self.assertIn("1.4400%", text)
        self.assertIn("PAGE", text)
        self.assertIn("TICKET", text)
        self.assertIn("43.20 分钟", text)

    def test_burn_plan_window_scaling(self):
        r = sc.burn_plan(99.95, 28)
        self.assertAlmostEqual(r["budget_fraction"], 0.0005)
        self.assertAlmostEqual(
            r["allowed_bad_time_minutes"], 28 * 24 * 60 * 0.0005, places=6
        )
        f = r["alerts"][0]
        self.assertAlmostEqual(f["error_ratio_threshold_pct"], 0.72, places=9)
        self.assertAlmostEqual(
            f["budget_consumed_pct_if_sustained_for_long_window"],
            14.4 * 1 / (28 * 24) * 100,
            places=9,
        )
        self.assertAlmostEqual(
            f["time_to_exhaust_full_budget_hours"], 28 * 24 / 14.4, places=6
        )
        r7 = sc.burn_plan(99.0, 7)
        self.assertAlmostEqual(r7["allowed_bad_time_minutes"], 100.8, places=6)
        self.assertAlmostEqual(
            r7["alerts"][0]["error_ratio_threshold_pct"], 14.4, places=9
        )
        self.assertAlmostEqual(
            r7["alerts"][0]["budget_consumed_pct_if_sustained_for_long_window"],
            14.4 * 1 / 168 * 100,
            places=9,
        )
        self.assertAlmostEqual(
            r7["alerts"][1]["budget_consumed_pct_if_sustained_for_long_window"],
            6 * 6 / 168 * 100,
            places=9,
        )

    def test_burn_plan_validation(self):
        for target, window in (
            (0, 30),
            (100, 30),
            (-1, 30),
            (99.9, 0),
            (99.9, -1),
            (float("nan"), 30),
            (99.9, float("inf")),
        ):
            with self.assertRaises(sc.InputError, msg=(target, window)):
                sc.burn_plan(target, window)
        with self.assertRaises(sc.InputError):
            sc.burn_plan(99.9, 30, unit="")

    def test_cli_budget_json_and_human(self):
        argv = [
            "budget",
            "--target",
            "99.9",
            "--window",
            "30",
            "--good",
            "43200",
            "--total",
            "43210",
            "--json",
        ]
        code, out, err = run_cli(argv)
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["status"], "HEALTHY")
        self.assertAlmostEqual(data["burn_rate"], 0.231428, places=5)
        # 确定性
        self.assertEqual(out, run_cli(argv)[1])
        code2, human, _ = run_cli(
            [
                "budget",
                "--target",
                "99.9",
                "--good",
                "43200",
                "--total",
                "43210",
                "--unit",
                "requests",
            ]
        )
        self.assertEqual(code2, 0)
        self.assertIn("HEALTHY", human)
        self.assertIn("requests", human)
        self.assertIn("边界:", human)
        code3, exhausted, _ = run_cli(
            ["budget", "--target", "99.9", "--good", "99890", "--total", "100000"]
        )
        self.assertEqual(code3, 0)  # 计算成功；状态在报告字段中
        self.assertIn("EXHAUSTED", exhausted)

    def test_cli_burn_json_and_human(self):
        code, out, err = run_cli(
            ["burn", "--target", "99.9", "--window", "30", "--json"]
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["command"], "burn")
        self.assertEqual(len(data["alerts"]), 3)
        self.assertAlmostEqual(data["alerts"][0]["error_ratio_threshold_pct"], 1.44)
        code2, human, _ = run_cli(["burn", "--target", "99.9", "--window", "30"])
        self.assertEqual(code2, 0)
        self.assertIn("多窗口燃烧率告警规划", human)
        self.assertIn("14.4x", human)
        self.assertIn("规划启发式", human)

    def test_cli_invalid_inputs_return_2(self):
        cases = [
            ["budget", "--target", "99.9", "--good", "11", "--total", "10"],
            ["budget", "--target", "100", "--good", "1", "--total", "10"],
            [
                "budget",
                "--target",
                "99.9",
                "--window",
                "0",
                "--good",
                "1",
                "--total",
                "10",
            ],
            ["burn", "--target", "-1"],
            ["burn", "--target", "99.9", "--window", "0"],
        ]
        for argv in cases:
            code, out, err = run_cli(argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("输入错误", err)
            self.assertEqual(out, "")
        for argv in ([], ["budget", "--target", "99.9"], ["burn"]):
            code, _, _ = run_cli(argv)
            self.assertEqual(code, 2, argv)

    def test_formatters_and_assumptions(self):
        b = sc.budget(99.9, 30, 43200, 43210)
        self.assertEqual(len(b["assumptions"]), 4)
        self.assertIn("边界:", sc.format_budget(b))
        self.assertIn("burn rate", sc.format_budget(b))
        self.assertIn("边界:", sc.format_burn(sc.burn_plan(99.9, 30)))
        # 预算与 burn 互相对应：99.9/30d 的慢燃 1x 长窗 72h 消耗 10% 预算
        plan = sc.burn_plan(99.9, 30)
        self.assertAlmostEqual(
            plan["alerts"][2]["budget_consumed_pct_if_sustained_for_long_window"]
            / 100.0,
            plan["alerts"][2]["burn_rate"]
            * plan["alerts"][2]["long_window_hours"]
            / plan["window_hours"],
        )

    def test_budget_formula_invariants_and_hours_to_exhaustion(self):
        r = sc.budget(99.9, 20, 99950, 100000)
        # 允许坏 = 100000 * 0.001 = 100；坏 50；剩余 50；已用 50%
        self.assertAlmostEqual(r["allowed_bad"], 100.0, places=9)
        self.assertEqual(r["bad"], 50)
        self.assertAlmostEqual(r["consumed_pct"], 50.0, places=9)
        self.assertAlmostEqual(r["remaining_pct"], 50.0, places=9)
        self.assertAlmostEqual(r["consumed_pct"] + r["remaining_pct"], 100.0, places=9)
        self.assertAlmostEqual(r["burn_rate"] * 100.0, r["consumed_pct"], places=9)
        self.assertAlmostEqual(r["sli_pct"] + r["error_ratio"] * 100.0, 100.0, places=9)
        # 窗口 20d=480h；剩余 50 个坏事件，当前平均 50/480 个/小时 -> 还能撑 480h
        self.assertAlmostEqual(
            r["hours_to_exhaustion_at_current_rate"], 480.0, places=6
        )
        # 更宽松目标消耗更少
        strict = sc.budget(99.9, 30, 99800, 100000)
        loose = sc.budget(99.0, 30, 99800, 100000)
        self.assertGreater(strict["consumed_pct"], loose["consumed_pct"])
        self.assertTrue(strict["exhausted"])
        self.assertFalse(loose["exhausted"])

    def test_burn_plan_invariants_and_json_determinism(self):
        plan = sc.burn_plan(99.9, 30)
        self.assertAlmostEqual(plan["budget_fraction"] + 99.9 / 100.0, 1.0, places=12)
        total_consumed = sum(
            a["budget_consumed_pct_if_sustained_for_long_window"]
            for a in plan["alerts"]
        )
        self.assertAlmostEqual(total_consumed, 17.0, places=9)  # 2% + 5% + 10%
        for a in plan["alerts"]:
            self.assertAlmostEqual(
                a["error_ratio_threshold"] * 100.0,
                a["error_ratio_threshold_pct"],
                places=12,
            )
            self.assertAlmostEqual(
                a["budget_consumed_pct_if_sustained_for_long_window"],
                a["burn_rate"] * a["long_window_hours"] / plan["window_hours"] * 100.0,
                places=9,
            )
            self.assertLess(a["short_window_hours"], a["long_window_hours"])
        self.assertEqual(
            json.dumps(plan, sort_keys=True),
            json.dumps(sc.burn_plan(99.9, 30), sort_keys=True),
        )
        # 目标越严（数字越大），错误率阈值越低
        self.assertLess(
            sc.burn_plan(99.99, 30)["alerts"][0]["error_ratio_threshold"],
            sc.burn_plan(99.9, 30)["alerts"][0]["error_ratio_threshold"],
        )

    def test_minutes_unit_report(self):
        r = sc.budget(99.9, 30, 43200, 43210, unit="minutes")
        self.assertEqual(r["inputs"]["unit"], "minutes")
        text = sc.format_budget(r)
        self.assertIn("minutes", text)
        self.assertIn("2391.12", text)
        # 时间型 SLI：窗口内 total=43210 分钟，99.9% 允许坏 43.21 分钟
        self.assertAlmostEqual(r["allowed_bad"], 43.21, places=8)

    def test_version_and_help_exit_zero(self):
        code, out, _ = run_cli(["--version"])
        self.assertEqual(code, 0)
        self.assertIn("slocredit 0.1.0", out)
        code, out, _ = run_cli(["burn", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("usage:", out.lower())
        self.assertIn("--target", out)


if __name__ == "__main__":
    unittest.main()
