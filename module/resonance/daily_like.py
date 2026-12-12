import re

from module.base.timer import Timer
from module.exception import GameStuckError, TaskFailed
from module.logger import logger
from module.resonance.assets import (
    DAILY_LIKE_ALL_ACTIVE, DAILY_LIKE_ALL_INACTIVE, DAILY_LIKE_RANK_1, DAILY_LIKE_RANK_2, DAILY_LIKE_RANK_3,
    DAILY_LIKE_THUMB_1, DAILY_LIKE_THUMB_2, DAILY_LIKE_THUMB_3, DAILY_LIKE_THUMB_4, LOGIN_REWARD,
)
from module.resonance.ocr import ResonanceOcr
from module.resonance.page import page_resonance_ranking
from module.resonance.resonance_ui import ResonanceUI


LIKE_QUOTA = ResonanceOcr(
    (680, 216, 713, 237), threshold=55, use_preprocess=True, alphabet='0123456789/', name='Ranking likes',
)
TOP_RANKS = (DAILY_LIKE_RANK_1, DAILY_LIKE_RANK_2, DAILY_LIKE_RANK_3)
TOP_THUMBS = (DAILY_LIKE_THUMB_1, DAILY_LIKE_THUMB_2, DAILY_LIKE_THUMB_3, DAILY_LIKE_THUMB_4)


def _parse_like_quota(text):
    """Parse `<used>/<total>` ranking like quota; return `(used, total)` or None."""
    match = re.search(r'(\d+)/(\d+)', str(text or '').strip())
    if not match:
        return None
    used, total = int(match.group(1)), int(match.group(2))
    return (used, total) if total > 0 and used <= total else None


class ResonanceDailyLike(ResonanceUI):
    def run(self):
        self._like_total = None
        self._likes_confirmed = 0
        self.ui_ensure(page_resonance_ranking, skip_first_screenshot=False)
        for rank, thumb in enumerate(TOP_THUMBS, 1):
            if self.like_rank(rank, thumb):
                break
        self.ui_goto_main()
        self.config.task_delay(server_update=True)

    def like_rank(self, rank, thumb):
        """Return True when the daily quota is exhausted."""
        settled = Timer(0.6, count=2).start()
        used_before = None
        reward_seen = False
        for _ in self.loop(timeout=12):
            self.device.stuck_record_clear()
            reward = self.appear(LOGIN_REWARD, offset=(5, 5))
            reward_seen = reward_seen or (reward and used_before is not None)
            if self.ui_additional() or reward:
                settled.reset()
                continue
            ranking = self.ui_page_appear(page_resonance_ranking, offset=(5, 5))
            if ranking and self.appear_then_click(
                DAILY_LIKE_ALL_INACTIVE, offset=(5, 5), similarity=0.90, interval=2,
            ):
                settled.reset()
                continue
            ready = (
                ranking
                and self.appear(DAILY_LIKE_ALL_ACTIVE, offset=(5, 5), similarity=0.90)
                and all(self.appear(badge, offset=(5, 5), similarity=0.88) for badge in TOP_RANKS)
            )
            if not ready:
                settled.reset()
                continue
            if not settled.reached():
                continue

            quota = LIKE_QUOTA.ocr(self.device.image)
            parsed = _parse_like_quota(quota)
            if parsed is not None:
                used, total = parsed
                self._like_total = total
                if used >= total:
                    logger.info('Resonance ranking likes: daily quota exhausted')
                    return True
            if used_before is not None and reward_seen:
                self._likes_confirmed = getattr(self, '_likes_confirmed', 0) + 1
                logger.info(f'Resonance ranking like confirmed for rank {rank}')
                limit = getattr(self, '_like_total', None)
                return bool(limit and (used_before + 1 >= limit or self._likes_confirmed >= limit))
            if parsed is None:
                continue
            if used_before is not None:
                if used > used_before:
                    self._likes_confirmed = getattr(self, '_likes_confirmed', 0) + 1
                    logger.info(f'Resonance ranking like confirmed for rank {rank}')
                    limit = getattr(self, '_like_total', None) or total
                    return bool(used >= total or self._likes_confirmed >= limit)
                continue
            if self.match_template_color(thumb, offset=(5, 5), similarity=0.90, threshold=18):
                self.device.click(thumb)
                used_before = used
                settled.reset()
                continue
            logger.info(f'Resonance ranking like unavailable for rank {rank}')
            return False

        if used_before is not None:
            self.config.task_delay(minute=10)
            raise TaskFailed(f'Resonance ranking like for rank {rank} was not confirmed')
        raise GameStuckError('Resonance all-players ranking or like quota did not settle')
