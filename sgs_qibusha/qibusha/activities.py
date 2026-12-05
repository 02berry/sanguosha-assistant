"""活动场的共用入口及各玩法的分流。"""

from .__main__ import DATA
from .adb import Device
from .catalog import read_json
from .daily import DailyGame
from .game import ENTRY_PROMPTS, Game
from .replay import Replay, ScreenTimeout, load_locators
from .vision import VisionError, WindowsOcr, normalize_text


def _label(game, screen, label):
    try:
        lines = game.replay.ocr.read(screen.frame, scale=1.15)
    except VisionError:
        return None
    points = {line.center for line in lines if normalize_text(line.text) == label}
    return next(iter(points)) if len(points) == 1 else None


def prepare_activity(connection, package, stop, log, *, fishing=False):
    """关闭共用弹窗，确认大厅后打开活动场，再交给玩法自己的入口识别。"""
    device = Device(connection.emulator.adb, connection.serial, package=package,
                    transport_id=connection.transport_id)
    try:
        replay = Replay(device, WindowsOcr(), stop, notify=log, reconnect=False)
        locators = load_locators(read_json(DATA / "profile.json") | read_json(DATA / "entry_ui.json"), DATA)
        game = Game(replay, locators, allow_battle_exit=False)

        if fishing:
            daily = DailyGame(replay, locators | load_locators(read_json(DATA / "daily_ui.json"), DATA),
                              allow_battle_exit=False)
            daily.initial_signin(claim=False)
            log("正在确认阿超钓鱼入口")
            daily.enter_fishing(for_daily=False)
            return

        def activity_frame(current):
            return (game.hit(current, "activity_qibusha") or _label(game, current, "闲趣百市")
                    or _label(game, current, "屯田"))

        screen = replay.screen()
        if any(game.hit(screen, name) for name in ENTRY_PROMPTS):
            log("关闭已识别的游戏入口弹窗")
            screen = game._dismiss_entry_prompts(screen, accept=activity_frame)
        if game.hit(screen, "lobby_activity"):
            log("从大厅打开活动场")
            try:
                game.advance_entry(screen, "lobby_activity", activity_frame, "活动场入口")
            except ScreenTimeout:
                pass
    finally:
        device.close()
