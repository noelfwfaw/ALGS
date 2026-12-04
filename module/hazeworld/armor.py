"""苍雾世界周本「装甲进阶」扫荡与优先级排期。"""

import re
from datetime import datetime, timedelta

from module.base.button import Button
from module.base.timer import Timer
from module.config.deep import deep_get
from module.hazeworld.assets import (ARMOR_WEEKLY_LABEL, CORE_BTN_SWEEP,
                                     CORE_TYPE_ARMOR, CORE_TYPE_ATTACK,
                                     CORE_TYPE_LIFE)
from module.hazeworld.core import (HazeworldCore, STAMINA_READS, SWEEP_TRIES)
from module.hazeworld.hazeworld_ui import page_armor
from module.hazeworld.schedule import next_week_refresh
from module.logger import logger
from module.ocr.ocr import DigitCounter, Ocr

ARMOR_WEEKLY_TOTAL = 5
ARMOR_BOSS_ORDER = ('Niai', 'Sobek', 'Leviathan')

# Left sidebar highlight bars share the exact first-three coordinates of CORE_TYPE_*.
ARMOR_BOSSES = {
    'Niai': CORE_TYPE_LIFE,
    'Sobek': CORE_TYPE_ATTACK,
    'Leviathan': CORE_TYPE_ARMOR,
}

# Stage rows (1-1..1-5) -> (stage number, coordinate click box).
# Stage arrival is positively verified via ARMOR_STAGE_OCR on the top-right badge.
ARMOR_STAGES = {
    'Easy': (1, Button(area=(130, 120, 330, 158), color=(), button=(130, 120, 330, 158), name='ARMOR_STAGE_1')),  # alas-lint: allow - stage row without unique template
    'Normal': (2, Button(area=(130, 214, 330, 252), color=(), button=(130, 214, 330, 252), name='ARMOR_STAGE_2')),  # alas-lint: allow - stage row without unique template
    'Hard': (3, Button(area=(130, 308, 330, 346), color=(), button=(130, 308, 330, 346), name='ARMOR_STAGE_3')),  # alas-lint: allow - stage row without unique template
    'Nightmare': (4, Button(area=(130, 402, 330, 440), color=(), button=(130, 402, 330, 440), name='ARMOR_STAGE_4')),  # alas-lint: allow - stage row without unique template
    'Hell': (5, Button(area=(130, 496, 330, 534), color=(), button=(130, 496, 330, 534), name='ARMOR_STAGE_5')),  # alas-lint: allow - stage row without unique template
}

# Top-right dark badge displaying `1-1`..`1-5` for the selected difficulty.
ARMOR_STAGE_OCR = Ocr(
    Button(area=(835, 95, 928, 134), color=(), button=(835, 95, 928, 134), name='ARMOR_STAGE'),  # alas-lint: allow - OCR region without template
    lang='azur_lane',
    letter=(245, 245, 245),
    threshold=128,
    name='ARMOR_STAGE',
)

ARMOR_DEFER_TASKS = ('HazeworldCore', 'HazeworldSnowstorm')
STAMINA_MINUTES_PER_POINT = 6
RETRY_MIN_MINUTES = 30
RETRY_MAX_MINUTES = 240
RETRY_FALLBACK_MINUTES = 180
DEFER_MARGIN_MINUTES = 5


class ArmorWeeklyOcr(DigitCounter):
    """Read `(X/5)` weekly count where `0` is drawn in gold and `/5` is white."""

    def pre_process(self, image):
        # Max RGB channel keeps both bright white `/5` and gold `0` dark after inversion.
        return 255 - image.max(axis=2)


ARMOR_WEEKLY = ArmorWeeklyOcr(
    Button(area=(1107, 574, 1143, 600), color=(), button=(1107, 574, 1143, 600), name='ARMOR_WEEKLY'),  # alas-lint: allow - OCR region without template
    threshold=128,
    name='ARMOR_WEEKLY',
)


def plan_armor_runs(counts, weekly_left, weekly_total=ARMOR_WEEKLY_TOTAL):
    """
    Compute remaining sweeps per boss from weekly allocation and remaining weekly cap.

    Args:
        counts (list[tuple[str, int]]): Ordered `(boss, target_runs)` allocation.
        weekly_left (int): Remaining weekly reward claims displayed on screen (`0..5`).
        weekly_total (int): Weekly reward cap (5).

    Returns:
        list[tuple[str, int]]: Remaining `(boss, runs)` to execute now.
    """
    if weekly_left is None or weekly_left <= 0:
        return []

    used = max(0, weekly_total - int(weekly_left))
    budget = min(int(weekly_left), weekly_total)
    plan = []
    for boss, raw_count in counts:
        target = max(0, int(raw_count))
        if target <= 0:
            continue
        if used >= target:
            used -= target
            continue
        remain = min(target - used, budget)
        used = 0
        if remain > 0:
            plan.append((boss, remain))
            budget -= remain
        if budget <= 0:
            break
    return plan


def armor_retry_minutes(current, cost):
    """Minutes to wait before retrying `HazeworldArmor` after stamina runs short."""
    if current is None or cost is None or cost <= 0:
        return RETRY_FALLBACK_MINUTES
    need = max(1, int(cost) - int(current))
    return min(max(RETRY_MIN_MINUTES, need * STAMINA_MINUTES_PER_POINT + 5), RETRY_MAX_MINUTES)


class HazeworldArmor(HazeworldCore):
    """
    Sweep the weekly 「装甲进阶」 bosses according to per-boss count allocation.

    Prioritized over `HazeworldCore` and `HazeworldSnowstorm`: when weekly runs
    cannot finish due to low stamina, this task schedules an earlier retry and
    pushes both lower-priority stamina tasks behind it.

    Pages:
        in: page_main
        out: page_main
    """

    def armor_configured_counts(self):
        """Return ordered `(boss, target_count)` pairs from user config."""
        return [
            (boss, int(getattr(self.config, f'HazeworldArmor_{boss}Count', 0)))
            for boss in ARMOR_BOSS_ORDER
        ]

    def armor_weekly_left(self):
        """Read remaining weekly reward count (`0..5`), or None if unreadable."""
        for _ in range(STAMINA_READS + 1):
            left, _, total = ARMOR_WEEKLY.ocr(self.device.image)
            if total > 0 and 0 <= left <= total:
                return left
            self.device.screenshot()
        return None

    def armor_select_boss(self, button):
        """Switch left sidebar to `button`, matching the highlight bar by template."""
        logger.hr(f'Armor boss {button.name}', level=2)
        if self.appear(button, offset=(5, 5)):
            return True
        self.interval_clear(button)
        if self.appear(ARMOR_WEEKLY_LABEL, offset=(20, 20)):
            self.device.click(button)
        if self.wait_until_settled(button, timeout=8, offset=(5, 5), skip_first_screenshot=False):
            return True
        logger.warning(f'Armor boss {button.name} did not become selected')
        return False

    def armor_current_stage(self):
        """Read selected stage index (`1..5`) from top-right badge, or None."""
        text = str(ARMOR_STAGE_OCR.ocr(self.device.image))
        match = re.search(r'1-+(\d)', text)
        if not match:
            return None
        return int(match.group(1))

    def armor_select_stage(self, difficulty):
        """Select difficulty stage row (`1-1`..`1-5`) and verify via badge OCR."""
        target_num, button = ARMOR_STAGES.get(difficulty, ARMOR_STAGES['Hell'])
        if self.armor_current_stage() == target_num:
            return True

        logger.info(f'Select armor stage 1-{target_num} ({difficulty})')
        timeout = Timer(8).start()
        interval = Timer(1.5)
        while not timeout.reached():
            if self.handle_joint_raid():
                self.device.screenshot()
                continue
            if self.armor_current_stage() == target_num:
                return True
            if self.appear(ARMOR_WEEKLY_LABEL, offset=(20, 20)) and interval.reached():
                self.device.click(button)
                interval.reset()
            self.device.screenshot()

        logger.warning(f'Stage 1-{target_num} ({difficulty}) did not become selected')
        return False

    def armor_sweep_boss(self, need):
        """
        Sweep up to `need` runs for the active boss stage.

        Returns:
            tuple(int, bool, int or None, int or None):
                `(swept_runs, stamina_short, last_stamina, last_cost)`.
        """
        remaining = int(need)
        swept = 0
        last_current = None
        last_cost = None

        for _ in range(SWEEP_TRIES):
            if remaining <= 0:
                return swept, False, last_current, last_cost

            before, cost = self.core_stamina()
            last_current, last_cost = before, cost
            if before is not None and cost is not None and cost > 0:
                affordable = before // cost
                if affordable <= 0:
                    logger.info(f'装甲进阶体力不足：{before} / {cost}，剩余 {remaining} 次待续')
                    return swept, True, before, cost
                batch = min(remaining, affordable)
            else:
                batch = remaining

            if not self.core_sweep(batch):
                return swept, True, before, cost

            if before is not None and cost is not None and cost > 0:
                after, _ = self.core_stamina()
                if after is not None and before >= after:
                    actual = max(1, (before - after + cost - 1) // cost)
                    actual = min(actual, batch)
                else:
                    actual = batch
                last_current = after
            else:
                actual = batch

            swept += actual
            remaining = max(0, remaining - actual)

        return swept, remaining > 0, last_current, last_cost

    def armor_defer_lower_priority(self, retry_at):
        """Push enabled `HazeworldCore` and `HazeworldSnowstorm` after `retry_at`."""
        defer_to = retry_at + timedelta(minutes=DEFER_MARGIN_MINUTES)
        for task in ARMOR_DEFER_TASKS:
            if not deep_get(self.config.data, f'{task}.Scheduler.Enable', default=False):
                continue
            next_run = deep_get(self.config.data, f'{task}.Scheduler.NextRun')
            if next_run is None or next_run < defer_to:
                logger.info(f'Deferring {task} to {defer_to} behind HazeworldArmor retry')
                self.config.task_delay(target=defer_to, task=task)

    def run(self):
        """
        Pages:
            in: page_main
            out: page_main
        """
        logger.hr('苍雾周本·装甲进阶', level=1)
        counts = self.armor_configured_counts()
        if sum(max(0, c) for _, c in counts) <= 0:
            logger.info('Armor boss counts are all 0, skip until next week')
            self.config.task_delay(target=next_week_refresh())
            return

        self.ui_ensure(page_armor)
        self.ui_wait_loading()
        self.wait_until_settled(ARMOR_WEEKLY_LABEL, timeout=5, offset=(20, 20))

        weekly_left = self.armor_weekly_left()
        if weekly_left is None:
            logger.warning('Cannot read weekly armor claim count, retry in 60m')
            self.ui_goto_main()
            self.config.task_delay(minute=60)
            return

        plan = plan_armor_runs(counts, weekly_left)
        if not plan:
            logger.info(f'本周装甲进阶已无待刷次数 (剩余 {weekly_left}/5)，排到下周一刷新')
            self.ui_goto_main()
            self.config.task_delay(target=next_week_refresh())
            return

        logger.info(f'本周剩余可领奖 {weekly_left}/5，本次计划: {plan}')
        stamina_short = False
        skipped_locked = False
        last_current = None
        last_cost = None

        for boss, need in plan:
            logger.hr(f'装甲进阶 · {boss} x{need}', level=2)
            if not self.armor_select_boss(ARMOR_BOSSES[boss]):
                skipped_locked = True
                continue

            diff = getattr(self.config, f'HazeworldArmor_{boss}Difficulty', 'Hell')
            if not self.armor_select_stage(diff):
                skipped_locked = True
                continue

            if self.appear(CORE_BTN_SWEEP, offset=(20, 20)):
                _, short, last_current, last_cost = self.armor_sweep_boss(need)
                if short:
                    stamina_short = True
                    break
            else:
                logger.warning(f'{boss} ({diff}) has no sweep button (not cleared?), skip')
                skipped_locked = True

        after_left = self.armor_weekly_left()
        if after_left is not None:
            remaining_plan = plan_armor_runs(counts, after_left)
        elif stamina_short:
            remaining_plan = plan
        else:
            remaining_plan = []

        self.ui_goto_main()

        if not remaining_plan:
            logger.info('本周装甲进阶计划已全部完成，排到下周一 05:00')
            self.config.task_delay(target=next_week_refresh())
        elif stamina_short:
            wait_min = armor_retry_minutes(last_current, last_cost)
            retry_at = datetime.now() + timedelta(minutes=wait_min)
            logger.info(f'装甲进阶尚有待刷次数 {remaining_plan}，{wait_min} 分钟后重试并顺延核心/活动')
            self.config.task_delay(target=retry_at)
            self.armor_defer_lower_priority(retry_at)
        elif skipped_locked:
            logger.warning(f'装甲进阶部分关卡未解锁/不可扫荡 {remaining_plan}，排到次日刷新')
            self.config.task_delay(server_update=True)
        else:
            self.config.task_delay(target=next_week_refresh())
