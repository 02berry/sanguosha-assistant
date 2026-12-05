"""检查账号档案上限、角色保护和签到的成功条件。"""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from qibusha.daily import AccountStore, DailyGame
from qibusha.replay import ScreenTimeout


class AccountSigninTest(TestCase):
    def test_saved_roles_are_bounded_and_deletion_frees_a_slot(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "accounts.json"
            store = AccountStore(path)
            for value in range(100001, 100006):
                store.update(str(value), nickname=f"角色{value}", emulator="雷电", channel="OPPO", instance_index=0)
            with self.assertRaisesRegex(ValueError, "5 个账号"):
                store.update("100006", nickname="超出上限")
            store.update("100001", seven={"cleared": 91, "total": 550})
            self.assertEqual(AccountStore(path).get("100001")["nickname"], "角色100001")
            store.delete("100001")
            store.update("100006", nickname="新角色")
            self.assertFalse(AccountStore(path).get("100001"))

    def test_signin_waits_for_verified_inactive_button(self):
        before = object()
        after = object()
        replay = Mock()
        game = SimpleNamespace(replay=replay, screen_for=Mock(return_value=before), hit=Mock(return_value=True),
                               signin_button=Mock(return_value=(42, 55)), signin_complete=lambda screen: screen is after,
                               action=Mock(return_value=False), back=Mock())

        def wait(probe, **_options):
            self.assertIsNone(probe(before))
            return probe(after)

        replay.wait.side_effect = wait
        self.assertEqual(DailyGame.signin(game, on_open_page=True), "今日签到成功")
        replay.tap.assert_called_once_with((42, 55))
        replay.wait.side_effect = ScreenTimeout("绿色按钮仍在")
        with self.assertRaises(ScreenTimeout):
            DailyGame.signin(game, on_open_page=True)
