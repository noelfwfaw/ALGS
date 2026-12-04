"""
每日结算领取 (Brown Dust II, 原「经营管理」)。

Flow measured on the real device (2026-12-03, screenshots in `screenshots/browndust/`):

    page_main    --左侧竖栏第 2 行「每日结算」图标-->  page_manager (每日结算全屏页)
    page_manager 右下「一键进行」------------------>  REWARD 结算页（「获得N种」）
                                                        --点底部空白--> 回到 page_manager
    page_manager 结算完毕后「一键进行」变灰、数字归 0
    page_manager --左上角返回箭头------------------->  page_main

测量记录：
1. **整块改成了全屏页面**（`page_manager`，检查点 `MANAGER_TITLE` 左上角「每日结算」），
   不再是盖在大厅上的弹窗；返回走统一左上角箭头 `MANAGER_BACK`。
2. **亮不亮才是"还有没有东西可结算"的唯一判据**，跟邮箱「全部领取」、任务「全部获得」
   同一套做法：`MANAGER_CLAIM`（「一键进行」）文字模板在可点态（`1.000`）和灰态
   （`0.952`）都能匹配；而 `luma > 200` 像素数在可点态实测 `1163`，灰态 `0`。
3. **REWARD 结算页会透过半透明遮罩命中 `MANAGER_TITLE`**（实测 `0.992`），因此
   `BrowndustUI.ui_page_appear()` 需配合 `ui_reward_clean()` 使用。
"""
from module.base.button import Button
from module.base.timer import Timer
from module.browndust.assets import HUNT_REWARD, MANAGER_CLAIM
from module.browndust.browndust_ui import (BROWNDUST_CLAIM_SETTLE,
                                           BrowndustUI, page_manager)
from module.logger import logger

# 「一键进行」可不可点。实测可点 1163 个 luma>200 的像素，领完 0。
MANAGER_CLAIM_LUMA = 200
MANAGER_CLAIM_PIXELS = 100

# 结算页的点击点：底部「点击画面即可返回。」下方空白带。
MANAGER_REWARD_TAP = Button(area=(600, 660, 640, 700), color=(0, 0, 0),  # alas-lint: allow - the reward screen says 点击画面即可返回, there is no button to match
                            button=(620, 680, 620, 680), name='MANAGER_REWARD_TAP')

# 刚进页面时等「一键进行」画出来的时限。
MANAGER_BUTTON_TIMEOUT = 5
# 点「一键进行」到结算页出现。
MANAGER_REWARD_TIMEOUT = 15
# 结算页节流间隔，避免被判连点。
MANAGER_TAP_INTERVAL = 2
# 结算页点掉之后等回「每日结算」页。
MANAGER_RESULT_TIMEOUT = 30
# 正常一次就结算完（按钮变灰），多给两次防点被动画吞掉。
MANAGER_CLAIM_TRIES = 3


class BrowndustManager(BrowndustUI):
    """
    Claim everything via 「一键进行」 on the 每日结算 page.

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
        self.ui_goto(page_manager)
        claimed = self.manager_claim_all()
        logger.info(f'[Manager claimed] {claimed}')
        self.ui_goto_main()
        self.config.task_delay(server_update=True)

    def manager_claim_available(self):
        """
        Whether 「一键进行」 is drawn in its enabled (bright) state.

        Returns:
            bool: True if there is something to claim.
        """
        if self.appear(MANAGER_CLAIM, offset=(20, 20)):
            return self.ui_bright_settled(MANAGER_CLAIM, MANAGER_CLAIM_LUMA,
                                          MANAGER_CLAIM_PIXELS,
                                          timeout=BROWNDUST_CLAIM_SETTLE)
        return False

    def manager_claim_all(self):
        """
        Press 「一键进行」 until the button turns grey.

        Pages:
            in: page_manager
            out: page_manager

        Returns:
            int: How many batches went through.
        """
        if not self.wait_until_appear(MANAGER_CLAIM, offset=(20, 20),
                                      timeout=MANAGER_BUTTON_TIMEOUT):
            logger.warning('The 一键进行 button did not appear')
            return 0

        claimed = 0
        pressed = False
        for i in range(MANAGER_CLAIM_TRIES):
            if not self.manager_claim_available():
                break
            pressed = True
            logger.info(f'Claim all in 每日结算 ({i + 1})')
            self.device.click(MANAGER_CLAIM)  # alas-lint: allow - the button being bright is checked right above, and the reward screen below is the proof it took
            claimed += 1
            if not self.manager_close_reward():
                logger.warning('The claim did not come back to 每日结算')
                break

        if not claimed and not pressed:
            logger.info('Nothing to claim in 每日结算')
        return claimed

    def manager_close_reward(self):
        """
        Dismiss the REWARD screen and wait until 每日结算 is back cleanly.

        Pages:
            in: page_manager (reward screen opening)
            out: page_manager

        Returns:
            bool: If 每日结算 is back.
        """
        if not self.wait_until_appear(HUNT_REWARD, offset=(20, 20),
                                      timeout=MANAGER_REWARD_TIMEOUT, settle=2):
            if self.ui_page_appear(page_manager, offset=(20, 20)):
                logger.info('No reward screen, 每日结算 refreshed itself')
                return True
            logger.warning('Neither the reward screen nor 每日结算 came back')
            return False

        tap = Timer(MANAGER_TAP_INTERVAL).start()
        for _ in self.loop(timeout=MANAGER_RESULT_TIMEOUT):
            if self.appear(HUNT_REWARD, offset=(20, 20)):
                if tap.reached():
                    tap.reset()
                    logger.info('Reward screen, tap to go back')
                    self.device.click(MANAGER_REWARD_TAP)  # alas-lint: allow - the reward screen has no button, it says 点击画面即可返回
                continue
            if self.ui_page_appear(page_manager, offset=(20, 20)):
                return True

        logger.warning('The reward screen did not go away')
        return False
