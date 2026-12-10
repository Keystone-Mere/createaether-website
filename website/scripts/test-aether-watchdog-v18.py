"""Portable acceptance tests. No real processes or network are touched."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

spec = importlib.util.spec_from_file_location("watchdog", Path(__file__).with_name("aether-watchdog-v18.py"))
w = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = w
spec.loader.exec_module(w)
PLAYER = "5670207f-981f-4a60-9fea-06f0c1047c44"
SESSION = "e857914e-ae88-4a83-bda8-784cc2449c55"
OTHER = "9360c19e-17b1-4cb8-9b77-60372d5b5b1b"
NOW = 1800000000
TARGET = (123, "456")

def packet(health="healthy", received=NOW-10, sampled=NOW-12,
           session=SESSION, player=PLAYER, paused=False, hidden=False):
    return {"receivedAt": w.utc_stamp(received), "browser": {
        "schemaVersion": 1, "engineVersion": "1.7", "playerId": player,
        "sessionId": session, "history": [{"timestamp": w.utc_stamp(sampled),
            "health": health, "context": {"paused": paused, "hidden": hidden}}]}}

class ObservationTests(unittest.TestCase):
    def test_healthy_degraded_starting(self):
        for status in ("healthy", "degraded", "starting"):
            self.assertEqual(w.observe([packet(status)], PLAYER, NOW).reason, status)

    def test_stalled_fault(self):
        for status in ("stalled", "fault"):
            self.assertEqual(w.observe([packet(status)], PLAYER, NOW).reason, "renderer-"+status)

    def test_stale_telemetry(self):
        self.assertEqual(w.observe([packet(received=NOW-61, sampled=NOW-62)], PLAYER, NOW).reason, "telemetry-stale")

    def test_stale_renderer_sample(self):
        self.assertEqual(w.observe([packet(sampled=NOW-61)], PLAYER, NOW).reason, "render-samples-stale")

    def test_paused_or_hidden(self):
        for args in ({"paused": True}, {"hidden": True}, {"health": "paused"}, {"health": "hidden"}):
            self.assertEqual(w.observe([packet(received=NOW-100, sampled=NOW-101, **args)], PLAYER, NOW).reason, "suppressed")

    def test_identity_version_clock_invalid(self):
        wrong = packet()
        wrong["browser"]["engineVersion"] = "1.6"
        self.assertEqual(w.observe([wrong], PLAYER, NOW).reason, "identity-mismatch")
        self.assertEqual(w.observe([packet(player=OTHER)], PLAYER, NOW).reason, "identity-mismatch")
        self.assertEqual(w.observe([packet(received=NOW+10)], PLAYER, NOW).reason, "clock-invalid")
        self.assertEqual(w.observe([{}], PLAYER, NOW).reason, "telemetry-invalid")
        self.assertEqual(w.observe([], PLAYER, NOW).reason, "telemetry-missing")

    def test_session_isolation(self):
        new = packet(session=OTHER, sampled=NOW-80)
        old = packet(received=NOW-20, sampled=NOW-21)
        self.assertEqual(w.observe([new, old], PLAYER, NOW).reason, "render-samples-stale")

class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.p = w.Policy()
        self.bad = w.Observation("renderer-stalled", SESSION)
        self.good = w.Observation("healthy", SESSION)
        self.p.check(0, TARGET, True, self.good)

    def test_startup_and_confirmation(self):
        self.assertEqual(self.p.check(89, TARGET, True, self.bad), "startup-grace")
        self.assertEqual(self.p.check(90, TARGET, True, self.bad), "confirming-renderer-stalled")
        self.assertEqual(self.p.check(119, TARGET, True, self.bad), "confirming-renderer-stalled")
        self.assertEqual(self.p.check(120, TARGET, True, self.bad), "recover-renderer-stalled")

    def test_healthy_resets_confirmation(self):
        self.p.check(90, TARGET, True, self.bad)
        self.p.check(110, TARGET, True, self.good)
        self.assertEqual(self.p.check(120, TARGET, True, self.bad), "confirming-renderer-stalled")

    def test_server_storage_and_process_guard(self):
        self.p.check(90, TARGET, True, self.bad)
        self.assertEqual(self.p.check(120, TARGET, False, self.bad), "server-unavailable")
        self.assertEqual(self.p.check(130, TARGET, True, self.bad, False), "storage-unavailable")
        self.assertEqual(self.p.check(140, None, True, self.bad), "kiosk-not-unique")

    def test_new_process_or_session_grace(self):
        self.p.check(90, TARGET, True, self.bad)
        self.assertEqual(self.p.check(120, (124, "789"), True, self.bad), "startup-grace")
        self.assertEqual(self.p.check(220, (124, "789"), True, w.Observation("renderer-stalled", OTHER)), "startup-grace")

    def test_no_recovery_for_ambiguous_conditions(self):
        for reason in ("telemetry-missing", "telemetry-invalid", "suppressed", "degraded", "identity-mismatch", "clock-invalid", "telemetry-unreadable"):
            self.assertEqual(self.p.check(120, TARGET, True, w.Observation(reason, SESSION)), reason)

class KioskIdentityTests(unittest.TestCase):
    profile = "/home/aether/.config/aether-fullscreen-test"
    url = b"http://127.0.0.1:8093/display/enterprise-v17/"
    flags = (b"/usr/lib/chromium/chromium --force-renderer-accessibility "
             b"--enable-remote-extensions --show-component-extension-options "
             b"--enable-gpu-rasterization --no-default-browser-check --disable-pings "
             b"--media-router=0 --disable-dev-shm-usage --enable-remote-extensions "
             b"--load-extension --use-angle=gles --ozone-platform=wayland "
             b"--password-store=basic --kiosk "
             b"--user-data-dir=/home/aether/.config/aether-fullscreen-test "
             b"--no-first-run --disable-session-crashed-bubble --disable-infobars "
             + url)
    def test_exact_flattened_title(self):
        self.assertTrue(w.kiosk_args_match(self.flags+b"\0", self.profile))

    def test_normal_argv(self):
        self.assertTrue(w.kiosk_args_match(
            b"\0".join(self.flags.split(b" "))+b"\0", self.profile))

    def test_flattened_near_matches_fail_closed(self):
        for bad in (self.flags.replace(b"--kiosk", b"--not-kiosk"),
                    self.flags.replace(self.url, self.url+b"other"),
                    self.flags.replace(b"fullscreen-test", b"other-profile"),
                    self.flags+b" --type=renderer",
                    self.flags+b" --kiosk",
                    self.flags.replace(b"--no-first-run", b"--unknown"),
                    self.flags.replace(b" --kiosk", b"  --kiosk"),
                    self.flags.replace(b"--kiosk", b'"--kiosk"')):
            with self.subTest(bad=bad):
                self.assertFalse(w.kiosk_args_match(bad+b"\0", self.profile))

    def test_normal_argv_conflicts(self):
        args = b"\0".join(self.flags.split(b" "))+b"\0"
        for extra in (b"--type=renderer", b"--type", b"--user-data-dir=/tmp/other",
                      b"--kiosk", self.url):
            with self.subTest(extra=extra):
                self.assertFalse(w.kiosk_args_match(args+extra+b"\0", self.profile))


class PersistenceTests(unittest.TestCase):
    def test_rotation_and_incomplete_line(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t)
            older = packet(received=NOW-30, sampled=NOW-31)
            newer = packet()
            (path/"telemetry.ndjson.1").write_text(json.dumps(older)+"\n", encoding="utf-8")
            (path/"telemetry.ndjson").write_text(json.dumps(newer)+"\n{\"incomplete", encoding="utf-8")
            self.assertEqual(w.batches(path), [newer, older])
            (path/"telemetry.ndjson").unlink()
            self.assertEqual(w.batches(path), [older])

    def test_persisted_rate_limit(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)
            j = w.Journal(p)
            j.initialize()
            for i in range(3):
                self.assertTrue(j.reserve(NOW+i))
            self.assertFalse(w.Journal(p).reserve(NOW+10))
            self.assertTrue(w.Journal(p).reserve(NOW+3600))

    def test_corrupt_budget_missing_budget_clock_rollback(self):
        with tempfile.TemporaryDirectory() as t:
            j = w.Journal(Path(t))
            j.initialize()
            j.reserve(NOW)
            with self.assertRaises(ValueError):
                j.reserve(NOW-100)
            j.budget.write_text("invalid", encoding="utf-8")
            with self.assertRaises(ValueError):
                j.reserve(NOW)
            j.budget.unlink()
            j.audit.touch()
            with self.assertRaises(ValueError):
                j.reserve(NOW)

    def test_audit_rotation(self):
        with tempfile.TemporaryDirectory() as t, patch.object(w, "AUDIT_LIMIT", 180):
            j = w.Journal(Path(t))
            for i in range(5):
                j.event("test", number=i)
            self.assertTrue(j.audit.with_suffix(".ndjson.1").exists())
            self.assertLessEqual(j.audit.stat().st_size, 180)

    def test_changed_pid_never_signalled(self):
        with tempfile.TemporaryDirectory() as t:
            j = w.Journal(Path(t))
            with patch.object(w.os, "pidfd_open", return_value=42, create=True), \
                 patch.object(w.os, "close"), \
                 patch.object(w, "process_identity", return_value=(123, "999")), \
                 patch.object(w.signal, "pidfd_send_signal", create=True) as send:
                self.assertFalse(w.recover(TARGET, Path(t), j, "test"))
                send.assert_not_called()
                self.assertFalse(j.budget.exists())

if __name__ == "__main__":
    unittest.main(verbosity=2)
