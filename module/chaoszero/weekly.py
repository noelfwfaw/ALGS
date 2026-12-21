"""卡厄思周本（模擬 → 戰鬥訓練 → 挑戰）.

路径（2026-12-21 截图实测）：

    主界面 --右侧竖排菜单「模擬」--> 模擬（四张卡）
        第一张卡「戰鬥訓練」下面写着「挑戰 3/3」，点它进 戰鬥訓練
    戰鬥訓練 --左侧最下面的「挑戰」页签--> 挑战页
        右侧上下两张副本卡：上=嚎叫浪子，下=面對的恐懼，两个副本共用每周 3 次
        页签胶囊里印着剩余次数 m/n（未选中在 x≈218，选中后右移到 x≈320）
    挑战页 --副本卡--> 配置隊伍
        右侧难度转盘 1..10：选中的数字固定在中间橙色括号里（中心 x≈1064），
        左右各露 3 个相邻难度、每档 62px；点旁边数字会把它转到中间。
        底部「進入」胶囊显示「免費進入 m/3」。
    配置隊伍 --進入--> 可能弹「更高難度已解鎖」确认框（取消/進入）
        --> 战斗 --> 结算页（下個難度/重新開始/確認）--確認--> 配置隊伍

次数：两个副本共用每周 3 次免费次数，打完一场结算后 3/3 → 2/3 → 1/3 → 0/3。
读到 0（或本轮把读到的次数全部打满）就按挑战页右上角「剩餘X天Y小時」倒计时
排到下周重置后；倒计时读不出来退回下周一 05:00。只打免费次数，不配队、
不碰预设，沿用游戏里当前队伍。

复用了 `ChaoszeroSimulation` 的两段现成实现：
- `sim_open()`：主界面 → 模擬 → 戰鬥訓練（同一张卡、同一套转场重试）；
- `sim_fight_once()`：進入 → 确认框 → 自动战斗 → 结算 → 確認 → 回到配置隊伍。
"""

import datetime
import re

from module.base.timer import Timer
from module.chaoszero.assets import TEAM_ENTER, TEAM_TITLE, TRAINING_TITLE
from module.chaoszero.chaoszero_ui import page_main
from module.chaoszero.ocr import ChaoszeroOcr
from module.chaoszero.simulation import ChaoszeroSimulation
from module.logger import logger

# 戰鬥訓練左侧最下面那个「挑戰」页签（与战斗训练的 TrainingChallenge 同一个点）。
WEEKLY_TAB_X = 160
WEEKLY_TAB_Y = 521
# 选中时白色胶囊的位置（未选中时胶囊在 x≈192..245）。用亮度占比先确认页签已选中，
# 再用 OCR 读胶囊里的 m/n：实测选中态白色占比 0.877、未选中处 0.000。
WEEKLY_TAB_PILL = (288, 509, 354, 531)
WEEKLY_TAB_BRIGHT = 0.5

# 挑战页右侧两张副本卡：上=嚎叫浪子，下=面對的恐懼（实测卡框 y 126..251 / 264..389）。
# 点卡片左侧文字附近，避开右边那排奖励图标（x≥1060）。
WEEKLY_DUNGEONS = ('嚎叫浪子', '面對的恐懼')
WEEKLY_CARD_X = 920
WEEKLY_CARD_Y = (188, 326)
# 配置隊伍页右上角的副本名（「挑戰」下面那行）。
WEEKLY_TEAM_NAME_AREA = (865, 90, 1010, 130)

# 难度转盘：橙色括号框住选中数字，固定在中槽 x≈1064；左右各 3 档、每档 62px。
WEEKLY_DIFFICULTY_MAX = 10
WEEKLY_DIFFICULTY_BOX = (1037, 176, 1092, 239)
WEEKLY_DIFFICULTY_TEXT = (1038, 180, 1092, 238)
WEEKLY_DIFFICULTY_CENTER_X = 1064
WEEKLY_DIFFICULTY_STEP = 62
WEEKLY_DIFFICULTY_Y = 207
WEEKLY_DIFFICULTY_PRESS = 1.5

# 配置隊伍页底部「免費進入 m/3」里的那组数字。
WEEKLY_ATTEMPTS_AREA = (1185, 645, 1232, 672)
# 挑战页右上角的周重置倒计时「剩餘X天Y小時」。
WEEKLY_COUNTDOWN_AREA = (820, 82, 950, 110)
# 倒计时只显示到小时且可能向上/向下取整，多留 1 小时 5 分钟确保落在重置之后。
WEEKLY_RESET_MARGIN = datetime.timedelta(hours=1, minutes=5)
# 倒计时读不出来时的兜底：下周一 05:00（游戏周重置在周一凌晨，05:00 一定已过）。
WEEKLY_RESET_FALLBACK_HOUR = 5

WEEKLY_ENTRY_TIMEOUT = 15
WEEKLY_TAB_TIMEOUT = 20
WEEKLY_DIFFICULTY_TIMEOUT = 12


class ChaoszeroWeekly(ChaoszeroSimulation):
    """
    Weekly 挑戰 (嚎叫浪子 / 面對的恐懼) of 卡厄思梦境.

    Pages:
        in: page_main
        out: page_main
    """

    # ------------------------------------------------------------------ 读取

    @staticmethod
    def weekly_parse_fraction(text):
        """
        Parse `'3/3'` into `(3, 3)`; anything unreadable returns None.

        Args:
            text (str): OCR output.

        Returns:
            tuple | None: (left, total) with 0 <= left <= total.
        """
        match = re.search(r'(\d+)\s*/\s*(\d+)', str(text or ''))
        if not match:
            return None
        left, total = int(match.group(1)), int(match.group(2))
        if total <= 0 or left < 0 or left > total:
            return None
        return left, total

    def weekly_tab_selected(self):
        """
        Whether the white `m/n` pill sits at the selected 挑戰 tab position.

        Returns:
            bool: True if that area is mostly bright (the white pill).
        """
        image = self.image_crop(WEEKLY_TAB_PILL).astype(int)
        return float((image.min(axis=2) > 190).mean()) > WEEKLY_TAB_BRIGHT

    def weekly_read_tab_attempts(self):
        """
        Read `m/n` from the selected 挑戰 tab pill.

        Returns:
            tuple | None: (left, total), None when unreadable.
        """
        if not self.weekly_tab_selected():
            return None
        ocr = ChaoszeroOcr(WEEKLY_TAB_PILL, lang='cnocr', letter=(40, 40, 40),
                           threshold=110, scale=3.0, name='CZ_WEEKLY_TAB')
        ocr.SHOW_LOG = False
        return self.weekly_parse_fraction(ocr.ocr(self.device.image))

    def weekly_read_team_attempts(self):
        """
        Read `m/3` from the `免費進入` pill on the team page.

        Returns:
            tuple | None: (left, total), None when unreadable.
        """
        ocr = ChaoszeroOcr(WEEKLY_ATTEMPTS_AREA, lang='cnocr', scale=3.0,
                           name='CZ_WEEKLY_ATTEMPTS')
        ocr.SHOW_LOG = False
        return self.weekly_parse_fraction(ocr.ocr(self.device.image))

    def weekly_read_team_dungeon(self, timeout=4):
        """
        OCR the dungeon name in the top-right corner of the team page.

        Args:
            timeout (int): Seconds.

        Returns:
            str: Recognised name, or the last raw text when unknown.
        """
        ocr = ChaoszeroOcr(WEEKLY_TEAM_NAME_AREA, lang='cnocr', scale=2.0,
                           name='CZ_WEEKLY_NAME')
        ocr.SHOW_LOG = False
        text = ''
        for _ in self.loop(timeout=timeout):
            text = str(ocr.ocr(self.device.image)).strip()
            if text in WEEKLY_DUNGEONS:
                return text
        return text

    def weekly_selected_difficulty(self):
        """
        Read the difficulty number inside the orange brackets.

        Returns:
            int | None: 1..10, None when the selector or the number is unreadable.
        """
        image = self.image_crop(WEEKLY_DIFFICULTY_BOX).astype(int)
        red, green, blue = image[:, :, 0], image[:, :, 1], image[:, :, 2]
        orange = int(((red > 200) & (green > 80) & (green < 190) & (blue < 120)).sum())
        if orange < 80:
            return None
        ocr = ChaoszeroOcr(WEEKLY_DIFFICULTY_TEXT, lang='cnocr', scale=3.0,
                           name='CZ_WEEKLY_DIFFICULTY')
        ocr.SHOW_LOG = False
        text = str(ocr.ocr(self.device.image)).strip()
        if not re.fullmatch(r'\d{1,2}', text):
            return None
        value = int(text)
        if not 1 <= value <= WEEKLY_DIFFICULTY_MAX:
            return None
        return value

    def weekly_read_countdown(self):
        """
        Parse the weekly reset countdown `剩餘X天Y小時` from the challenge page.

        Returns:
            datetime.timedelta | None: Remaining time, None when unreadable.
        """
        ocr = ChaoszeroOcr(WEEKLY_COUNTDOWN_AREA, lang='cnocr', scale=3.0,
                           name='CZ_WEEKLY_COUNTDOWN')
        ocr.SHOW_LOG = False
        text = str(ocr.ocr(self.device.image))
        match = re.search(r'(\d+)\s*天\s*(\d+)\s*小時', text)
        if match:
            return datetime.timedelta(days=int(match.group(1)), hours=int(match.group(2)))
        match = re.search(r'(\d+)\s*天', text)
        if match:
            return datetime.timedelta(days=int(match.group(1)))
        match = re.search(r'(\d+)\s*小時', text)
        if match:
            return datetime.timedelta(hours=int(match.group(1)))
        match = re.search(r'(\d+)\s*分', text)
        if match:
            return datetime.timedelta(minutes=int(match.group(1)))
        return None

    def weekly_reset_target(self, now=None):
        """
        Compute the datetime of the next weekly reset.

        Args:
            now (datetime.datetime | None): Injectable clock for tests.

        Returns:
            datetime.datetime: After the weekly reset.
        """
        now = now or datetime.datetime.now()
        delta = self.weekly_read_countdown()
        if delta is not None:
            target = now + delta + WEEKLY_RESET_MARGIN
            logger.info(f'Weekly reset countdown: {delta}, schedule at {target:%Y-%m-%d %H:%M:%S}')
            return target
        days_ahead = (7 - now.weekday()) % 7
        target = (now + datetime.timedelta(days=days_ahead)).replace(
            hour=WEEKLY_RESET_FALLBACK_HOUR, minute=0, second=0, microsecond=0)
        if target <= now:
            target += datetime.timedelta(days=7)
        logger.info(f'Weekly countdown unreadable, fall back to {target:%Y-%m-%d %H:%M:%S}')
        return target

    # ------------------------------------------------------------------ 寻路

    def weekly_switch_challenge(self, timeout=WEEKLY_TAB_TIMEOUT):
        """
        Make sure the bottom-most 挑戰 tab is open and read its attempts badge.

        Pages:
            in: 戰鬥訓練
            out: 戰鬥訓練 · 挑戰

        Args:
            timeout (int): Seconds.

        Returns:
            tuple | None: (left, total) attempts, None when the tab never opened.
        """
        press = Timer(2)
        for _ in self.loop(timeout=timeout):
            if self.ui_additional():
                continue
            attempts = self.weekly_read_tab_attempts()
            if attempts is not None:
                logger.info(f'挑戰 tab is open, weekly attempts left: {attempts[0]}/{attempts[1]}')
                return attempts
            if press.reached():
                press.reset()
                self.device.click_record_clear()
                self.tap_point(WEEKLY_TAB_X, WEEKLY_TAB_Y, name='CHAOSZERO_WEEKLY_TAB')
        logger.warning('Can not read the weekly attempts on the 挑戰 tab')
        return None

    def weekly_open_dungeon(self, dungeon, timeout=WEEKLY_ENTRY_TIMEOUT):
        """
        Tap the configured dungeon card and wait for 配置隊伍.

        Pages:
            in: 戰鬥訓練 · 挑戰
            out: 配置隊伍

        Args:
            dungeon (str): 嚎叫浪子 / 面對的恐懼.
            timeout (int): Seconds.

        Returns:
            bool: If the team page opened.
        """
        index = WEEKLY_DUNGEONS.index(dungeon)
        y = WEEKLY_CARD_Y[index]
        press = Timer(2)
        for _ in self.loop(timeout=timeout):
            if self.ui_additional():
                continue
            if self.appear(TEAM_TITLE, offset=(20, 20)):
                return True
            if press.reached():
                press.reset()
                self.device.click_record_clear()
                self.tap_point(WEEKLY_CARD_X, y, name=f'CHAOSZERO_WEEKLY_DUNGEON_{index + 1}')
        logger.warning(f'Can not open the {dungeon} dungeon card')
        return False

    def weekly_enter_dungeon(self, dungeon, attempts=2):
        """
        Open the configured dungeon and verify the team page belongs to it.

        Pages:
            in: 戰鬥訓練 · 挑戰
            out: 配置隊伍

        Args:
            dungeon (str): 嚎叫浪子 / 面對的恐懼.
            attempts (int): How many times to try when the wrong card opened.

        Returns:
            bool: If the team page is for that dungeon.
        """
        for _ in range(attempts):
            if not self.weekly_open_dungeon(dungeon):
                return False
            name = self.weekly_read_team_dungeon()
            if name == dungeon:
                return True
            if name not in WEEKLY_DUNGEONS:
                logger.warning(f'Dungeon name unreadable ({name!r}), take the configured one {dungeon}')
                return True
            logger.warning(f'Opened {name} instead of {dungeon}, go back and try again')
            self.device.adb_shell(['input', 'keyevent', '4'])
            if not self.wait_until_appear(TRAINING_TITLE, offset=(20, 20), timeout=10, settle=2):
                logger.warning('Did not get back to the 戰鬥訓練 page')
                return False
        return False

    # ------------------------------------------------------------------ 难度

    def weekly_set_difficulty(self, difficulty, timeout=WEEKLY_DIFFICULTY_TIMEOUT):
        """
        Turn the difficulty carousel until `difficulty` sits in the centre box.

        The selected number is always drawn in the centre slot; each side shows
        up to three neighbours. Clicking a neighbour moves it into the centre,
        so the click offset is clamped to ±3 slots and the result is re-read.

        Pages:
            in: 配置隊伍
            out: 配置隊伍

        Args:
            difficulty (int): 1..10.
            timeout (int): Seconds.

        Returns:
            bool: If that difficulty ended up selected.
        """
        self.wait_until_still(WEEKLY_DIFFICULTY_BOX, timeout=3)
        press = Timer(WEEKLY_DIFFICULTY_PRESS)
        for _ in self.loop(timeout=Timer(timeout, count=3)):
            if self.ui_additional():
                continue
            current = self.weekly_selected_difficulty()
            if current == difficulty:
                logger.info(f'Difficulty: {difficulty}')
                return True
            if current is None:
                continue
            if press.reached():
                press.reset()
                step = max(-3, min(3, difficulty - current))
                x = WEEKLY_DIFFICULTY_CENTER_X + step * WEEKLY_DIFFICULTY_STEP
                logger.info(f'Difficulty {current} -> {difficulty}, tap {current + step}')
                self.device.click_record_clear()
                self.tap_point(x, WEEKLY_DIFFICULTY_Y,
                               name=f'CHAOSZERO_WEEKLY_DIFFICULTY_{difficulty}')
        logger.warning(f'Can not make sure the difficulty is {difficulty}')
        return False

    def weekly_configure(self, difficulty):
        """
        Wait for the team page to settle and set the configured difficulty.

        Pages:
            in: 配置隊伍
            out: 配置隊伍

        Args:
            difficulty (int): 1..10.

        Returns:
            bool: If the difficulty is confirmed.
        """
        self.wait_until_appear(TEAM_ENTER, offset=(20, 20), timeout=5, settle=2)
        return self.weekly_set_difficulty(difficulty)

    # ------------------------------------------------------------------ 战斗

    def weekly_fight_all(self, remaining):
        """
        Fight until the attempts seen at the start are used up.

        Pages:
            in: 配置隊伍
            out: 配置隊伍

        Args:
            remaining (int): Free attempts left read before the first battle.

        Returns:
            int: How many battles were fought.
        """
        fought = 0
        for _ in range(remaining):
            if not self.sim_fight_once():
                logger.warning('The weekly battle did not start, stop')
                break
            fought += 1
            logger.info(f'Weekly: round {fought}/{remaining} done')
            attempts = self.weekly_read_team_attempts()
            if attempts is not None:
                logger.info(f'Weekly attempts left: {attempts[0]}/{attempts[1]}')
                if attempts[0] <= 0:
                    break
            else:
                logger.warning('Attempts counter unreadable after the battle')
        return fought

    def run(self):
        """
        Pages:
            in: page_main
            out: page_main
        """
        logger.hr('卡厄思周本', level=1)
        dungeon = str(self.config.ChaoszeroWeekly_Dungeon).strip()
        if dungeon not in WEEKLY_DUNGEONS:
            logger.warning(f'Unknown weekly dungeon {dungeon!r}, fall back to {WEEKLY_DUNGEONS[0]}')
            dungeon = WEEKLY_DUNGEONS[0]
        difficulty = int(self.config.ChaoszeroWeekly_Difficulty)
        if not 1 <= difficulty <= WEEKLY_DIFFICULTY_MAX:
            logger.warning(f'Unknown weekly difficulty {difficulty}, '
                           f'fall back to {WEEKLY_DIFFICULTY_MAX}')
            difficulty = WEEKLY_DIFFICULTY_MAX
        logger.info(f'Weekly target: {dungeon}, difficulty {difficulty}')

        # 和战斗训练一样先退回主界面：模擬 那几张页之间没有 link，ui_goto 走不了。
        if not self.ui_page_appear(page_main):  # alas-lint: allow - "not at the lobby" is the question; sim_quit() is bounded and ends at the boot loop
            self.sim_quit()

        if not self.sim_open():
            logger.warning('Cannot open 戰鬥訓練, retry in 15 minutes')
            self.config.task_delay(minute=15)
            return

        attempts = self.weekly_switch_challenge()
        if attempts is None:
            logger.warning('Cannot read the weekly attempts, retry in 15 minutes')
            self.sim_quit()
            self.config.task_delay(minute=15)
            return

        remaining = attempts[0]
        if remaining <= 0:
            logger.info('No weekly attempts left, schedule after the weekly reset')
            reset_at = self.weekly_reset_target()
            self.sim_quit()
            self.config.task_delay(target=reset_at)
            return

        reset_at = self.weekly_reset_target()
        if not self.weekly_enter_dungeon(dungeon):
            logger.warning(f'Cannot open {dungeon}, retry in 15 minutes')
            self.sim_quit()
            self.config.task_delay(minute=15)
            return

        if not self.weekly_configure(difficulty):
            logger.warning('The difficulty is not confirmed, skip the battle')
            self.sim_quit()
            self.config.task_delay(minute=15)
            return

        team_attempts = self.weekly_read_team_attempts()
        if team_attempts is None:
            logger.warning('Cannot read the free attempts on the team page, skip the battle')
            self.sim_quit()
            self.config.task_delay(minute=15)
            return
        if team_attempts[0] <= 0:
            logger.info('No free weekly attempts left, schedule after the weekly reset')
            self.sim_quit()
            self.config.task_delay(target=reset_at)
            return
        remaining = min(remaining, team_attempts[0])

        fought = self.weekly_fight_all(remaining)
        left = max(remaining - fought, 0)
        final = self.weekly_read_team_attempts()
        if final is not None:
            left = final[0]
        logger.info(f'Weekly done: fought {fought}, attempts left {left}')

        self.sim_quit()
        if left <= 0 or fought >= remaining:
            logger.info(f'All weekly attempts used, next run after {reset_at:%Y-%m-%d %H:%M:%S}')
            self.config.task_delay(target=reset_at)
        else:
            logger.warning('Weekly attempts remain, retry in 15 minutes')
            self.config.task_delay(minute=15)
