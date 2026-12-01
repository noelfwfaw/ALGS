import hashlib
import json
import os
from datetime import datetime, timedelta

from deploy.atomic import atomic_write
from module.base.timer import Timer
from module.config.utils import filepath_config, server_time_offset
from module.exception import GameStuckError
from module.logger import logger
from module.lostsword.assets import (BOSS_BTN_ENTER, BOSS_BTN_SWEEP,
                                     BOSS_BTN_SWEEP_CONFIRM, BOSS_BTN_TEAM,
                                     BOSS_CARD, BOSS_DIALOG_CLOSE,
                                     BOSS_DIALOG_TITLE, BOSS_TICKET_CLOSE,
                                     BOSS_TICKET_TITLE, BOSS_VICTORY,
                                     REWARD_POPUP_TITLE)
from module.lostsword.lostsword_ui import (BOSS_RESULT_TAP, LostswordUI,
                                          page_boss, page_boss_dialog,
                                          page_boss_ticket)

"""
Boss raid (领主突袭).

Flow observed in game:

    page_main  -- bottom bar 「战斗」 -->  page_battle (普通 tab, the raid card is
                                             the first of the row)
    page_battle  -- raid card -->  page_boss (阿格尼丝 / solo raid)
    page_boss  -- 「进入」 -->  loading page -> battle (auto played) -> VICTORY
                                -> tap -> loading page -> page_boss
    page_boss  -- 「扫荡」 -->  「是否进行扫荡?」 --> 「确认」 --> 已获得道具。 popup
    page_boss  -- top right round X -->  page_battle  -- round X -->  page_main

The mode gives three tries a day, and 进入 and 扫荡 draw from the same pool:
the counter on both buttons drops by one per run. The intended daily routine is
one real battle (it is what feeds the damage ranking) and then sweep the rest, so
this task fights once and sweeps until the free tries are gone.

The "最高分数" row is **not** a daily flag: it is the historical high score and
stays on the page after the first-ever run, so it cannot tell whether today's
battle was fought. A small local ledger records the game day of the last real
battle instead. The day key follows `Scheduler.ServerUpdate` (23:00 for this
game), so a retry after midnight still belongs to the same game day.

Once the free tries are used up the two buttons switch to a different layout (the
ticket count moves to the left of the label), which drops the match of
`BOSS_BTN_SWEEP` from 1.00 to 0.31. That is the natural end of the sweep loop, and
it also means the task never spends the paid tickets.
"""

# A battle takes 80~270 seconds on top of the client loading page (two runs of
# the same day measured 78s and over 240s), so the wait is generous.
BOSS_BATTLE_TIMEOUT = 600
# Three free tries a day, one of them is the battle itself.
BOSS_SWEEP_TRIES = 4
# The battle ledger lives under config/state/: config/*.json is treated as a
# scheduler instance by `alas_instance()`.
BOSS_STATE_DIR = os.path.join('config', 'state', 'lostsword_boss')


def boss_game_day(server_update, now=None):
    """
    Return a date key that changes at the game's daily reset.

    Args:
        server_update (str): Such as `23:00` or `05:00, 18:00`.
        now (datetime.datetime): Override for tests.

    Returns:
        str: `YYYY-MM-DD` of the current game day.
    """
    now = now or datetime.now()
    reset = timedelta()
    if isinstance(server_update, str):
        first = server_update.replace(' ', '').split(',')[0]
        try:
            hour, minute = (int(part) for part in first.split(':'))
            reset = timedelta(hours=hour, minutes=minute)
        except (TypeError, ValueError):
            pass
    return (now - server_time_offset() - reset).date().isoformat()


def load_boss_battle_day(path):
    """
    Read the game day of the last real boss battle.

    Args:
        path (str): Ledger path.

    Returns:
        str: `YYYY-MM-DD`, or an empty string when there is no readable ledger.
    """
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return str(data.get('battle_day', '')) if isinstance(data, dict) else ''
    except (OSError, ValueError):
        return ''


def save_boss_battle_day(day, path):
    """
    Persist the game day of the last real boss battle.

    Args:
        day (str): `YYYY-MM-DD`.
        path (str): Ledger path.
    """
    atomic_write(path, json.dumps({'battle_day': day}))


class LostswordBoss(LostswordUI):
    """
    Fight the boss raid once a day and sweep the rest of the free tries.

    Pages:
        in: page_main
        out: page_main
    """

    def run(self):
        """
        Pages:
            in: page_main
            out: page_main
        """
        logger.hr('Boss raid', level=1)
        self.boss_goto_page()
        self.boss_dismiss_dialogs()

        battle_day = boss_game_day(self.config.Scheduler_ServerUpdate)
        ledger = self.boss_battle_ledger()
        if load_boss_battle_day(ledger) == battle_day:
            logger.info('Boss battle already done today, skip the battle')
        elif self.boss_battle():
            save_boss_battle_day(battle_day, ledger)

        if self.config.LostswordBoss_Sweep:
            swept = self.boss_sweep_all()
            logger.info(f'Swept {swept} time(s)')
        else:
            logger.info('Sweep is off, the rest of the tries are left alone')

        self.boss_goto_page()
        self.boss_dismiss_dialogs()
        self.ui_goto_main()
        # Run again at the configured daily reset.
        self.config.task_delay(server_update=True)

    def boss_goto_page(self, timeout=12):
        """
        Find the raid card on the battle tab, then confirm the raid page.

        Pages:
            in: any
            out: page_boss
        """
        self.battle_goto_card(
            BOSS_CARD,
            page_boss,
            already_on=(page_boss_dialog, page_boss_ticket),
            timeout=timeout,
            label='Boss raid',
        )

    def boss_battle_ledger(self):
        profile = os.path.normcase(os.path.normpath(filepath_config(self.config.config_name)))
        key = hashlib.sha256(profile.encode('utf-8')).hexdigest()
        return os.path.join(BOSS_STATE_DIR, f'{key}.json')

    def boss_battle(self, timeout=BOSS_BATTLE_TIMEOUT):
        """
        Fight today's boss raid once and come back to its page.

        The battle is auto played, so nothing is clicked between entering and the
        result page; the screen barely changes for minutes, which the stuck
        detector of the framework would read as a frozen game.

        Pages:
            in: page_boss
            out: page_boss

        Args:
            timeout (int, float): Seconds to wait for the battle to end.

        Returns:
            bool: True if the battle was actually started and finished.

        Raises:
            GameStuckError: If the battle does not end in time.
        """
        logger.hr('Boss battle', level=2)
        # Guard against a misread of the "最高分数" row: with no free try left the
        # button is repainted as the ticket layout (match 0.40) and pressing it
        # would spend a Boss Raid Ticket of the user.
        # A previous run may have left this button cooling down, and
        # `appear_then_click` is False both for "not there" and for "throttled".
        self.interval_clear(BOSS_BTN_ENTER)
        entered = self.appear_then_click(BOSS_BTN_ENTER, offset=30, interval=3)
        if not entered:
            logger.info('No free try left, skip the battle')
            return False

        # The client loading page and the battle itself both cover the
        # 「队伍编排」 button, so the page going away is the start of the battle.
        if not self.wait_until_disappear(BOSS_BTN_TEAM, offset=30, timeout=60, settle=2):
            logger.warning('Boss battle did not start')
            raise GameStuckError('Boss battle did not start in time')
        logger.info('Battle started')

        timeout = Timer(timeout).start()
        report = Timer(30).start()
        for _ in self.loop():
            # A battle screen is a live 3D scene that barely changes for
            # minutes, which reads as a frozen game to the stuck detector.
            self.device.stuck_record_clear()

            # End - the raid page is back, either after the victory page or
            # after a run that ended without one (defeat).
            if self.appear(BOSS_BTN_TEAM, offset=30):
                logger.info('Battle finished, back at the boss raid page')
                return True
            if timeout.reached():
                logger.warning('Boss battle did not reach the victory page')
                raise GameStuckError('Boss battle did not end in time')

            # Click - the victory page leaves on a tap and plays a client
            # loading page right after it, so it is tapped until the raid page
            # is back rather than once.
            if self.appear(BOSS_VICTORY, offset=30, interval=2):
                logger.info('Battle won, tap through the victory page')
                self.device.click(BOSS_RESULT_TAP)
                continue

            if report.reached():
                report.reset()
                logger.info(f'Still fighting, {int(timeout.current_time())}s elapsed')

    def boss_sweep_all(self):
        """
        Sweep until the free tries are used up.

        Pages:
            in: page_boss
            out: page_boss

        Returns:
            int: How many sweeps ran.
        """
        swept = 0
        for _ in range(BOSS_SWEEP_TRIES):
            self.boss_goto_page()
            self.boss_dismiss_dialogs()
            # The button keeps its look while there are free tries and switches
            # to the ticket layout once there are none, so a bounded wait that
            # comes back empty is the end of the loop.
            if not self.wait_until_appear(BOSS_BTN_SWEEP, offset=30, timeout=2):
                logger.info('No free sweep left')
                break
            if not self.boss_sweep_once():
                break
            swept += 1
        return swept

    def boss_dismiss_dialogs(self, timeout=5):
        """
        Close any dialog left open on the boss page.

        Both dialogs cover only the middle of the page: the 「队伍编排」 button
        below them still matches. Close either dialog before using the raid
        controls.

        Pages:
            in: page_boss
            out: page_boss

        Args:
            timeout (int, float): Seconds to wait for a dialog to fade out.

        Returns:
            bool: If a dialog was closed.
        """
        closed = False
        self.device.screenshot()
        for title, close in ((BOSS_TICKET_TITLE, BOSS_TICKET_CLOSE),
                             (BOSS_DIALOG_TITLE, BOSS_DIALOG_CLOSE)):
            if self.appear(title, offset=30):
                logger.info(f'{title.name} is open, close it')
                self.device.click(close)
                self.wait_overlay_gone(title, timeout=timeout)
                closed = True
        return closed

    def boss_sweep_once(self):
        """
        Sweep once: open the dialog, confirm it, claim the popup.

        Pages:
            in: page_boss
            out: page_boss

        Returns:
            bool: If a reward popup was claimed.
        """
        # Only touch the button while it is the free-try one. With no try left it
        # is repainted as "ticket count + 扫荡", pressing it opens the 「一键扫荡」
        # dialog, and one more tap there spends the user's Boss Raid Tickets.
        self.interval_clear(BOSS_BTN_SWEEP)
        sweeping = self.appear_then_click(BOSS_BTN_SWEEP, offset=30, interval=3)
        if not sweeping:
            logger.info('No free sweep left')
            return False

        logger.info('Sweep the boss raid')
        # The dialog is matched from its first fading frame and a tap during the
        # fade in is lost, so the confirm button is only pressed once the panel
        # is fully drawn.
        if not self.wait_overlay_settle(BOSS_DIALOG_TITLE, timeout=6):
            logger.warning('Sweep dialog did not open')
            return False
        for attempt in range(3):
            self.interval_clear(BOSS_BTN_SWEEP_CONFIRM)
            confirmed = self.appear_then_click(BOSS_BTN_SWEEP_CONFIRM, offset=30, interval=3)
            if not confirmed:
                logger.warning('Sweep confirm button not found')
                self.boss_close_dialog()
                return False

            if self.wait_until_appear(REWARD_POPUP_TITLE, offset=30, timeout=10):
                # The popup is dismissed on the blank part of its own panel: the
                # shared close point sits on the 扫荡 button of this page, and the
                # tap would be taken by it as well.
                self.handle_reward_popup(button=BOSS_RESULT_TAP)
                return True

            # A swallowed confirm tap leaves the dialog on screen; pressing the
            # same button again is safe. If the dialog is gone, the sweep was
            # accepted and only the popup detection failed, so do not spend a
            # second try by pressing confirm again.
            if self.appear(BOSS_DIALOG_TITLE, offset=30):
                logger.info(f'Sweep confirm not registered, retry ({attempt + 1}/3)')
            else:
                logger.warning('No reward popup after confirming the sweep')
                return False

        logger.warning('No reward popup after confirming the sweep')
        # A dialog left open would eat every later click.
        self.boss_close_dialog()
        return False

    def boss_close_dialog(self, timeout=5):
        """
        Close the "是否进行扫荡?" dialog without sweeping.

        Pages:
            in: page_boss_dialog
            out: page_boss

        Args:
            timeout (int, float): Seconds to wait for the dialog to fade out.

        Returns:
            bool: If the dialog left.
        """
        if self.appear_then_click(BOSS_DIALOG_CLOSE, offset=30, interval=3):
            return self.wait_overlay_gone(BOSS_DIALOG_TITLE, timeout=timeout)
        return False
