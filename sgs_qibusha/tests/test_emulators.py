from pathlib import Path
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from qibusha.adb import DeviceError
from qibusha.emulators import AUTO, CLIENTS, Emulator, select_connection
from qibusha.replay import Disconnected, Replay


class EmulatorSelectionTests(unittest.TestCase):
    def setUp(self):
        self.ld = Mock(name="雷电")
        self.mumu = Mock(name="MuMu")
        self.emulators = {"雷电": self.ld, "MuMu": self.mumu}
        self.ld_connection = SimpleNamespace(foreground=lambda: CLIENTS["官方版"], emulator=SimpleNamespace(name="雷电"))
        self.mumu_connection = SimpleNamespace(foreground=lambda: CLIENTS["OPPO"], emulator=SimpleNamespace(name="MuMu"))
        self.wait = Mock()

    def test_explicit_client_detects_its_unique_foreground(self):
        with patch("qibusha.emulators.connect_running", side_effect=[self.ld_connection, self.mumu_connection]):
            connection, package = select_connection(self.emulators, AUTO, "OPPO", self.wait)
        self.assertIs(connection, self.mumu_connection)
        self.assertEqual(package, CLIENTS["OPPO"])
        self.ld.launch.assert_not_called()
        self.mumu.launch.assert_not_called()

    def test_auto_asks_for_choice_with_two_active_games(self):
        with patch("qibusha.emulators.connect_running", side_effect=[self.ld_connection, self.mumu_connection]):
            with self.assertRaisesRegex(DeviceError, "请指定模拟器"):
                select_connection(self.emulators, AUTO, AUTO, self.wait)

    def test_frontmost_emulator_resolves_two_matching_auto_clients(self):
        for preferred, target, package in (("雷电", self.ld_connection, "官方版"), ("MuMu", self.mumu_connection, "OPPO")):
            with patch("qibusha.emulators.connect_running", side_effect=[self.ld_connection, self.mumu_connection]):
                self.assertEqual(select_connection(self.emulators, AUTO, AUTO, self.wait, preferred=preferred),
                                 (target, CLIENTS[package]))

    def test_frontmost_emulator_does_not_override_explicit_client(self):
        with patch("qibusha.emulators.connect_running", side_effect=[self.ld_connection, self.mumu_connection]):
            result = select_connection(self.emulators, AUTO, "OPPO", self.wait, preferred="雷电")
        self.assertEqual(result, (self.mumu_connection, CLIENTS["OPPO"]))

    def test_explicit_offline_mumu_launches_only_mumu(self):
        self.wait.return_value = self.mumu_connection
        with patch("qibusha.emulators.connect_running", return_value=None):
            connection, package = select_connection(self.emulators, "MuMu", AUTO, self.wait)
        self.assertIs(connection, self.mumu_connection)
        self.assertEqual(package, CLIENTS["OPPO"])
        self.mumu.launch.assert_called_once_with()
        self.ld.launch.assert_not_called()

    def test_mumu_transport_uses_manager_reported_endpoint(self):
        emulator = Emulator("MuMu", Path("mumu-cli.exe"), Path("adb.exe"))
        state = '{"0":{"is_process_started":true,"is_android_started":true,"adb_port":16384,"adb_host_ip":"127.0.0.1"}}'
        with patch("qibusha.emulators._manager", return_value=state):
            self.assertEqual(emulator.running_serial(), "127.0.0.1:16384")


class ReconnectPolicyTests(unittest.TestCase):
    def test_unchecked_reconnect_preserves_live_prompt_without_tap(self):
        device = Mock()
        replay = Replay(device, Mock(), Event(), reconnect=False)
        screen = Mock()
        screen.match.side_effect = lambda prompt: prompt == "relogin"
        with self.assertRaises(Disconnected):
            replay.handle_battle_reconnect(screen, {"official_relogin_prompt": "relogin"})
        device.tap.assert_not_called()
