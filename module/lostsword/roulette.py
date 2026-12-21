"""领取并花完失落之剑每日轮盘次数。

流程：大厅菜单 -> 活动中心 -> 贝迪兔女郎轮盘 -> 免费一次 -> 有票就继续转，
直到票券 OCR 连续两帧为 0。每次转盘都等待「已获得道具。」弹窗并关闭它。
"""
from module.exception import TaskFailed
from module.logger import logger
from module.lostsword.assets import REWARD_POPUP_TITLE, ROULETTE_PUSH, ROULETTE_TAB
from module.lostsword.lostsword_ui import (LostswordUI,
                                          page_lostsword_activity,
                                          page_lostsword_roulette)

# 实测坐标来自 1280x720 真机截图。免费次数只读分子，票券只读右上角数字。
ROULETTE_FREE_COUNT = (850, 277, 866, 298)
ROULETTE_TICKET_COUNT = (1170, 8, 1205, 42)
ROULETTE_OCR_THRESHOLD = 180
# Keep the search in the left column as new activities move the entry vertically.
ROULETTE_TAB_OFFSET = (-12, -210, 12, 125)


class LostswordRoulette(LostswordUI):
    """领取免费轮盘并把持有的轮盘票券用完。"""

    def roulette_read_count(self, area, letter, name, *, before=None):
        """
        连续两帧读到同一个数字才返回，否则返回 None。

        Digit 在识别失败时也返回 0，所以零需要和正数一样的稳定确认。
        """
        from module.ocr.ocr import Digit

        ocr = Digit(area, letter=letter, threshold=ROULETTE_OCR_THRESHOLD,
                    name=name)
        previous = None
        stable = 0
        for _ in self.loop(timeout=3):
            if not self.appear(ROULETTE_PUSH, offset=20):  # alas-lint: allow - a transition frame means no reading yet, the loop retries without clicking
                stable = 0
                continue
            value = ocr.ocr(self.device.image)
            if isinstance(value, (list, tuple)):
                value = value[0] if value else None
            # The paid layout moves PUSH up 11px and removes the free counter.
            if area == ROULETTE_FREE_COUNT:
                paid = ROULETTE_PUSH.button[1] < 295
                if value != (0 if paid else 1):
                    stable = 0
                    continue
            if value is None or (before is not None and value >= before):
                stable = 0
                continue
            if value == previous:
                stable += 1
            else:
                previous = value
                stable = 1
            if stable >= 2:
                return value
        return None

    def roulette_spin_once(self):
        """
        转一次并处理奖励弹窗。

        Returns:
            bool: 是否出现奖励弹窗并成功回到停稳的轮盘页。
        """
        if self.appear(ROULETTE_PUSH, offset=20):
            logger.info('Roulette, spin once')
            self.tap_asset(ROULETTE_PUSH)
        else:
            logger.warning('Roulette push button not found')
            return False

        for _ in self.loop(timeout=25):
            self.device.stuck_record_clear()
            if self.appear(REWARD_POPUP_TITLE, offset=30):
                if not self.handle_reward_popup(timeout=8):
                    return False
                return self.wait_overlay_settle(ROULETTE_PUSH, timeout=8)
        logger.warning('Roulette reward popup did not appear')
        return False

    def roulette_fail(self, message):
        """标记本次失败并抛给调度器重试。"""
        logger.warning(message)
        self.config.task_delay(success=False)
        raise TaskFailed(message)

    def run(self):
        logger.hr('Daily roulette', level=2)
        self.ui_goto(page_lostsword_activity)
        clicked = False
        for image in self.loop(timeout=8):
            self.device.stuck_record_clear()
            if self.ui_page_appear(page_lostsword_roulette):
                break
            if not clicked and ROULETTE_TAB.match(image, offset=ROULETTE_TAB_OFFSET):
                self.tap_asset(ROULETTE_TAB)
                clicked = True
        else:
            self.roulette_fail('Roulette page did not open' if clicked else 'Roulette tab not found')

        free = self.roulette_read_count(ROULETTE_FREE_COUNT, (235, 235, 235),
                                        'ROULETTE_FREE_COUNT')
        if free is None:
            self.roulette_fail('Could not read roulette free spins')
        if free:
            if not self.roulette_spin_once():
                self.roulette_fail('Roulette free spin did not complete')

        tickets = self.roulette_read_count(ROULETTE_TICKET_COUNT, (240, 230, 210),
                                           'ROULETTE_TICKET_COUNT')
        if tickets is None:
            self.roulette_fail('Could not read roulette tickets')
        logger.info(f'Roulette tickets: {tickets}')

        while tickets:
            if not self.roulette_spin_once():
                self.roulette_fail('Roulette paid spin did not complete')
            remaining = self.roulette_read_count(
                ROULETTE_TICKET_COUNT, (240, 230, 210), 'ROULETTE_TICKET_COUNT', before=tickets)
            if remaining is None:
                self.roulette_fail(f'Could not verify a decrease from {tickets} roulette tickets after spin')
            if remaining >= tickets:
                self.roulette_fail(
                    f'Roulette tickets did not decrease: {tickets} -> {remaining}')
            tickets = remaining
            logger.info(f'Roulette tickets left: {tickets}')

        self.ui_goto_main()
        self.config.task_delay(server_update=True)
