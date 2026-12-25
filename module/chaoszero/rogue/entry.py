"""普通与赛季卡厄思的入场流程。"""

import re

import numpy as np

from module.base.timer import Timer
from module.chaoszero.assets import (
    DIALOG_ENTER, ROGUE_DISTORTION_LABEL, ROGUE_DREAM_NOTICE, ROGUE_DREAM_OFF, ROGUE_DREAM_OK,
    ROGUE_DREAM_ON, ROGUE_MODE_ENTRY, ROGUE_SEASON_HUB, ROGUE_SEASON_HUB_S6, ROGUE_SEASON_REROLL,
    ROGUE_SEASON_TITLE, ROGUE_WORLD_ENTER, ROGUE_WORLD_JIANGLIN, ROGUE_WORLD_LANHU,
    ROGUE_WORLD_LIST, ROGUE_WORLD_SHENPAN, ROGUE_WORLD_SHUANG, ROGUE_WORLD_WUZHI, TEAM_TITLE,
)
from module.chaoszero.chaoszero_ui import CHAOSZERO_WAKE
from module.chaoszero.page import page_main
from module.chaoszero.rogue.events import SEASON_WORLDS
from module.exception import RequestHumanTakeover
from module.logger import logger

# 梦境模式说明页左下 `一週內不再顯示` 勾选框（未勾 0 / 已勾 ~427 橙像素，2026-11-23 实测）。
DREAM_HIDE_BOX = (771, 646, 800, 675)
DREAM_HIDE_POINT = (785, 660)
DREAM_HIDE_ORANGE_MIN = 100

# 大厅右侧竖排菜单（故事 / 出征 / 模擬 / 卡厄思 / 方舟都市 / 戰鬥員 / 救援）里
# 「卡厄思」那一条的图标中心。2026-11-14 实机逐项对齐过：故事 122 / 出擊 200 /
# 模擬 262 / 卡厄思 322 / 方舟都市 390 / 戰鬥員 450 / 救援 520。
# ❗v1 写的是 (1200,400)，那一格是「方舟都市」，点下去会开政策室。
LOBBY_ROGUE = (1215, 322)

# 卡厄思顯現的世界列表里「霧之城市」那颗星球（列表共五颗，位置按当前赛季排布）。
# 只点一次就会进详情页，认不出详情页的 `進入` 就收工，不盲点第二下。
WORLD_CARD = (715, 470)

# 世界列表一共五个世界，横向排开，**列表可以被左右拖动**，而且位置是游戏记住的：
# 最右边的「降臨的混沌」默认在屏幕外，必须往右拖才看得见（用户 2026-11-14 确认）。
# 所以不写死坐标：每个世界的名字标签（含阵营图标）做模板，命中位置 + 固定的
# 「标签中心 → 星球中心」向量 = 点击点。星球直径约 180，差二三十像素照样点得中。
# 匹配分（216 帧以外的实测）：自己帧 1.000，同页别的世界 ≤0.61，
# 详情页/大厅/局内 ≤0.80（详情页右侧面板写着同名大字，但只在世界列表里搜）。
WORLD_LABELS = {
    '雙星之影': ROGUE_WORLD_SHUANG,
    '審判之沼': ROGUE_WORLD_SHENPAN,
    '藍壺': ROGUE_WORLD_LANHU,
    '霧之城市': ROGUE_WORLD_WUZHI,
    '降臨的混沌': ROGUE_WORLD_JIANGLIN,
}
WORLD_OFFSETS = {
    '雙星之影': (-206, -15),
    '審判之沼': (-209, 12),
    '藍壺': (-185, -6),
    '霧之城市': (-238, 1),
    '降臨的混沌': (-247, -21),
}
# 往右拖 = 露出右边的世界；先拖回最左做归一化，再一屏一屏往右找。
WORLD_SCROLL = ((1080, 400), (330, 400))
WORLD_SCROLL_BACK = ((330, 400), (1080, 400))
WORLD_REWINDS = 2
WORLD_SCANS = 3
# 队伍页和世界详情页的左上角返回箭头。
WORLD_BACK_POINT = (45, 37)

# 卡厄思（两卡）页左边的「卡厄思顯現」那张大卡片的中心。文字标签在
# (300,550)-(500,600)，但实测点文字命中率不稳定（点击落点会左右飘），
# 点卡片本体 (330,420) 才是这块大按钮的中心。
MODE_CARD = (330, 420)

# 「配置隊伍」页右上角的**梦境模式**开关（用户 2026-11-14 提供两态截图）。
# 开关本体 (940,14)-(1078,56)，点中心 (1010,35) 即可，两态同一个位置：
#   * 关：浅色页面，轨道右侧是浅灰，滑块暗紫在**左**，`儲存資料儲存上限 100pt`；
#   * 开：整页变紫，滑块亮白在**右**，上限 110pt（战利品更好，刷档要开）。
# 两态模板互斥（交叉分 0.485 / 0.496），自匹配 0.999/1.000；877 帧里按
# `area ± 20` 的局部窗口扫，`关` 只在队伍页命中 7 次（0.997~0.999），
# 次高 0.562；`开` 在旧素材里 0 命中（最高 0.658），等实机拨一遍确认。
DREAM_POINT = (1010, 35)
DREAM_TRIES = 4
LOBBY_SEASON = (1100, 665)
SEASON_HUB_CHAOS = (391, 408)
SEASON_HUB_S6_CHAOS = (160, 612)
SEASON_DIFF_ENTER = (1180, 660)
SEASON_REROLL_POINT = (1065, 587)
SEASON_TEAM_PT_RETRIES = 3
SEASON_WHEEL_AREA = (50, 135, 126, 570)
SEASON_WHEEL_X = 88
SEASON_SCROLL_TOP = ((88, 180), (88, 560))
SEASON_SCROLL_BOT = ((88, 560), (88, 180))
SEASON_SCROLL_MID = ((88, 450), (88, 250))
SEASON_SCROLL_TIMES = 3
SEASON_LOCKED_AREA = (200, 260, 860, 460)
SEASON_LOCKED_WHITE = 0.75
SEASON_LOCKED_CLOSE = (640, 660)
SEASON_TIER_Y = {
    1: 167,
    2: 253,
    3: 339,
    4: 425,
    5: 511,
    6: 410,
    7: 197,
    8: 284,
    9: 369,
    10: 455,
    11: 541,
}
SEASON_GLOW_TOLERANCE = 25
SEASON_DIFF_MAX = 11
SEASON_DIFF_TRIES = 4
SEASON_TAB_NORMAL_AREA = (18, 82, 180, 120)
SEASON_TAB_DISASTER_AREA = (180, 82, 342, 120)
SEASON_TAB_NORMAL_POINT = (99, 101)
SEASON_TAB_DISASTER_POINT = (261, 101)
SEASON_TAB_BRIGHT_MIN = 100
SEASON_TAB_MARGIN = 50
SEASON_TAB_TRIES = 4
SEASON_DISASTER_VALUES = ('災害', '災厄', '灾害', '灾厄')
DISTORTION_SWITCH_AREA = (718, 45, 810, 78)
DISTORTION_POINT = (764, 61)
DISTORTION_ORANGE_MIN = 400
DISTORTION_TRIES = 4
SEASON_DREAM_POINT = (1189, 35)

# 客户端断线恢复弹窗：`撤退`(470,508) 会弃掉这一局，只点 `繼續進行`(815,508)。
RESUME_CONTINUE_POINT = (815, 551)

# 队伍页右下角的 `進入`：位置固定 (1200,657)，但**不要用模板认它** ——
# 梦境模式开启后整页变紫，浅色页上量的按钮模板会失配。页面身份靠标题
# `配置隊伍`（TEAM_TITLE），按钮按坐标点。
TEAM_ENTER_POINT = (1200, 657)

# 认不出页面时最多唤醒几次：待机立绘点一下就回大厅；连点只会撞看门狗
# （12 次同名点击 = 客户端重启）。
WAKE_TRIES = 3


class RogueEntry:
    """从大厅选世界、配置队伍并确认入场。依赖游戏 UI 的截图循环和点击方法，
    以及任务提供的局内页面判据、存档上限读取和异常截图。
    """

    def rogue_world_appear(self, world):
        """
        Locate one world name label on the 卡厄思顯現 world list.

        Args:
            world (str): 世界名，`WORLD_LABELS` 的键。

        Returns:
            tuple: 标签中心 (x, y)；没找到返回 None。
        """
        button = WORLD_LABELS.get(world)
        if button is None:
            return None
        # offset 放到近全屏：列表能被拖，标签的 y 只有两档（上排 220 / 下排 490），
        # x 随拖动在 60~1280 之间。0.85 的阈值下 216 帧里没有误命中。
        if self.appear(button, offset=(620, 340), similarity=0.85):
            x1, y1, x2, y2 = button.button
            return (x1 + x2) // 2, (y1 + y2) // 2
        return None

    def rogue_world_select(self, world, timeout=90):
        """
        Scroll the world list to the configured world and open its detail page.

        Pages:
            in:  卡厄思顯現 世界列表
            out: 目标世界的详情页（`ROGUE_WORLD_ENTER`）

        Args:
            world (str): 世界名，`WORLD_LABELS` 的键。

        Returns:
            bool: If the target world detail page is up.
        """
        logger.hr('Pick the world %s' % world, level=2)
        if world not in WORLD_LABELS:
            logger.warning('Unknown world %s, keep the one the game shows' % world)
            return True

        press = Timer(2, count=2)
        rewinds = 0
        scans = 0

        for _ in self.loop(timeout=timeout):
            self.device.stuck_record_clear()

            if self.appear(ROGUE_WORLD_ENTER, offset=(10, 10), similarity=0.92):
                logger.info('World detail page is up')
                return True

            center = self.rogue_world_appear(world)
            if center is not None:
                if press.reached():
                    press.reset()
                    dx, dy = WORLD_OFFSETS[world]
                    x, y = center[0] + dx, center[1] + dy
                    logger.info('Open the world %s at (%s, %s)' % (world, x, y))
                    self.tap_point(x, y, name='ROGUE_WORLD_PICK')
                continue

            # ❗列表的位置是游戏记住的：先统一拖回最左做归一化，再一屏一屏往右找，
            # 否则「上次停在第 5 个世界」时会永远找不到左边的世界。
            if rewinds < WORLD_REWINDS:
                if press.reached():
                    press.reset()
                    rewinds += 1
                    logger.info('Scroll the world list back (%s/%s)'
                                % (rewinds, WORLD_REWINDS))
                    self.device.swipe(WORLD_SCROLL_BACK[0], WORLD_SCROLL_BACK[1],
                                      name='ROGUE_WORLD_SCROLL')
                continue
            if scans < WORLD_SCANS:
                if press.reached():
                    press.reset()
                    scans += 1
                    logger.info('Scroll the world list right (%s/%s)'
                                % (scans, WORLD_SCANS))
                    self.device.swipe(WORLD_SCROLL[0], WORLD_SCROLL[1],
                                      name='ROGUE_WORLD_SCROLL')
                continue

            logger.warning('The world %s is not in the list' % world)
            return False

        logger.warning('Never got into the world %s' % world)
        return False

    def rogue_season_team_appear(self):
        """Whether the Season Chaos 配置隊伍 screen (with 扭曲適應) is up."""
        return (self.appear(TEAM_TITLE, offset=(20, 20), similarity=0.9)
                and self.appear(ROGUE_DISTORTION_LABEL, offset=(20, 20), similarity=0.88))

    def rogue_season_hub_appear(self):
        """Whether the Season Chaos hub (< 銀河系災害 / 關於不朽的假說) is on screen."""
        return (self.appear(ROGUE_SEASON_HUB_S6, offset=(20, 20), similarity=0.88)
                or self.appear(ROGUE_SEASON_HUB, offset=(20, 20), similarity=0.88))

    def rogue_season_diff_appear(self):
        """Whether the Season Chaos difficulty/observation screen (< 卡厄思 賽季資訊) is up."""
        return (self.appear(ROGUE_SEASON_REROLL, offset=(20, 20), similarity=0.88)
                or self.appear(ROGUE_SEASON_TITLE, offset=(20, 20), similarity=0.88))

    def rogue_handle_dream_notice(self, press):
        """Tick `一週內不再顯示` on the Dream Mode notice before confirming."""
        if self.appear(ROGUE_DREAM_NOTICE, offset=(20, 20), similarity=0.9):
            if press.reached():
                press.reset()
                if self.rogue_count(DREAM_HIDE_BOX, 'orange') < DREAM_HIDE_ORANGE_MIN:
                    logger.info('Check 一週內不再顯示 on the dream mode notice')
                    self.tap_point(*DREAM_HIDE_POINT, name='ROGUE_DREAM_HIDE')
                else:
                    logger.info('Close the dream mode notice')
                    self.device.click(ROGUE_DREAM_OK)  # alas-lint: allow - guarded by the appear() above
            return True
        return False

    def rogue_dream_state(self):
        """
        Read the 梦境模式 switch on the 「配置隊伍」 page.

        Returns:
            bool | None: True when on (purple page, knob right), False when off,
                None when the switch is not on screen (page still painting, or
                the mode is not unlocked yet).
        """
        offset = (200, 20) if self.rogue_season_team_appear() else (20, 20)
        if self.appear(ROGUE_DREAM_ON, offset=offset, similarity=0.9):
            return True
        if self.appear(ROGUE_DREAM_OFF, offset=offset, similarity=0.9):
            return False
        return None

    def rogue_dream_set(self, want, tries=DREAM_TRIES):
        """
        Turn 梦境模式 on or off and wait for the switch to show that state.

        Pages:
            in:  配置隊伍
            out: 配置隊伍

        Args:
            want (bool): True to enable, False to disable.
            tries (int): How many times to press the switch.

        Returns:
            bool: If the switch ends up in the wanted state.
        """
        press = Timer(2, count=2)

        for _ in self.loop(timeout=Timer(20, count=1)):
            self.device.stuck_record_clear()

            if self.rogue_handle_dream_notice(press):
                continue

            state = self.rogue_dream_state()
            if state is None:
                # 页面还在淡入，或者梦境模式还没解锁（没崩溃过时这页可能没有开关）。
                continue
            if state == want:
                logger.info('Dream mode is %s' % ('on' if want else 'off'))
                return True
            if not press.reached():
                continue

            press.reset()
            tries -= 1
            if tries <= 0:
                break
            logger.info('Turn dream mode %s' % ('on' if want else 'off'))
            point = SEASON_DREAM_POINT if self.rogue_season_team_appear() else DREAM_POINT
            self.tap_point(*point, name='ROGUE_DREAM')

        logger.warning('Dream mode is still %s, continue anyway'
                       % ('off' if want else 'on'))
        return False

    def rogue_distortion_state(self):
        """
        Read the 扭曲適應 switch on the Season Chaos 「配置隊伍」 page.

        Returns:
            bool | None: True when on, False when off, None when not on Season Chaos team page.
        """
        if not self.rogue_season_team_appear():
            return None
        roi = self.image_crop(DISTORTION_SWITCH_AREA).astype(int)
        r, g, b = roi[:, :, 0], roi[:, :, 1], roi[:, :, 2]
        orange = int(np.count_nonzero((r > 200) & (g > 140) & (b < 90)))
        return orange >= DISTORTION_ORANGE_MIN

    def rogue_distortion_set(self, want, tries=DISTORTION_TRIES):
        """
        Turn 扭曲適應 on or off on the Season Chaos 「配置隊伍」 page.

        Pages:
            in:  Season Chaos 配置隊伍
            out: Season Chaos 配置隊伍
        """
        press = Timer(2, count=2)
        for _ in self.loop(timeout=Timer(20, count=1)):
            self.device.stuck_record_clear()
            state = self.rogue_distortion_state()
            if state is None:
                continue
            if state == want:
                logger.info('Distortion adaptation is %s' % ('on' if want else 'off'))
                return True
            if not press.reached():
                continue
            press.reset()
            tries -= 1
            if tries <= 0:
                break
            logger.info('Turn distortion adaptation %s' % ('on' if want else 'off'))
            self.tap_point(*DISTORTION_POINT, name='ROGUE_DISTORTION')

        logger.warning('Distortion adaptation is still %s, continue anyway'
                       % ('off' if want else 'on'))
        return False

    def _season_locked_popup_appear(self):
        """Whether the Season Chaos `內容鎖定` overlay is currently displayed."""
        band = self.image_crop(SEASON_LOCKED_AREA)
        if not band.size:
            return False
        white = int(np.count_nonzero(band.min(axis=2) > 225))
        return float(white) / float(band.shape[0] * band.shape[1]) >= SEASON_LOCKED_WHITE

    def _season_glow_y(self):
        """Y center of the glowing pink selection ring on the Season difficulty list."""
        roi = self.image_crop(SEASON_WHEEL_AREA).astype(int)
        if not roi.size:
            return None
        r, b = roi[:, :, 0], roi[:, :, 2]
        glow = ((r > 200) & (b > 200)).sum(axis=1)
        ys = np.where(glow > 18)[0] + SEASON_WHEEL_AREA[1]
        return int(ys.mean()) if len(ys) >= 8 else None

    def _season_scroll_wheel(self, region):
        """
        Scroll the Season Chaos difficulty list to `'top'`, `'mid'`, or `'bot'`.

        Pages:
            in:  Season Chaos difficulty page
            out: Season Chaos difficulty page
        """
        drag_pair = SEASON_SCROLL_BOT if region == 'bot' else SEASON_SCROLL_TOP
        for _ in range(SEASON_SCROLL_TIMES):
            self.device.click_record_clear()
            self.device.drag(drag_pair[0], drag_pair[1],
                             point_random=(0, 0, 0, 0), hold_duration=0.2,
                             name='ROGUE_SEASON_DIFF_SCROLL')
            self.wait_until_still(SEASON_WHEEL_AREA, timeout=1.0, skip_first_screenshot=False)
        if region == 'mid':
            self.device.click_record_clear()
            self.device.drag(SEASON_SCROLL_MID[0], SEASON_SCROLL_MID[1],
                             point_random=(0, 0, 0, 0), hold_duration=0.3,
                             name='ROGUE_SEASON_DIFF_SCROLL')
            self.wait_until_still(SEASON_WHEEL_AREA, timeout=1.0, skip_first_screenshot=False)

    def _season_dismiss_locked(self):
        """
        Close the `內容鎖定` overlay by tapping its bottom prompt.

        Pages:
            in:  內容鎖定 overlay
            out: Season Chaos difficulty page
        """
        press = Timer(1.2, count=1)
        for _ in self.loop(timeout=Timer(6, count=3)):
            self.device.stuck_record_clear()
            if not self._season_locked_popup_appear():
                return True
            if press.reached():
                press.reset()
                self.tap_point(*SEASON_LOCKED_CLOSE, name='ROGUE_SEASON_LOCKED_CLOSE')
        return False

    def rogue_season_is_disaster(self):
        """Whether Season Chaos is configured for Disaster Mode (災害)."""
        raw = str(getattr(self.config, 'ChaoszeroRogue_RogueSeasonDifficulty', '') or '').strip()
        return raw in SEASON_DISASTER_VALUES

    def rogue_season_tab_state(self):
        """Read active top-left tab (`一般` vs `災害`) on Season Chaos difficulty page."""
        normal = float(self.image_crop(SEASON_TAB_NORMAL_AREA).mean())
        disaster = float(self.image_crop(SEASON_TAB_DISASTER_AREA).mean())
        if disaster >= SEASON_TAB_BRIGHT_MIN and disaster - normal >= SEASON_TAB_MARGIN:
            return 'disaster'
        if normal >= SEASON_TAB_BRIGHT_MIN and normal - disaster >= SEASON_TAB_MARGIN:
            return 'normal'
        return None

    def rogue_season_tab_set(self, want):
        """
        Switch Season Chaos top-left tab to `'normal'` (`一般`) or `'disaster'` (`災害`).

        Pages:
            in:  Season Chaos difficulty page
            out: Season Chaos difficulty page
        """
        cur = self.rogue_season_tab_state()
        if cur == want or (want == 'normal' and cur is None):
            return True
        logger.hr('Switch Season Chaos tab to %s' % want, level=2)
        press = Timer(1.2, count=1)
        tries = SEASON_TAB_TRIES
        point = SEASON_TAB_DISASTER_POINT if want == 'disaster' else SEASON_TAB_NORMAL_POINT
        tap_name = 'ROGUE_SEASON_TAB_DISASTER' if want == 'disaster' else 'ROGUE_SEASON_TAB_NORMAL'
        for _ in self.loop(timeout=Timer(15, count=3)):
            self.device.stuck_record_clear()
            if self._season_locked_popup_appear():
                self._season_dismiss_locked()
                raise RequestHumanTakeover('Season Chaos Disaster mode is not unlocked')
            if not self.rogue_season_diff_appear():
                continue
            cur = self.rogue_season_tab_state()
            if cur == want or (want == 'normal' and cur is None):
                logger.info('Season Chaos tab is %s' % want)
                return True
            if not press.reached():
                continue
            if tries <= 0:
                break
            press.reset()
            tries -= 1
            logger.info('Tap Season Chaos %s tab at %s' % (want, point))
            self.tap_point(point[0], point[1], name=tap_name)
        raise RequestHumanTakeover('Failed to switch Season Chaos tab to %s' % want)

    def rogue_season_difficulty_set(self, target):
        """
        Select tier `target` (1..11) or Disaster Mode (`災害`) on the Season Chaos difficulty page.

        Pages:
            in:  Season Chaos difficulty page
            out: Season Chaos difficulty page
        """
        if str(target or '').strip() in SEASON_DISASTER_VALUES:
            return self.rogue_season_tab_set('disaster')
        try:
            target = int(target)
        except (TypeError, ValueError):
            raise RequestHumanTakeover('Invalid Season Chaos difficulty: %r' % (target,))
        if not 1 <= target <= SEASON_DIFF_MAX:
            raise RequestHumanTakeover('Invalid Season Chaos difficulty: %s' % target)
        self.rogue_season_tab_set('normal')
        logger.hr('Set Season Chaos difficulty %s' % target, level=2)
        region = 'top' if target <= 5 else ('mid' if target == 6 else 'bot')
        self._season_scroll_wheel(region)

        target_y = SEASON_TIER_Y[target]
        press = Timer(1.2, count=1)
        tries = SEASON_DIFF_TRIES
        for _ in self.loop(timeout=Timer(15, count=3)):
            self.device.stuck_record_clear()
            if self._season_locked_popup_appear():
                self._season_dismiss_locked()
                raise RequestHumanTakeover('Season Chaos difficulty %s is not unlocked' % target)
            if not self.rogue_season_diff_appear():
                continue
            gy = self._season_glow_y()
            if gy is not None and abs(gy - target_y) <= SEASON_GLOW_TOLERANCE:
                logger.info('Season Chaos difficulty %s selected (y=%s)' % (target, gy))
                return True
            if not press.reached():
                continue
            if tries <= 0:
                break
            press.reset()
            tries -= 1
            logger.info('Tap Season Chaos difficulty %s at (%s, %s)' % (target, SEASON_WHEEL_X, target_y))
            self.tap_point(SEASON_WHEEL_X, target_y, name='ROGUE_SEASON_DIFF')

        raise RequestHumanTakeover('Failed to select Season Chaos difficulty %s' % target)

    def rogue_season_parse_target_pt(self):
        """Return configured Season Chaos save data cap target in pt, or 0 if disabled."""
        raw = str(getattr(self.config, 'ChaoszeroRogue_RogueSeasonSavePt', '') or '').strip()
        if not raw or raw in ('關閉', '关闭', '0', 'off', 'false', 'Disabled'):
            return 0
        match = re.search(r'(\d+)', raw)
        return int(match.group(1)) if match else 0

    def rogue_season_reroll_pt(self, target_pt, timeout=300, force_reroll=False):
        """
        Click `再次觀測` until `存檔資料儲存上限 >= target_pt`.

        Pages:
            in:  Season Chaos difficulty page
            out: Season Chaos difficulty page
        """
        if target_pt <= 0:
            return True
        logger.hr('Observe Season Chaos save data cap >= %spt' % target_pt, level=2)
        press = Timer(1.2, count=1)
        read_wait = Timer(10, count=3).start()
        miss_wait = Timer(8, count=3).start()
        last_pt = None
        confirm_pt = None
        last_card = None
        unchanged = 0
        self.dialog_hide_clicked = False

        for _ in self.loop(timeout=Timer(timeout, count=20)):
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            dialog = self.rogue_dialog_point()
            if dialog:
                if press.reached():
                    press.reset()
                    self.rogue_confirm_dialog(
                        dialog, name='ROGUE_SEASON_REROLL_OK',
                        label='Confirm Season Chaos reroll dialog')
                continue
            self.dialog_hide_clicked = False
            if not self.rogue_season_diff_appear():
                confirm_pt = None
                if miss_wait.reached():
                    return False
                continue
            miss_wait.reset()
            if force_reroll:
                if press.reached():
                    force_reroll = False
                    confirm_pt = None
                    press.reset()
                    logger.info('Force reroll Season Chaos after team page check failed')
                    self.tap_point(*SEASON_REROLL_POINT, name='ROGUE_SEASON_REROLL')
                continue
            pt = self.rogue_season_read_save_pt()
            if pt is None:
                confirm_pt = None
                if read_wait.reached():
                    self.rogue_dump_unknown()
                    raise RequestHumanTakeover('Cannot read Season Chaos save data cap')
                continue
            read_wait.reset()
            if pt != last_pt:
                last_pt = pt
                logger.info('Season Chaos save data cap: %spt (target >= %spt)' % (pt, target_pt))
            if pt >= target_pt:
                if confirm_pt == pt:
                    return True
                confirm_pt = pt
                continue
            confirm_pt = None
            if not press.reached():
                continue
            card_now = self.image_crop((885, 270, 1245, 540)).copy()
            if last_card is not None and int(np.count_nonzero(
                    np.abs(card_now.astype(int) - last_card.astype(int)).max(axis=2) > 35)) < 80:
                unchanged += 1
                if unchanged >= 6:
                    self.rogue_dump_unknown()
                    raise RequestHumanTakeover(
                        'Season Chaos reroll did not change card after 6 clicks')
            else:
                unchanged = 0
            last_card = card_now
            press.reset()
            logger.info('Reroll Season Chaos (%spt < %spt)' % (pt, target_pt))
            self.tap_point(*SEASON_REROLL_POINT, name='ROGUE_SEASON_REROLL')

        raise RequestHumanTakeover('Timed out waiting for Season Chaos >= %spt' % target_pt)

    def _rogue_verify_team_save_pt(self, is_season, state):
        """Second-stage save data cap check on `配置隊伍`.

        Returns True when the team-page cap meets `target_pt + (10 if dream else 0)`
        (or verification is disabled). Otherwise marks `pt_checked = False` and
        taps back to `season-diff` to reroll.
        """
        if not is_season or state['target_pt'] <= 0 or state.get('is_disaster'):
            return True
        if self.rogue_disaster_team_appear():
            return True
        dream_bonus = 10 if self.rogue_dream_state() else 0
        need_pt = state['target_pt'] + dream_bonus
        team_pt = self.rogue_season_read_team_save_pt()
        if team_pt is None:
            self.device.screenshot()
            team_pt = self.rogue_season_read_team_save_pt()
        if team_pt is None:
            logger.warning('Team page save data cap unreadable, skip second check')
            return True
        if team_pt >= need_pt:
            logger.info('Team page save data cap verified: %spt >= %spt (target %spt + dream %spt)'
                        % (team_pt, need_pt, state['target_pt'], dream_bonus))
            return True
        # Confirm once on a fresh frame so a single-frame OCR dip does not bounce back.
        self.device.screenshot()
        retry_pt = self.rogue_season_read_team_save_pt()
        if retry_pt is not None and retry_pt >= need_pt:
            logger.info('Team page save data cap verified: %spt >= %spt (target %spt + dream %spt)'
                        % (retry_pt, need_pt, state['target_pt'], dream_bonus))
            return True
        if retry_pt is not None:
            team_pt = retry_pt
        state['team_pt_fails'] = state.get('team_pt_fails', 0) + 1
        logger.warning('Team page save data cap %spt < %spt (target %spt + dream %spt), back to reroll (%s/%s)'
                       % (team_pt, need_pt, state['target_pt'], dream_bonus,
                          state['team_pt_fails'], SEASON_TEAM_PT_RETRIES))
        if state['team_pt_fails'] >= SEASON_TEAM_PT_RETRIES:
            self.rogue_dump_unknown()
            raise RequestHumanTakeover(
                'Season Chaos team save data cap %spt < %spt after %s retries'
                % (team_pt, need_pt, SEASON_TEAM_PT_RETRIES))
        state['pt_checked'] = False
        state['force_reroll'] = True
        self.tap_point(*WORLD_BACK_POINT, name='ROGUE_WORLD_BACK')
        return False

    def _rogue_apply_team_settings(self, is_season):
        """Apply Dream Mode and (for Season Chaos) Distortion Adaptation on 配置隊伍."""
        if is_season and self.rogue_disaster_team_appear():
            logger.info('Disaster mode team page: Dream Mode locked on and no Distortion Adaptation')
            return
        mode = self.config.ChaoszeroRogue_RogueDreamMode
        if mode == '開啟':
            self.rogue_dream_set(True)
        elif mode == '關閉':
            self.rogue_dream_set(False)
        if is_season and self.rogue_season_team_appear():
            want = bool(getattr(self.config, 'ChaoszeroRogue_RogueDistortionAdapt', True))
            self.rogue_distortion_set(want)

    def _rogue_detect_entry_page(self):
        """Identify the current page on the Rogue / Season Chaos entry chain."""
        if self.rogue_team_appear():
            return 'team'
        if self.ui_page_appear(page_main):
            return 'lobby'
        if self.rogue_season_hub_appear():
            return 'season-hub'
        if self.rogue_season_diff_appear():
            return 'season-diff'
        if self.appear(ROGUE_MODE_ENTRY, offset=(20, 20), similarity=0.92):
            return 'mode'
        if self.appear(ROGUE_WORLD_LIST, offset=(20, 20), similarity=0.92):
            return 'world-list'
        if self.appear(ROGUE_WORLD_ENTER, offset=(10, 10), similarity=0.92):
            return 'world'
        return None

    def _rogue_act_entry_season(self, page, state):
        """Handle one recognised entry page when RogueWorld is Season Chaos."""
        if page == 'lobby':
            self.tap_point(*LOBBY_SEASON, name='ROGUE_SEASON_MENU')
        elif page == 'season-hub':
            point = (SEASON_HUB_S6_CHAOS
                     if self.appear(ROGUE_SEASON_HUB_S6, offset=(20, 20), similarity=0.88)
                     else SEASON_HUB_CHAOS)
            self.tap_point(*point, name='ROGUE_SEASON_CHAOS')
        elif page == 'season-diff':
            if state.get('is_disaster'):
                if not state['diff_checked'] or self.rogue_season_tab_state() != 'disaster':
                    self.rogue_season_tab_set('disaster')
                    state['diff_checked'] = True
            else:
                if not state['diff_checked']:
                    diff = getattr(self.config, 'ChaoszeroRogue_RogueSeasonDifficulty', 9)
                    self.rogue_season_difficulty_set(diff)
                    state['diff_checked'] = True
                if not state['pt_checked']:
                    self.rogue_season_reroll_pt(
                        state['target_pt'], force_reroll=state.pop('force_reroll', False))
                    state['pt_checked'] = True
            self.tap_point(*SEASON_DIFF_ENTER, name='ROGUE_SEASON_ENTER')
        elif page in ('team', 'mode', 'world-list', 'world'):
            logger.info('Back from the %s page to enter 賽季卡厄思' % page)
            self.tap_point(*WORLD_BACK_POINT, name='ROGUE_WORLD_BACK')

    def _rogue_act_entry_normal(self, page, world, state):
        """Handle one recognised entry page for standard Chaos worlds."""
        if page == 'lobby':
            self.tap_point(*LOBBY_ROGUE, name='ROGUE_MENU')
        elif page == 'mode':
            self.tap_point(*MODE_CARD, name='ROGUE_MODE')
        elif page == 'world-list':
            if state['world_checked']:
                self.tap_point(*WORLD_CARD, name='ROGUE_WORLD')
            elif self.rogue_world_select(world):
                state['world_checked'] = True
        elif page == 'world' and (state['world_checked'] or not state['reselect_world']):
            self.device.click(ROGUE_WORLD_ENTER)  # alas-lint: allow - guarded by the appear() that chose this branch
        elif page in ('team', 'world', 'season-hub', 'season-diff'):
            logger.info('Back from the %s page to pick %s' % (page, world))
            self.tap_point(*WORLD_BACK_POINT, name='ROGUE_WORLD_BACK')

    def rogue_enter_team(self, timeout=180, reselect_world=True):
        """
        Walk from the lobby to the 「配置隊伍」 page of 卡厄思顯現 or 賽季卡厄思 and stop there.

        Pages:
            in:  lobby / 卡厄思 / 銀河系災害 / 賽季資訊 / 配置隊伍
            out: 配置隊伍
        """
        world = self.config.ChaoszeroRogue_RogueWorld
        is_season = world in SEASON_WORLDS
        is_disaster = is_season and self.rogue_season_is_disaster()
        logger.hr('Walk to %s team' % (
            '賽季卡厄思（災害）' if is_disaster else ('賽季卡厄思' if is_season else '卡厄思顯現')
        ), level=2)

        last = None
        press = Timer(2, count=2)
        idle = Timer(5, count=2)
        target_pt = 0 if is_disaster else (self.rogue_season_parse_target_pt() if is_season else 0)
        state = {
            'reselect_world': reselect_world,
            'is_disaster': is_disaster,
            'world_checked': world not in WORLD_LABELS,
            'diff_checked': not reselect_world,
            'pt_checked': target_pt <= 0,
            'target_pt': target_pt,
            'team_pt_fails': 0,
            'force_reroll': False,
        }
        wakes = 0

        for _ in self.loop(timeout=Timer(timeout, count=1)):
            self.device.stuck_record_clear()
            if self.ui_additional():
                continue
            if self.rogue_handle_dream_notice(press):
                continue
            if self.rogue_resume_appear():
                if press.reached():
                    press.reset()
                    logger.info('Client reconnected, continue the run')
                    self.tap_point(RESUME_CONTINUE_POINT[0], RESUME_CONTINUE_POINT[1],
                                   name='ROGUE_RESUME')
                continue

            page = self._rogue_detect_entry_page()
            if page == 'team':
                if is_disaster:
                    ready = self.rogue_disaster_team_appear()
                elif is_season:
                    ready = (self.rogue_season_team_appear() and state['diff_checked'] and state['pt_checked'])
                else:
                    ready = (not self.rogue_season_team_appear() and not self.rogue_disaster_team_appear()
                             and (state['world_checked'] or not reselect_world))
                if ready:
                    logger.info('Team page is up')
                    self._rogue_apply_team_settings(is_season)
                    if self._rogue_verify_team_save_pt(is_season, state):
                        return True
                    last = None
                    press.reset()
                    continue

            if page != last:
                last = page
                press.reset()
                idle.reset()
                if page:
                    logger.info('Entry page: %s' % page)
            if page is None:
                if idle.reached():
                    idle.reset()
                    wakes += 1
                    if wakes > WAKE_TRIES:
                        logger.warning('The screen is not on the entry chain, stop walking')
                        return False
                    logger.info('No page recognized, wake the screen')
                    self.tap_point(*CHAOSZERO_WAKE, name='ROGUE_WAKE')
                continue
            if not press.reached():
                continue
            press.reset()

            if is_season:
                self._rogue_act_entry_season(page, state)
            else:
                self._rogue_act_entry_normal(page, world, state)

        logger.warning('Never got to the team page, the entry chain moved')
        return False

    def rogue_enter(self, reselect_world=True):
        """
        Walk from the lobby into a run.

        Pages:
            in:  配置隊伍（`rogue_enter_team()` 走到这里）
            out: 局内（命运剧情 / 事件 / 地图）

        Args:
            reselect_world (bool): Passed to `rogue_enter_team()`.

        Returns:
            bool: If the run started.
        """
        if not self.rogue_enter_team(reselect_world=reselect_world):
            return False

        logger.info('Enter the run')
        last = None
        press = Timer(2, count=2)
        idle = Timer(5, count=2)
        wakes = 0

        for _ in self.loop(timeout=180):
            self.device.stuck_record_clear()

            # 梦境模式开着时，点 `進入` 会先弹一整页说明（四项效果 + 紫色 `確認`）。
            # 不认它就会被后面的判据当成局内页面（2026-11-14 14:04 实拍）。
            if self.rogue_handle_dream_notice(press):
                continue

            page = None
            if self.appear(DIALOG_ENTER, offset=(20, 20), similarity=0.92):
                page = 'dialog'
            elif self.rogue_team_appear():
                page = 'team'

            if page is None and not self.rogue_outside_appear() and (
                    self.rogue_primary_point() or self.rogue_story_appear()
                    or self.rogue_choice_appear() or self.rogue_battle_appear()
                    or self.rogue_herald_appear() or self.rogue_option_points()
                    or self.rogue_equip_appear() or self.rogue_rest_appear()
                    or self.rogue_copy_appear()
                    or self.rogue_remove_appear()
                    or self.rogue_season_popup_appear()
                    or self.rogue_guide_appear()
                    or self.rogue_cooking_appear()
                    or self.rogue_map_appear()):
                logger.info('Run started')
                return True

            if page != last:
                last = page
                press.reset()
                idle.reset()
                if page:
                    logger.info('Entry page: %s' % page)
            if page is None:
                if idle.reached():
                    idle.reset()
                    wakes += 1
                    if wakes > WAKE_TRIES:
                        logger.warning('The screen is not on the entry chain, stop entering')
                        return False
                    logger.info('No page recognized, wake the screen')
                    self.tap_point(*CHAOSZERO_WAKE, name='ROGUE_WAKE')
                continue
            if not press.reached():
                continue
            press.reset()

            if page == 'team':
                self.tap_point(*TEAM_ENTER_POINT, name='ROGUE_TEAM_ENTER')
            else:
                self.device.click(DIALOG_ENTER)  # alas-lint: allow - guarded by the appear() that chose this branch

        logger.warning('Never got into a run, the entry chain moved')
        return False
