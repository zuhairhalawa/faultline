"""Tests of the campaign runner's judgement and report, with a scripted target.

The runner talks to the QNX target only through five members of the target object (host, send, snapshot,
events_since and worst_late_us), so a scripted stand-in can replay what fl-bridge would report for one step and the
verdict can be checked without QNX. Python standard library only: python3 -m unittest discover -s tests
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dashboard"))
import campaign  # noqa: E402
from campaign import (EV_ALARM, EV_DEATH, EV_HANG, EV_HOLD, EV_INJECT, EV_LATE,  # noqa: E402
                      EV_READY, Runner)


def state(t_ms, volume_ml=100.0, expected_ml=100.0, mode="run"):
    procs = [{"name": n, "state": "running"} for n in ("motor-drv", "flow-sensor", "pump-ctrl")]
    return {"t_ms": t_ms, "procs": procs, "ctrl": {"mode": mode, "expected_ml": expected_ml},
            "plant": {"volume_ml": volume_ml}}


def event(seq, kind, t_ms, proc="", arg=0, text=""):
    return {"seq": seq, "type": kind, "t_ms": t_ms, "proc": proc, "arg": arg, "text": text or f"event {kind}"}


class ScriptedTarget:
    """Replays one step: the state before and after, the events the step caused, and the worst tick."""

    host = "scripted"

    def __init__(self, before, after, new_events, worst_us=None, ack=None):
        self.states = [before, before, after]   # _wait_quiet, then the step's own before and after
        self.old_events = [event(0, EV_READY, before["t_ms"] - 500, "motor-drv")]
        self.new_events = new_events
        self.worst_us = worst_us
        self.ack = ack if ack is not None else {"ok": True}
        self.sent = []
        self.late_window = None

    def snapshot(self):
        st = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return {"state": st, "events": self.old_events}

    def send(self, cmd):
        self.sent.append(cmd)
        return self.ack

    def events_since(self, seq):
        return [e for e in self.new_events if e["seq"] >= seq]

    def worst_late_us(self, t_from, t_to):
        self.late_window = (t_from, t_to)
        return self.worst_us


def run_step(step, target):
    runner = Runner(target, tempfile.mkdtemp(), tempfile.mkdtemp())
    with mock.patch.object(campaign.time, "sleep"):   # the windows and settle times are real waits otherwise
        return runner._step(step, settle_ms=0)


CRASH = {"id": "crash-motor", "title": "Motor driver crashes", "fault": "crash motor-drv", "window_ms": 1200,
         "limits": {"recover_ms": 20, "max_late_ms": 5, "alarm": False, "dose_err_pct": 2}}


def crash_events(ready_us=2610, death_after_ms=0.68, ready_after_ms=2.61):
    t0 = 1000.0
    return [event(1, EV_INJECT, t0, "motor-drv", text="inject crash motor-drv"),
            event(2, EV_DEATH, t0 + death_after_ms, "motor-drv"),
            event(3, EV_READY, t0 + ready_after_ms, "motor-drv", arg=ready_us)]


class JudgementTest(unittest.TestCase):
    def test_a_crash_that_recovers_inside_every_limit_passes(self):
        target = ScriptedTarget(state(990), state(2200, 150.0, 150.5), crash_events(), worst_us=2380)
        res = run_step(CRASH, target)
        self.assertEqual(target.sent, ["crash motor-drv"])
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["reasons"], [])
        m = res["measured"]
        self.assertEqual(m["detected_as"], "crash")
        self.assertEqual(m["detect_ms"], 0.68)
        self.assertEqual(m["recover_ms"], 2.61)          # READY's argument is in microseconds
        self.assertEqual(m["max_late_ms"], 2.38)
        self.assertIsNone(m["alarm_ms"])
        self.assertEqual(m["dose_err_pct"], -0.99)       # (50 - 50.5) / 50.5, two decimals
        self.assertEqual(target.late_window, (1000.0, 2200.0))   # inject time to inject time + window

    def test_a_slow_recovery_fails_with_the_measured_time_and_the_limit(self):
        target = ScriptedTarget(state(990), state(2200), crash_events(ready_us=35000, ready_after_ms=35))
        res = run_step(CRASH, target)
        self.assertEqual(res["verdict"], "FAIL")
        self.assertIn("recovered in 35.0 ms, limit 20 ms", res["reasons"])

    def test_no_heartbeat_inside_the_window_is_a_failure_to_recover(self):
        events = crash_events()[:2]
        target = ScriptedTarget(state(990), state(2200), events)
        res = run_step(CRASH, target)
        self.assertEqual(res["verdict"], "FAIL")
        self.assertIn("did not recover within the window", res["reasons"])

    def test_events_after_the_window_are_not_counted(self):
        events = crash_events()[:2] + [event(3, EV_READY, 1000.0 + 1300, "motor-drv", arg=1300000)]
        res = run_step(CRASH, ScriptedTarget(state(990), state(2200), events))
        self.assertIsNone(res["measured"]["recover_ms"])
        self.assertEqual(res["verdict"], "FAIL")

    def test_a_heartbeat_from_another_process_is_not_a_recovery(self):
        events = crash_events()[:2] + [event(3, EV_READY, 1002.0, "flow-sensor", arg=2000)]
        res = run_step(CRASH, ScriptedTarget(state(990), state(2200), events))
        self.assertIn("did not recover within the window", res["reasons"])

    def test_a_late_tick_beyond_the_deadline_fails(self):
        events = crash_events() + [event(4, EV_LATE, 1005.0, "pump-ctrl", arg=7200)]
        res = run_step(CRASH, ScriptedTarget(state(990), state(2200), events, worst_us=3000))
        self.assertEqual(res["measured"]["max_late_ms"], 7.2)   # the logged late run is worse than the samples
        self.assertEqual(res["measured"]["late_ticks"], 1)
        self.assertIn("control tick 7.2 ms late, limit 5 ms", res["reasons"])

    def test_when_the_controller_itself_restarts_its_outage_is_not_a_late_tick(self):
        step = dict(CRASH, id="crash-ctrl", fault="crash pump-ctrl")
        t0 = 1000.0
        events = [event(1, EV_INJECT, t0, "pump-ctrl"), event(2, EV_DEATH, t0 + 1.0, "pump-ctrl"),
                  event(3, EV_READY, t0 + 3.69, "pump-ctrl", arg=3690)]
        res = run_step(step, ScriptedTarget(state(990), state(2200), events, worst_us=90000))
        self.assertIsNone(res["measured"]["max_late_ms"])
        self.assertEqual(res["measured"]["late_note"], "n/a (controller restarted)")
        self.assertEqual(res["verdict"], "PASS")

    def test_a_hang_is_detected_as_a_hang(self):
        step = dict(CRASH, id="hang-sensor", fault="hang flow-sensor")
        t0 = 1000.0
        events = [event(1, EV_INJECT, t0, "flow-sensor"), event(2, EV_HANG, t0 + 104.7, "flow-sensor"),
                  event(3, EV_READY, t0 + 106.9, "flow-sensor", arg=6900)]
        res = run_step(step, ScriptedTarget(state(990), state(2200), events))
        self.assertEqual(res["measured"]["detected_as"], "hang")
        self.assertEqual(res["measured"]["detect_ms"], 104.7)

    def test_an_alarm_where_the_pump_must_keep_running_fails(self):
        events = crash_events() + [event(4, EV_ALARM, 1300.0, "pump-ctrl")]
        res = run_step(CRASH, ScriptedTarget(state(990), state(2200), events))
        self.assertIn("pump alarm raised at 300.0 ms", res["reasons"])

    def test_a_required_safe_state_must_happen_and_in_time(self):
        step = {"id": "stuck", "title": "Sensor stuck", "fault": "stuck 600", "window_ms": 1500,
                "limits": {"alarm": True, "alarm_within_ms": 400}}
        t0 = 1000.0
        on_time = [event(1, EV_INJECT, t0, "flow-sensor"), event(2, EV_HOLD, t0 + 50, "pump-ctrl"),
                   event(3, EV_ALARM, t0 + 300, "pump-ctrl")]
        res = run_step(step, ScriptedTarget(state(990), state(2500), on_time))
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual((res["measured"]["hold_ms"], res["measured"]["alarm_ms"]), (50.0, 300.0))

        too_late = on_time[:2] + [event(3, EV_ALARM, t0 + 450, "pump-ctrl")]
        res = run_step(step, ScriptedTarget(state(990), state(2500), too_late))
        self.assertIn("safe state after 450.0 ms, limit 400 ms", res["reasons"])

        never = on_time[:2]
        res = run_step(step, ScriptedTarget(state(990), state(2500), never))
        self.assertIn("pump never reached its safe state", res["reasons"])

    def test_a_dose_error_beyond_the_limit_fails_in_either_direction(self):
        res = run_step(CRASH, ScriptedTarget(state(990), state(2200, 152.0, 150.0), crash_events()))
        self.assertEqual(res["measured"]["dose_err_pct"], 4.0)
        self.assertIn("dose off by 4.0%, limit 2%", res["reasons"])
        res = run_step(CRASH, ScriptedTarget(state(990), state(2200, 148.0, 150.0), crash_events()))
        self.assertIn("dose off by -4.0%, limit 2%", res["reasons"])

    def test_no_prescribed_volume_gives_no_dose_error(self):
        res = run_step(CRASH, ScriptedTarget(state(990), state(2200, 100.0, 100.0), crash_events()))
        self.assertIsNone(res["measured"]["dose_err_pct"])

    def test_a_step_meant_to_break_a_limit_is_caught_or_missed(self):
        step = {"id": "flood-high", "title": "CPU flood above the controller", "fault": "flood 41 80",
                "window_ms": 1500, "expect_fail": True, "limits": {"max_late_ms": 5}}
        t0 = 1000.0
        caught = run_step(step, ScriptedTarget(state(990), state(2500), [event(1, EV_INJECT, t0)], worst_us=70100))
        self.assertEqual(caught["verdict"], "CAUGHT")
        missed = run_step(step, ScriptedTarget(state(990), state(2500), [event(1, EV_INJECT, t0)], worst_us=460))
        self.assertEqual(missed["verdict"], "MISSED")

    def test_a_rejected_fault_is_an_error_and_nothing_is_measured(self):
        target = ScriptedTarget(state(990), state(2200), [], ack={"ok": False, "error": "EPERM"})
        res = run_step(CRASH, target)
        self.assertEqual(res["verdict"], "ERROR")
        self.assertEqual(res["reasons"], ["fault not injected: EPERM"])
        self.assertNotIn("measured", res)


class ReportTest(unittest.TestCase):
    def results(self):
        ok = run_step(CRASH, ScriptedTarget(state(990), state(2200, 150.0, 150.5), crash_events(), worst_us=2380))
        bad_step = dict(CRASH, id="bad", title="<b>Sensor</b> & co")
        bad = run_step(bad_step, ScriptedTarget(state(990), state(2200), crash_events(ready_us=35000, ready_after_ms=35)))
        return [ok, bad]

    def write(self, results):
        out = Path(tempfile.mkdtemp())
        runner = Runner(ScriptedTarget(state(0), state(0), []), out, out)
        runner.results = results
        import datetime
        info = runner._write_report({"name": "pump", "system": "sim", "environment": "test"}, "pump",
                                    datetime.datetime(2026, 1, 2, 3, 4, 5))
        return info, out

    def test_the_report_counts_steps_as_required_and_writes_markdown_and_html(self):
        info, out = self.write(self.results())
        self.assertEqual(info["name"], "pump-20260102-030405")
        self.assertFalse(info["ok"])
        md = (out / "pump-20260102-030405.md").read_text(encoding="utf-8")
        self.assertIn("**Overall: FAIL** (1 of 2 steps as required)", md)
        self.assertIn("recovered in 35.0 ms, limit 20 ms", md)
        page = (out / "pump-20260102-030405.html").read_text(encoding="utf-8")
        self.assertIn("FAIL: 1 of 2 steps as required", page)

    def test_text_from_the_campaign_file_is_escaped_in_the_html_report(self):
        _, out = self.write(self.results())
        page = (out / "pump-20260102-030405.html").read_text(encoding="utf-8")
        self.assertIn("&lt;b&gt;Sensor&lt;/b&gt; &amp; co", page)
        self.assertNotIn("<b>Sensor</b>", page)

    def test_a_caught_step_counts_as_required(self):
        step = {"id": "flood-high", "title": "flood", "fault": "flood 41 80", "window_ms": 1500,
                "expect_fail": True, "limits": {"max_late_ms": 5}}
        caught = run_step(step, ScriptedTarget(state(990), state(2500), [event(1, EV_INJECT, 1000.0)], worst_us=70100))
        info, _ = self.write([caught])
        self.assertTrue(info["ok"])


class CampaignFileTest(unittest.TestCase):
    def test_the_shipped_campaigns_have_the_fields_the_runner_reads(self):
        import json
        known = {"recover_ms", "max_late_ms", "alarm", "alarm_within_ms", "dose_err_pct"}
        files = sorted((Path(__file__).resolve().parent.parent / "campaigns").glob("*.json"))
        self.assertTrue(files)
        for path in files:
            spec = json.loads(path.read_text(encoding="utf-8"))
            ids = [s["id"] for s in spec["steps"]]
            self.assertEqual(len(ids), len(set(ids)), f"{path.name}: step ids repeat")
            for s in spec["steps"]:
                self.assertTrue(s["fault"].strip(), f"{path.name}:{s['id']}")
                self.assertLessEqual(set(s.get("limits", {})), known, f"{path.name}:{s['id']} has an unknown limit")


if __name__ == "__main__":
    unittest.main()
