"""World Boss (世界领主) weekly task for Lost Sword (失落之剑)."""

from module.base.timer import Timer
from module.base.utils import get_color
from module.exception import GameStuckError
from module.logger import logger
from module.lostsword.assets import (ARENA_DEFEAT,
                                     ARENA_VICTORY,
                                     BOSS_VICTORY,
                                     DUNGEON_CLEAR,
                                     EVENT_BTN_OK,
                                     MAIN_DEFEAT,
                                     SHOP_LACK_CONFIRM,
                                     WORLD_BOSS_CARD,
                                     WORLD_BOSS_CHALLENGE,
                                     WORLD_BOSS_ENTER,
                                     WORLD_BOSS_SORTIE_CHECK,
                                     WORLD_BOSS_TITLE)
from module.lostsword.lostsword_ui import (BOSS_RESULT_TAP,
                                           LostswordUI,
                                           MAIN_DEFEAT_BACK,
                                           page_lostsword_world_boss,
                                           page_lostsword_world_boss_sortie)

WORLD_BOSS_MAX_STAGES = 5
WORLD_BOSS_BATTLE_TIMEOUT = 600
# Five staggered stage circles (I ~ V) on the hub page.
WORLD_BOSS_STAGE_CENTERS = (
    (904, 396),
    (974, 412),
    (1044, 396),
    (1114, 412),
    (1184, 396),
)
WORLD_BOSS_STAGE_RADIUS = 20
# Active/lit circle measures ~180-189 RGB mean; dark/completed circles measure ~60-68.
WORLD_BOSS_STAGE_LIT_MEAN = 120.0


class LostswordWorldBoss(LostswordUI):
    """
    Weekly World Boss challenge: fight stage by stage until defeat or all 5 cleared.

    Pages:
        in: page_main
        out: page_main
    """

    def world_boss_stage_means(self, image=None):
        """
        Compute the brightness mean of the 5 stage circles (I ~ V) on the hub page.

        Args:
            image (np.ndarray | None): Optional screenshot to inspect.

        Returns:
            list[float]: RGB means for stages 1..5.
        """
        img = self.device.image if image is None else image
        r = WORLD_BOSS_STAGE_RADIUS
        means = []
        for cx, cy in WORLD_BOSS_STAGE_CENTERS:
            color = get_color(img, (cx - r, cy - r, cx + r, cy + r))
            means.append(sum(color) / 3.0)
        return means

    def world_boss_active_stage(self, image=None):
        """
        Identify the currently highlighted World Boss stage (1..5), if any.

        Returns:
            int | None: 1-based stage index, or None if all stages are dark/cleared.
        """
        means = self.world_boss_stage_means(image=image)
        best_idx = max(range(len(means)), key=lambda i: means[i])
        best_mean = means[best_idx]
        if best_mean >= WORLD_BOSS_STAGE_LIT_MEAN:
            return best_idx + 1
        return None

    def world_boss_goto_page(self, timeout=12):
        """
        Navigate from anywhere to the World Boss hub page via the battle carousel.

        Pages:
            in: any
            out: page_lostsword_world_boss
        """
        self.battle_goto_card(
            WORLD_BOSS_CARD,
            page_lostsword_world_boss,
            close_to_dest=(page_lostsword_world_boss_sortie,),
            timeout=timeout,
            label='World boss',
        )

    def _world_boss_dismiss_notice(self, timeout=5):
        """
        Close a blocking notice/confirm popup if one is visible.

        Returns:
            bool: True if a popup was found and dismissed.
        """
        target = None
        for btn in (EVENT_BTN_OK, SHOP_LACK_CONFIRM):
            if self.appear(btn, offset=30):
                target = btn
                break
        if target is None:
            return False

        logger.info(f'{target.name} visible, closing popup')
        self.interval_clear(target)
        timer = Timer(timeout).start()
        absent = 0
        for _ in self.loop():
            self.device.stuck_record_clear()
            if self.appear(target, offset=30):
                absent = 0
                if self.appear_then_click(target, offset=30, interval=2):
                    continue
            else:
                absent += 1
                if absent >= 2:
                    return True
            if timer.reached():
                logger.warning(f'{target.name} did not close in time')
                return True
        return True

    def world_boss_enter_sortie(self, timeout=15):
        """
        Enter the World Boss sortie page from the hub page.

        Pages:
            in: page_lostsword_world_boss
            out: page_lostsword_world_boss_sortie | closed | unavailable

        Returns:
            str: 'sortie', 'closed', or 'unavailable'.
        """
        self.interval_clear(WORLD_BOSS_ENTER)
        timer = Timer(timeout).start()
        for _ in self.loop():
            self.device.stuck_record_clear()
            if self.appear(WORLD_BOSS_SORTIE_CHECK, offset=30):
                return 'sortie'
            if self._world_boss_dismiss_notice():
                logger.info('World boss entrance blocked by notice popup, closed')
                return 'closed'
            if self.appear_then_click(WORLD_BOSS_ENTER, offset=30, interval=3):
                logger.info('Enter World boss sortie')
                continue
            if timer.reached():
                logger.warning('World boss sortie page did not open in time')
                return 'unavailable'
        return 'unavailable'

    def world_boss_fight_once(self, timeout=WORLD_BOSS_BATTLE_TIMEOUT):
        """
        Start one World Boss stage battle from the sortie page and wait for result.

        Pages:
            in: page_lostsword_world_boss_sortie
            out: page_lostsword_world_boss | page_lostsword_world_boss_sortie

        Returns:
            str: 'victory', 'defeat', 'closed', 'returned', or 'returned_sortie'.

        Raises:
            GameStuckError: If battle fails to start or finish in time.
        """
        self.interval_clear(WORLD_BOSS_CHALLENGE)
        start_timer = Timer(20).start()
        absent_frames = 0
        for _ in self.loop():
            self.device.stuck_record_clear()
            if self._world_boss_dismiss_notice():
                logger.info('World boss challenge blocked by notice popup, closed')
                return 'closed'
            if self.appear(WORLD_BOSS_SORTIE_CHECK, offset=30):
                absent_frames = 0
                if self.appear_then_click(WORLD_BOSS_CHALLENGE, offset=30, interval=3):
                    logger.info('Start World boss challenge')
            else:
                absent_frames += 1
                if absent_frames >= 2:
                    break
            if start_timer.reached():
                raise GameStuckError('World boss battle did not start in time')

        logger.info('World boss battle started')
        battle_timer = Timer(timeout).start()
        report = Timer(30).start()
        outcome = None
        for _ in self.loop():
            self.device.stuck_record_clear()

            if self.appear(WORLD_BOSS_TITLE, offset=30):
                logger.info('Back at World boss hub')
                return outcome or 'returned'
            if self.appear(WORLD_BOSS_SORTIE_CHECK, offset=30):
                logger.info('Back at World boss sortie page')
                return outcome or 'returned_sortie'
            if battle_timer.reached():
                raise GameStuckError('World boss battle did not end in time')

            if (self.appear(BOSS_VICTORY, offset=30, interval=2)
                    or self.appear(ARENA_VICTORY, offset=30, interval=2)
                    or self.appear(DUNGEON_CLEAR, offset=30, interval=2)):
                logger.info('World boss stage victory, tap result')
                outcome = 'victory'
                self.device.click(BOSS_RESULT_TAP)
                continue

            if self.appear(MAIN_DEFEAT, offset=30, interval=2):
                logger.info('World boss stage defeat (MAIN_DEFEAT), press back')
                outcome = 'defeat'
                self.device.click(MAIN_DEFEAT_BACK)
                continue

            if self.appear(ARENA_DEFEAT, offset=30, interval=2):
                logger.info('World boss stage defeat, tap result')
                outcome = 'defeat'
                self.device.click(BOSS_RESULT_TAP)
                continue

            if self.appear_then_click(EVENT_BTN_OK, offset=30, interval=2):
                logger.info('World boss popup during result, closed')
                continue

            if self.appear_then_click(SHOP_LACK_CONFIRM, offset=30, interval=2):
                logger.info('World boss confirm during result, closed')
                continue

            if report.reached():
                report.reset()
                logger.info(f'World boss fighting, {int(battle_timer.current_time())}s elapsed')
        return outcome or 'returned'

    def run(self):
        """
        Pages:
            in: page_main
            out: page_main
        """
        logger.hr('World boss', level=1)
        self.world_boss_goto_page()

        for _ in range(WORLD_BOSS_MAX_STAGES):
            if self.appear(WORLD_BOSS_SORTIE_CHECK, offset=30):
                self.ui_ensure(page_lostsword_world_boss)

            self.wait_until_appear(WORLD_BOSS_ENTER, offset=30, timeout=2)
            stage = self.world_boss_active_stage()
            if stage is None:
                logger.info('All 5 World boss stages are cleared or inactive, stop')
                break
            if self.appear(WORLD_BOSS_ENTER, offset=30):
                logger.info(f'World boss stage {stage} ready to enter')
            else:
                logger.info('World boss enter button unavailable, stop')
                break

            enter_state = self.world_boss_enter_sortie()
            if enter_state != 'sortie':
                logger.info(f'World boss could not enter sortie ({enter_state}), stop')
                break

            result = self.world_boss_fight_once()
            if result in ('defeat', 'closed'):
                logger.info(f'World boss ended with {result} on stage {stage}, stop')
                break
            if result == 'returned_sortie':
                self.ui_ensure(page_lostsword_world_boss)

            self.wait_until_appear(WORLD_BOSS_TITLE, offset=30, timeout=3)
            self.device.screenshot()

            if stage >= WORLD_BOSS_MAX_STAGES and result == 'victory':
                logger.info('World boss stage 5 victory, all stages cleared')
                break

            next_stage = self.world_boss_active_stage()
            if next_stage is None:
                logger.info('All 5 World boss stages are cleared, stop')
                break
            if next_stage <= stage:
                logger.info(f'World boss stayed at stage {next_stage} (was {stage}), stop')
                break
            logger.info(f'World boss advanced to stage {next_stage}')

        self.ui_goto_main()
        self.delay_next_week(label='World boss next reset')
