from datetime import datetime, timedelta

from module.base.button import Button
from module.base.timer import Timer
from module.config.deep import deep_get
from module.hazeworld.assets import BACK_ARROW, ROOM_BTN_COLLECT_ALL
from module.hazeworld.core import CORE_TYPES, CORE_WEEKDAY_KEYS, StaminaCounter
from module.hazeworld.hazeworld_ui import (HazeworldUI, page_expedition,
                                           page_room)
from module.hazeworld.room_data import EXPEDITION_HOURS, EXPEDITION_TASKS
from module.hazeworld.room_expedition import RoomExpedition
from module.hazeworld.schedule import next_week_refresh
from module.logger import logger

# Come back a little after the expedition should be over, the finish time is
# rounded up to the second on the server.
EXPEDITION_MARGIN = 5

# Small buffer before a pull is worth it: a task that runs anyway within the
# next few minutes is not dragged to now for the sake of it.
PULL_MARGIN = 5

# Stamina bar of the room page, `27/261`. The game moves the bar with the top
# bar of each page (on the core page it sits further right), so it has its own
# crop rather than sharing the one of `HazeworldCore`. The number is drawn from
# a fixed left edge and grows to the right, so the crop has room for three
# digits: at 66 px wide it cut the last digit of `219/261` and read `80/261`.
ROOM_STAMINA = StaminaCounter(  # alas-lint: allow - a disabled-state variant of a generated asset
    Button(area=(886, 20, 962, 50), color=(), button=(886, 20, 962, 50),
           name='ROOM_STAMINA'),
    letter=(240, 240, 240),
    threshold=128,
)

# The collect is a server round trip and the bar repaints a moment later, so
# the number is waited for instead of read on the frame the button returns on.
COLLECT_STAMINA_TIMEOUT = 5


class HazeworldRoom(RoomExpedition, HazeworldUI):
    def run(self):
        """
        Pages:
            in: page_main
            out: page_main
        """
        logger.hr('Command room', level=1)
        self.ui_ensure(page_room)
        # The game draws 「LOADING......」 over the bottom bar for a second or two
        # after a page switches, and every press that lands in that window is
        # swallowed - the task then logs "Collect all" while nothing happens and
        # walks straight on to the expedition.
        self.ui_wait_loading()
        # The room scene fades in and ui_ensure() returns on the first frame
        # that matches, so wait for a frame where the collect button is really
        # drawn, or the first click is swallowed by the transition.
        self.wait_until_settled(ROOM_BTN_COLLECT_ALL, timeout=5)

        if self.config.HazeworldRoom_CollectAll:
            # The stamina has to be read after the collect: the bar is still at
            # its old value on the frame the button returns on, and the number
            # the core pull decides on is the one with the collect included.
            stamina = self.room_collect_all()
        else:
            # Read while the room HUD is still on screen: the top bar moves per
            # page, so it has to be read before leaving the room.
            stamina = self.room_stamina()

        if stamina is None:
            logger.warning('Cannot read the stamina of the command room')
        else:
            logger.info(f'Stamina {stamina}')

        delay = None
        if self.config.HazeworldRoom_Expedition:
            self.ui_ensure(page_expedition)
            self.ui_wait_loading()
            delay = self.room_expedition()
            self.room_expedition_close()

        self.ui_goto_main()
        self.room_pull_claim_tasks()
        self.room_pull_core(stamina)

        if delay is not None:
            # An expedition is not a daily task: it comes back after the number
            # of hours it was sent out for, and only then can it be claimed and
            # sent again. Waiting for the server update would leave the team
            # idle for the rest of the day.
            #
            # With two teams the next run is the one that comes back first, and
            # a team that is already out contributes what is left of its
            # countdown. Its configured duration says nothing about that: a team
            # sent out an hour ago for eight hours is back in seven, not eight,
            # and scheduling it from the settings is how a team ends up waiting
            # for a run that happens hours after it landed.
            self.config.task_delay(minute=delay.total_seconds() / 60 + EXPEDITION_MARGIN)
        else:
            self.config.task_delay(server_update=True)

    def room_pull_claim_tasks(self):
        """
        Pull the mission list and the battle pass forward to now.

        Collecting the room and dispatching the expeditions completes missions
        and grants pass experience, so both panels hold fresh claims right
        after this run - letting them sit until their next opening throws that
        away for hours (measured 2026-11-04: a morning room run left both
        panels unclaimed until noon).

        Only tasks that are enabled and scheduled further out than
        `PULL_MARGIN` minutes are pulled: a disabled task stays disabled, and
        one that runs anyway soon is not dragged to now for the sake of it.
        The pull is one-way - the two tasks never touch this task's schedule.

        Pages:
            in: page_main
            out: page_main
        """
        now = datetime.now()
        for task in ('HazeworldTask', 'HazeworldPass'):
            if not deep_get(self.config.data, f'{task}.Scheduler.Enable', default=False):
                logger.info(f'{task} is disabled, the pull skips it')
                continue
            next_run = deep_get(self.config.data, f'{task}.Scheduler.NextRun')
            if next_run is None or next_run < now + timedelta(minutes=PULL_MARGIN):
                logger.info(f'{task} runs anyway at {next_run}, the pull skips it')
                continue
            self.config.task_delay(target=now, task=task)

    def room_stamina(self):
        """
        Read the stamina bar of the room page.

        Returns:
            int or None: Stamina left, None when the number cannot be read.
        """
        left, _, total = ROOM_STAMINA.ocr(self.device.image)
        if total <= 0:
            # `DigitCounter` returns zeros when it cannot make out the pair.
            return None
        return left

    def room_collect_stamina(self, before):
        """
        Wait for the stamina the collect added, then return it.

        The collect is a server round trip: the frame the click returns on still
        shows the old number, and reading it once records the stamina from
        before the collect - which is the number the core pull is about. The
        "获得资源" popup arrives about a second later and covers the bar, so a
        frame that cannot be read is waited through, not taken as the answer.

        Args:
            before (int or None): Stamina read before the collect.

        Returns:
            int or None: Stamina left, None when it cannot be read.
        """
        timeout = Timer(COLLECT_STAMINA_TIMEOUT).start()
        left = before
        while 1:
            self.device.screenshot()
            if self.handle_reward():
                # The popup dims the bar or sits over it; read the next frame.
                continue
            read = self.room_stamina()
            if read is not None:
                if before is None or read > before:
                    return read
                if left is None or read > left:
                    left = read
            if timeout.reached():
                # Nothing was collected, the bar keeps the number it had.
                logger.info(f'Stamina is {left} after the collect')
                return left

    def _armor_pending_this_week(self):
        """Return True when HazeworldArmor is enabled and not yet scheduled past this week."""
        if not deep_get(self.config.data, 'HazeworldArmor.Scheduler.Enable', default=False):
            return False
        armor_cfg = deep_get(self.config.data, 'HazeworldArmor.HazeworldArmor', default=None)
        if isinstance(armor_cfg, dict):
            total = sum(
                max(0, int(armor_cfg.get(key, 0) or 0))
                for key in ('NiaiCount', 'SobekCount', 'LeviathanCount')
            )
            if total <= 0:
                return False
        next_run = deep_get(self.config.data, 'HazeworldArmor.Scheduler.NextRun')
        return next_run is None or next_run < next_week_refresh()

    def _core_farms_today(self):
        """Return True when HazeworldCore is enabled and configured to farm today."""
        if not deep_get(self.config.data, 'HazeworldCore.Scheduler.Enable', default=False):
            return False
        core_cfg = deep_get(self.config.data, 'HazeworldCore.HazeworldCore', default=None)
        if not isinstance(core_cfg, dict):
            return True
        server_update = deep_get(self.config.data, 'HazeworldCore.Scheduler.ServerUpdate', default='05:00')
        try:
            hour = int(str(server_update).split(':')[0])
        except (TypeError, ValueError):
            hour = 5
        day = (datetime.now() - timedelta(hours=hour)).weekday()
        return core_cfg.get(CORE_WEEKDAY_KEYS[day]) in CORE_TYPES

    def room_pull_core(self, stamina):
        """
        Pull the highest-priority stamina task forward to now.

        The room pays stamina twice a day on top of the regeneration, and the
        stamina-spending tasks schedule themselves further out: without the pull,
        stamina the room added would sit unused until the next scheduled run.
        Priority order: `HazeworldArmor` (while weekly runs remain) >
        `HazeworldCore` > `HazeworldSnowstorm`.

        Args:
            stamina (int or None): Stamina read on the room page. A reading
                that failed or an empty bar means there is nothing to spend,
                and the target task keeps its schedule.

        Pages:
            in: page_main
            out: page_main
        """
        if stamina is None or stamina <= 0:
            logger.info(f'Stamina is {stamina}, the core pull is skipped')
            return
        if self._armor_pending_this_week():
            target = 'HazeworldArmor'
        elif self._core_farms_today():
            target = 'HazeworldCore'
        elif deep_get(self.config.data, 'HazeworldSnowstorm.Scheduler.Enable', default=False):
            target = 'HazeworldSnowstorm'
        else:
            logger.info('HazeworldArmor, HazeworldCore and HazeworldSnowstorm are disabled, the pull skips it')
            return
        now = datetime.now()
        next_run = deep_get(self.config.data, f'{target}.Scheduler.NextRun')
        if next_run is None or next_run < now + timedelta(minutes=PULL_MARGIN):
            logger.info(f'{target} runs anyway at {next_run}, the pull skips it')
            return
        self.config.task_delay(target=now, task=target)

    def room_collect_all(self, skip_first_screenshot=True):
        """
        Press "collect all", clear the popup it may raise, then read the stamina.

        The button keeps its appearance after being pressed, so it cannot be
        used as an exit condition and is pressed once per run.

        Pages:
            in: page_room
            out: page_room

        Returns:
            int or None: Stamina left after the collect, None when unreadable.
        """
        logger.hr('Collect all', level=2)
        if skip_first_screenshot:
            skip_first_screenshot = False
        else:
            self.device.screenshot()

        self.ui_wait_loading()
        self.device.screenshot()

        before = self.room_stamina()
        if self.appear(ROOM_BTN_COLLECT_ALL, offset=(20, 20)):
            logger.info('Collect all')
            self.device.click(ROOM_BTN_COLLECT_ALL)

        while 1:
            self.device.screenshot()
            if self.handle_reward():
                continue
            break

        return self.room_collect_stamina(before)

    def room_expedition(self):
        """
        Claim finished expeditions, then send every configured team out again.

        Pages:
            in: page_expedition
            out: page_expedition

        Returns:
            datetime.timedelta or None: Time until the first team is back,
                None when no team is out.
        """
        logger.hr('Expedition', level=2)
        self.expedition_claim_finished()

        delays = []
        for team in (1, 2):
            task = getattr(self.config, f'HazeworldRoom_Team{team}Task')
            button = EXPEDITION_TASKS.get(task)
            if button is None:
                logger.info(f'Expedition team {team} is not configured')
                continue

            length = int(getattr(self.config, f'HazeworldRoom_Team{team}Hours'))
            delay = self.expedition_dispatch(button, EXPEDITION_HOURS[length], length)
            if delay is not None:
                delays.append(delay)

        if not delays:
            return None
        return min(delays)

    def room_expedition_close(self):
        """
        Leave the panel, claiming closes it on its own in some cases.

        Pages:
            in: page_expedition
            out: page_room
        """
        self.ui_click(
            BACK_ARROW,
            check_button=ROOM_BTN_COLLECT_ALL,
            appear_button=BACK_ARROW,
            offset=(20, 20),
            retry_wait=3,
        )

