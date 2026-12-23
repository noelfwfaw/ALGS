from datetime import datetime, timedelta
import re

from module.base.timer import Timer
from module.config.server import to_package
from module.exception import GameStuckError, RequestHumanTakeover
from module.logger import logger
from module.lostsword.assets import (BOOT_DOWNLOAD_DIALOG, BOOT_MAINTENANCE,
                                     BOOT_PRESTO_CONFIRM, BOOT_PRESTO_ERROR,
                                     BOOT_UPDATE_NOTICE,
                                     BOSS_VICTORY, DUNGEON_BTN_BACK,
                                     DUNGEON_CLEAR, LOGIN_CHECK, MAIN_DEFEAT,
                                     REWARD_POPUP_TITLE, SUMMON_SKIP)
from module.lostsword.battle_nav import BattleNav
from module.lostsword.event_pass import EventPassPopup
from module.lostsword.lobby_hide import LobbyHide
from module.lostsword.offer import OfferPopup
from module.lostsword.page import *  # noqa: F401,F403 - the pages, re-exported for the tasks
from module.lostsword.page import BOSS_RESULT_TAP, MAIN_DEFEAT_BACK
from module.lostsword.schedule import next_week_reset
from module.lostsword.sign_in import SignIn
from module.ui.ui import UI

# A cold start is one to two minutes of loading screen followed by 「正在登录平台」,
# and not one button is pressed during any of it. Once `handle_app_boot()` has told
# `Device` that the silence is expected, this timer is what decides the game has had
# enough: five minutes is three times the loading time, and short enough that a
# maintenance window (the client sits on its notice for hours) is reported quickly.
BOOT_TIMEOUT = 300
LOSTSWORD_STORE_TIMEOUT = 1800
LOSTSWORD_DOWNLOAD_TIMEOUT = 7200
LOSTSWORD_DOWNLOAD_DIALOG_TIMEOUT = 60
PLAY_STORE = 'com.android.vending'
PLAY_UPDATE = ('//*[@text="更新" or @text="Update"]/ancestor-or-self::*'
               '[@package="com.android.vending" and @clickable="true"][1][@enabled="true"]')


class LostswordUI(BattleNav, LobbyHide, EventPassPopup, OfferPopup, SignIn, UI):
    page_main = page_main

    # Own pages, in the order they are declared above. The registry is shared
    # with every other game, and their check points only exist in their own
    # asset namespace.
    # `page_star` has to come before `page_copy_stage`: both check points are a
    # cream plate with a label on it, and the star panel's 挑战 plate is similar
    # enough that `COPY_BTN_SELECT` matched the whole panel (measured 2026-11-17:
    # `ui_get_current_page()` said page_copy_stage on the star panel, and
    # `ui_goto(page_star)` then walked 副本 -> 战斗 -> 星辰 button by button until
    # `GameTooManyClickError`). The 冒险区域 title is the specific one.
    pages = (page_maze_start,
             page_treasure_quick, page_boss_dialog, page_boss_ticket,
             page_mail, page_treasure, page_task, page_shop_dialog, page_shop,
             page_dungeon_dialog, page_dungeon,
             page_lostsword_world_boss_sortie, page_lostsword_world_boss,
             page_avalon_sortie, page_avalon_status, page_avalon,
             page_star, page_copy_stage,
             page_boss,
             page_arena_season,
             page_arena_preview, page_arena,
             page_event_start, page_event_stage, page_event,
             page_maze, page_talk, page_affection, page_character_detail,
             page_character,
             page_battle, page_guild_donate, page_guild,
             page_slime_bet_confirm, page_slime_bet, page_slime_result,
             page_slime_exit_confirm, page_slime_race,
             page_lostsword_roulette, page_lostsword_activity,
             page_village_menu, page_friend, page_menu,
             page_pass, page_round,
             page_summon_confirm, page_summon_result, page_summon,
             page_village, page_main)

    # 连续多少帧看不到才算"真的消失"：淡出动画期间元素已经不再匹配，但还在吃点击。
    SETTLE_FRAMES = 3

    # On the squad dungeon CLEAR page, 「返回」 can shift left (for example when
    # a second button is present) beyond the ±3px x-window of `offset=30`.
    DUNGEON_BACK_OFFSET = (-400, -60, 50, 45)

    def click_dungeon_back(self, reason=None):
        """
        Click 「返回」 on a CLEAR page only when the button actually matches.

        `Button.match()` mutates `_button_offset` even when matching fails, so
        clear the offset afterwards on both hit and miss to prevent leaving a
        stale click box for `ui_additional()` or `event.py`.

        Args:
            reason (str | None): Optional info log message when clicked.

        Returns:
            bool: If DUNGEON_BTN_BACK was found and clicked.
        """
        if self.appear(DUNGEON_BTN_BACK, offset=self.DUNGEON_BACK_OFFSET):
            if reason:
                logger.info(reason)
            self.device.click(DUNGEON_BTN_BACK)
            DUNGEON_BTN_BACK.clear_offset()
            return True
        DUNGEON_BTN_BACK.clear_offset()
        return False

    def tap_point(self, x, y):
        """
        Press a point of this game with an adb tap.

        `device.click()` sends a minitouch press that this game ignores on some
        screens - measured on the copy sweep panel, the round table upgrade and
        the maze map: the same coordinates through `adb shell input tap` work
        every time, the minitouch one does nothing. So a press that has to land
        goes through adb, and the caller still waits for the result on screen;
        the tap only replaces the input channel, not the verification.

        Args:
            x (int): Pixel x.
            y (int): Pixel y.
        """
        self.device.adb_shell(['input', 'tap', str(int(x)), str(int(y))])  # alas-lint: allow

    def tap_asset(self, button):
        """
        Press the centre of an asset with an adb tap.

        Args:
            button (Button): Target.
        """
        x1, y1, x2, y2 = button.button
        self.tap_point((x1 + x2) // 2, (y1 + y2) // 2)

    def app_start(self):
        """
        Launch the game and walk through the boot screens until page_main.

        A running game must not be launched again: `am start` only brings it to
        front, so the boot loop below would wait for a title screen that never
        appears. If it runs but is not on any known page, it is stopped first so
        a cold boot is guaranteed.

        Daily task rewards are *not* claimed here, see `handle_session_claim()`.

        Pages:
            in: any
            out: page_main
        """
        if self.device.app_is_running():
            self.device.screenshot()
            self.handle_maintenance()
            if (self.appear(BOOT_UPDATE_NOTICE, offset=(20, 20))
                    or self.appear(BOOT_DOWNLOAD_DIALOG, offset=(20, 20))):
                self.handle_app_boot()
                return
            if self.ui_any_page_appear():
                logger.info('Game is running, walk to page_main')
                self.ui_goto_main()
                return
            logger.info('Game is running on an unknown page, restart it')
            self.device.app_stop()

        self.device.app_start()
        self.handle_app_boot(skip_first_screenshot=False)

    def _client_version(self):
        package = to_package('lostsword')
        result = self.device.adb_shell(['pm', 'list', 'packages', '--show-versioncode', package])
        match = re.search(r'^package:' + re.escape(package) + r' versionCode:(\d+)$', result, re.M)
        return int(match[1]) if match else None

    def _update_client(self, version):
        """Wait for the Play listing, then for Android to report a newer installed package."""
        package = to_package('lostsword')
        launch = Timer(90).start()
        install = Timer(LOSTSWORD_STORE_TIMEOUT)
        report = Timer(60).start()
        poll = Timer(2)
        while True:
            poll.wait()
            poll.reset()
            self.device.stuck_record_clear()
            current = self._client_version()
            if current and current > version:
                logger.info(f'失落之剑 安装完成 {version} -> {current}，重新启动')
                self.device.app_start()
                launch.reset()
                retry = Timer(10).start()
                while not launch.reached():
                    self.device.stuck_record_clear()
                    foreground = self.device.app_current()
                    if foreground == package:
                        return
                    if foreground == PLAY_STORE and retry.started() and retry.reached():
                        logger.info('Google Play 仍在前台，再次打开失落之剑')
                        self.device.app_start()
                        retry.clear()
                    self.device.sleep(1)
                raise GameStuckError('失落之剑 更新后未回到游戏')
            if install.started():
                if install.reached():
                    raise GameStuckError('失落之剑 Google Play 安装超时')
                if report.reached_and_reset():
                    logger.info(f'等待 Google Play 安装失落之剑，已等待 {int(install.current_time())} 秒')
                continue
            if launch.reached():
                raise RequestHumanTakeover('请检查 Google Play 是否已登录并显示失落之剑更新按钮')
            if self.device.app_current() != PLAY_STORE:
                continue
            tree = self.device.dump_hierarchy()
            if not (tree.xpath('//*[starts-with(@text,"Wemade Connect")]') and tree.xpath(
                    '//*[starts-with(@text,"Lost Sword") or starts-with(@text,"失落之剑")'
                    ' or starts-with(@text,"失落之劍")]')):
                continue
            update = self.device.xpath_to_button(PLAY_UPDATE)
            if update and self.device.app_current() == PLAY_STORE:
                logger.info('Google Play 更新失落之剑')
                self.tap_asset(update)
            elif not tree.xpath('//*[@text="取消" or @text="Cancel"]'):
                continue
            install.start()

    def handle_maintenance(self):
        if self.appear(BOOT_MAINTENANCE, offset=(15, 30)):
            self._delay_for_maintenance()

    def _delay_for_maintenance(self):
        target = datetime.now() + timedelta(minutes=30)
        with self.config.multi_set():
            for name, task in self.config.data.items():
                if not name.startswith('Lostsword'):
                    continue
                schedule = task.get('Scheduler', {})
                if not schedule.get('Enable'):
                    continue
                current = schedule.get('NextRun')
                if isinstance(current, str):
                    try:
                        current = datetime.fromisoformat(current)
                    except ValueError:
                        current = None
                if not current or current < target:
                    self.config.task_delay(task=name, target=target)
        self.config.task_stop('失落之剑维护中，30 分钟后重试，继续其他游戏')

    def handle_app_boot(self, skip_first_screenshot=True):
        """
        Walk through the boot screens.

        A cold start shows a black screen while the client loads (96~110 seconds
        measured, with the loading percentage at the bottom), then the title
        screen: a rotating key visual with "点击屏幕开始游戏。" in the middle and
        the "全球" server selector in the bottom left. The title screen only
        leaves on a tap, anywhere on screen.

        `LOGIN_CHECK` is that server selector: its area is the text in the
        bottom left, its button is the middle of the screen, so a single asset
        both identifies the title screen and taps through it. The text is UI, it
        stays while the key visual behind it rotates, which is why it matches
        0.95 on every title screen frame and 0.15~0.40 everywhere else.

        Behind the tap comes the daily sign-in on the first launch of a game
        day: the login rewards play themselves, then the activity centre's
        sign-in page is put in front of the lobby and stays there, see
        `handle_sign_in()`.

        The emulator's own speed-up feature is the user's business, this loop
        just waits as long as the client needs.

        Pages:
            in: any
            out: page_main

        Returns:
            bool: True if page_main is reached.

        Raises:
            GameStuckError: If the game does not reach page_main in time.
        """
        logger.hr('App boot', level=2)
        timeout = Timer(BOOT_TIMEOUT, count=3).start()
        presto_confirmed = Timer(5, count=3)
        download = Timer(LOSTSWORD_DOWNLOAD_TIMEOUT)
        download_dialog = Timer(LOSTSWORD_DOWNLOAD_DIALOG_TIMEOUT, count=3)
        download_tap = Timer(5)
        download_report = Timer(60)
        updated = False

        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
                if not self.device.has_cached_image:
                    self.device.screenshot()
            else:
                self.device.screenshot()

            # The client spends its first two minutes on the loading screen and
            # then a while on 「正在登录平台」, with nothing to press in between.
            # `Device` reads "nothing clicked for 60 seconds" as a hang and only
            # `LOGIN_CHECK` of this loop is on its short list of exceptions, so
            # a cold start that took its time died at 180 seconds on its own
            # watchdog - the screen still said 33.33% (1/3) of the login. The
            # wait is legitimate, say so (hard rule 13); `BOOT_TIMEOUT` below is
            # what actually decides when the game has had enough.
            self.device.stuck_record_clear()

            self.handle_maintenance()
            if self.appear(BOOT_UPDATE_NOTICE, offset=(20, 20)):
                if updated:
                    raise RequestHumanTakeover('Google Play 更新后仍提示版本过旧，请检查商店版本')
                version = self._client_version()
                if not version or self.device.app_current() != to_package('lostsword'):
                    raise RequestHumanTakeover('无法核实失落之剑客户端版本或前台应用')
                logger.info('Client update notice, open Google Play')
                self.tap_asset(BOOT_UPDATE_NOTICE)
                self._update_client(version)
                updated = True
                download.clear()
                download_dialog.clear()
                timeout.reset()
                continue

            if self.appear(BOOT_DOWNLOAD_DIALOG, offset=(20, 20)):
                if download_dialog.started() and download_dialog.reached():
                    raise GameStuckError('Resource download dialog did not close during Lostsword boot')
                if not download_dialog.started():
                    download_dialog.start()
                if download_tap.reached():
                    logger.info('Resource download dialog, press 确认')
                    self.tap_asset(BOOT_DOWNLOAD_DIALOG)
                    download_tap.reset()
                    if not download.started():
                        download.start()
                        download_report.reset()
                continue
            download_dialog.clear()

            if self.appear(BOOT_PRESTO_ERROR, offset=(8, 8)):
                if download.started():
                    download.clear()
                    timeout.reset()
                if timeout.reached() or (presto_confirmed.started() and presto_confirmed.reached()):
                    raise GameStuckError('PRESTO_INITIALIZE_FAILED during Lostsword boot')
                if not presto_confirmed.started() and self.appear(BOOT_PRESTO_CONFIRM, offset=(8, 8)):
                    logger.info('Dismiss PRESTO_INITIALIZE_FAILED during boot')
                    self.tap_asset(BOOT_PRESTO_CONFIRM)
                    presto_confirmed.start()
                continue

            # End
            if self.ui_page_appear(page_main):
                logger.info('Game is at page_main')
                return True

            if self.appear_then_click(LOGIN_CHECK, offset=(20, 20), interval=3):
                logger.info('Title screen, tap to start')
                if download.started():
                    download.clear()
                    timeout.reset()
                continue

            # 点掉标题屏以后，第一天会先播登录奖励、再把签到面板顶上来，
            # 那个面板挡住大厅，不留这一支就只能等着超时。
            if self.handle_sign_in():
                if download.started():
                    download.clear()
                    timeout.reset()
                continue

            # 礼包卡也是"盖住大厅"的一种，它按自己的节奏弹，冷启动撞上就
            # 一样进不了大厅。启动循环不经过 `ui_additional()`，得单独挂一次。
            if self.handle_offer_popup():
                if download.started():
                    download.clear()
                    timeout.reset()
                continue

            # 活动期的签到通行证弹窗（万圣节那版）同上。它关掉后会先弹
            # 「已获得道具」再把带勾的面板弹回来，所以下面还要有一支
            # reward popup，舞步才能一圈圈走完。
            if self.handle_event_pass():
                if download.started():
                    download.clear()
                    timeout.reset()
                continue

            # 「已获得道具」是所有领奖的公共弹窗（登录奖励、通行证 ✕、
            # 各任务的领取都弹它），点一下就过。boot 循环里原本没有它 ——
            # 没有任务会在 boot 中途领奖，直到通行证的 ✕ 打破了这个假设。
            if self.appear(REWARD_POPUP_TITLE, offset=30, interval=2):
                logger.info('Reward popup during boot, dismiss it')
                if download.started():
                    download.clear()
                    timeout.reset()
                self.device.click(REWARD_POPUP_CLOSE)
                continue

            # 影院模式（V1.610.1 闲置/登录完就藏 UI）：冷启动落到它上面就是
            # 300 秒白等，点画面 → 眼睛 → UI 回来。
            if self.handle_lobby_hide():
                if download.started():
                    download.clear()
                    timeout.reset()
                continue

            if download.started():
                if download.reached():
                    logger.warning('Wait resource download timeout')
                    raise GameStuckError('失落之剑 资源下载超时')
                if download_report.reached_and_reset():
                    logger.info(f'失落之剑 资源下载中，已等待 {int(download.current_time())} 秒')
                continue

            if timeout.reached():
                logger.warning('Wait game boot timeout')
                raise GameStuckError('Game did not reach page_main after launch')

    def handle_session_claim(self):
        """
        Claim the daily task rewards and the battle pass once per session.

        Called by the scheduler when the queue runs dry, i.e. after every queued
        task has been run, and never at launch: the rewards are worth nothing
        compared to the tasks the user queued, so they go last, both here and in
        the priority list.

        The task is scheduled last on purpose, but a task that waits for its own
        turn never runs when the queue is closed before it (last task of the
        day, manual stop, crash restart). This hook closes that gap: whatever
        brought the game up, the rewards are taken at the end of the session.

        This is gated by `LostswordTask.Claim`, not by `Scheduler.Enable`: the
        point of bundling is that it happens even when the task itself is not
        in the queue. `Scheduler.Enable` only decides whether the task also gets
        a slot of its own.

        A failure here must not fail the task that launched the game, so it is
        logged and swallowed: the panel is entered from the lobby next time.

        Returns:
            bool: If the claim ran without an exception.
        """
        from module.config.deep import deep_get

        # Read from the raw config: the scheduler calls this hook outside of any
        # task, so the bound config belongs to whatever ran last and neither
        # `LostswordTask` nor its arguments exist on it.
        if not deep_get(self.config.data, 'LostswordTask.LostswordTask.Claim', default=True):
            return True

        from module.lostsword.battle_pass import LostswordBattlePass
        from module.lostsword.task import LostswordTask

        # 与 HazeworldUI.handle_session_claim() 一致：排期已启用 LostswordTask /
        # LostswordPass 时，本轮队列已自带专属槽位，收尾不再重复进入这两个面板
        # （避免刚跑完 1s 原样重跑并刷 5 条超时警告）。
        ok = True
        if deep_get(self.config.data, 'LostswordTask.Scheduler.Enable', default=False):
            logger.info('LostswordTask is scheduled, session claim skips daily tasks')
        else:
            try:
                LostswordTask(config=self.config, device=self.device).task_claim()
            except Exception as e:
                logger.warning(f'Daily task claim failed, ignored: {e}')
                ok = False

        if deep_get(self.config.data, 'LostswordPass.Scheduler.Enable', default=False):
            logger.info('LostswordPass is scheduled, session claim skips the battle pass')
        else:
            try:
                LostswordBattlePass(config=self.config, device=self.device).pass_claim()
            except Exception as e:
                logger.warning(f'Battle pass claim failed, ignored: {e}')
                ok = False

        return ok

    def ui_additional(self):
        """
        Handle overlays that are not worth a page of their own.

        The reward popup is a full screen "tap to continue": it has no close
        button and no title of its own, it just covers everything. Tapping it is
        the only way out, and the tap has to land on the blank part below.

        The victory page of the boss raid is the same kind of screen ("胜利。请
        点击屏幕。"): a run that was interrupted there would otherwise leave the
        game on a page nothing knows.

        The defeat page of the main story ("DEFEAT BRITANNIA") is the same
        story: its 「返回」 is the only way out and it leads straight to the
        lobby through a loading screen, so any walk home that meets it must
        press that key instead of reporting an unknown page.

        A summon cutscene is handled here as well, for the same reason: no page
        matches while it plays, and the Skip key in its corner is the only way
        out. The summon task skips its own cutscenes, so this only fires when a
        run died in one and a later task has to walk home through it.

        The limited-time offer card is the same story once more, and it is why
        this hook matters: it appears on its own schedule while the game sits on
        the lobby, covers the whole screen with a blurred copy of it, and every
        task met it the same way - no page matched, `ui_goto` gave up with
        `GamePageUnknownError`. Checked first because it is the only one of
        these that is *fully* opaque; the others are small panels.

        Returns:
            bool: If handled.
        """
        self.handle_maintenance()
        if self.handle_offer_popup():
            return True

        # 活动期的签到通行证弹窗跑到一半撞上同款处理。
        if self.handle_event_pass():
            return True

        if self.appear(SUMMON_SKIP, offset=30, interval=2):
            logger.info('Summon cutscene, skip it')
            self.tap_asset(SUMMON_SKIP)
            return True

        if self.appear(MAIN_DEFEAT, offset=30, interval=2):
            logger.info('Defeat page, press 返回')
            self.device.click(MAIN_DEFEAT_BACK)
            return True

        if self.appear(REWARD_POPUP_TITLE, offset=30):
            logger.info('Reward popup, dismiss it')
            self.handle_reward_popup()
            return True

        # Throttled: these two pages are met in the middle of a battle that has
        # just ended, and every frame they keep matching is one more press on
        # the same spot. The click record holds the last 15 presses with no
        # notion of time, and 12 of them on one button is a GameTooManyClickError
        # - which is exactly how the star cycle task died (2026-10-28).
        if self.appear(BOSS_VICTORY, offset=30, interval=2):
            logger.info('Battle result page, tap through it')
            self.device.click(BOSS_RESULT_TAP)
            return True

        if self.appear(DUNGEON_CLEAR, offset=30, interval=2):
            if self.click_dungeon_back(reason='Squad dungeon clear page, leave it'):
                return True

        # The two dialogs of the boss raid cover the middle of the page only, so
        # the page underneath keeps matching and `ui_goto` believes it already
        # arrived. They are closed here so that any walk through this page can
        # still get rid of them.
        if self.appear_then_click(BOSS_TICKET_CLOSE, offset=30, interval=2):
            logger.info('Paid sweep dialog, close it')
            return True
        if self.appear_then_click(BOSS_DIALOG_CLOSE, offset=30, interval=2):
            logger.info('Sweep confirm dialog, close it')
            return True

        # 影院模式放在最后：它是"什么页面都不是"时的最后猜一手，判据里
        # 自带 page_main 不在场的拦截，正常大厅永远轮不到它。
        if self.handle_lobby_hide():
            return True

        return False

    # ------------------------------------------------------------------
    # shared state waits
    # ------------------------------------------------------------------

    def wait_overlay(self, button, timeout=5):
        """
        Wait until an overlay is on screen.

        Args:
            button (Button): Check point of the overlay.
            timeout (int, float): Seconds.

        Returns:
            bool: If appeared.
        """
        return self.wait_until_appear(button, offset=30, timeout=timeout)

    def wait_overlay_settle(self, button, frames=None, timeout=8):
        """
        Wait until an overlay is fully drawn, not just matching.

        `wait_overlay()` returns on the first frame the check point matches,
        which is the first frame of the fade-in: the panel is still sliding in
        and eats clicks for a moment after that. The 「免费」 button of the shop
        dialog lost exactly one press that way (measured 2026-10-27: pressed
        0.2 s after the title matched, no reward popup, the daily gift stayed
        unclaimed until the next day). Requiring the match to hold for a few
        frames is the cheapest way to know the animation is over.

        Args:
            button (Button): Check point of the overlay.
            frames (int): Consecutive frames with a match needed.
            timeout (int, float): Seconds.

        Returns:
            bool: If the overlay settled.
        """
        return self.wait_until_appear(
            button, offset=30, timeout=timeout, settle=frames or self.SETTLE_FRAMES)

    def wait_overlay_gone(self, button, frames=None, timeout=8):
        """
        Wait until an overlay is really gone, not just no longer matching.

        Elements stop matching on the first frame of their fade-out but still eat
        clicks until the animation ends, so the absence has to hold for a few
        frames before the caller may click underneath.

        Args:
            button (Button): Check point of the overlay.
            frames (int): Consecutive frames without a match needed.
            timeout (int, float): Seconds.

        Returns:
            bool: If it left.
        """
        return self.wait_until_disappear(
            button, offset=30, timeout=timeout, settle=frames or self.SETTLE_FRAMES)

    def handle_reward_popup(self, timeout=8, button=None):
        """
        Dismiss the "已获得道具。" reward popup and wait until it is gone.

        The popup is dismissed by tapping a blank spot, and that spot belongs to
        whatever is underneath, so the tap has to be repeated until the popup
        really leaves: one press is regularly swallowed while the panel is still
        fading in.

        Pages:
            in: any
            out: any

        Args:
            timeout (int, float): Seconds.
            button (Button): Where to tap. Defaults to the blank strip below the
                golden band; pages that have a clickable button there pass their
                own safe point.

        Returns:
            bool: If the popup left.
        """
        button = button or REWARD_POPUP_CLOSE
        timeout = Timer(timeout).start()
        for _ in self.loop():
            # Click - throttled by the interval, so a popup that ignores the tap
            # does not turn into a click record overflow.
            if self.appear(REWARD_POPUP_TITLE, offset=30, interval=2):
                self.device.click(button)
                continue

            # End - matched again without the interval: the interval returns
            # False while cooling down, and reading that as "gone" would leave
            # the loop with the popup still on screen.
            if not self.appear(REWARD_POPUP_TITLE, offset=30):  # alas-lint: allow - a "is gone" test
                gone = self.wait_until_disappear(
                    REWARD_POPUP_TITLE, offset=30, timeout=3, settle=self.SETTLE_FRAMES)
                if gone:
                    # Independent reward popups must not accumulate as repeated clicks.
                    self.device.click_record_remove(button)
                return gone

            if timeout.reached():
                logger.warning('Reward popup is still on screen')
                return False

    def delay_next_week(self, label=None):
        """
        Postpone the current task to the next weekly reset of this game.

        The weekly modes (星辰轮回, 迷宫) reset at Sunday 11:00 in Korea, which is
        Monday 00:00 here. `task_delay(server_update=True)` is a daily reset and
        would bring the task back the next day, so the target is computed by
        `next_week_reset()` and handed over as an absolute time.

        Args:
            label (str): Log name of the schedule, such as 'Maze next reset'.

        Returns:
            datetime.datetime: The target time.
        """
        target = next_week_reset()
        if label:
            logger.attr(label, str(target))
        self.config.task_delay(target=target)
        return target
