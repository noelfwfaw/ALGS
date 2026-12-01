"""好友列表的一键收发。

Flow observed in game:

    page_main -- 菜单「好友」 --> page_friend
    page_friend -- 一键收发 --> 已获得道具。弹窗
    page_friend -- 一键收发成功（横幅） --> page_friend
    page_friend -- 右上角 X --> page_main

The button sends and receives every available friendship point in one go. The
button keeps its shape after the action, and the red badge on its corner may
disappear, so the task clicks it once and retries once if the click was
swallowed. The reward popup is the positive proof that something was claimed;
the 「一键收发成功」 banner is transient and is not used as a check.
"""

from module.logger import logger
from module.lostsword.assets import FRIEND_BTN_CLAIM, REWARD_POPUP_TITLE
from module.lostsword.lostsword_ui import LostswordUI, page_friend


class LostswordFriend(LostswordUI):
    """
    Send and receive all available friendship points.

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
        logger.hr('Friend claim', level=1)
        self.ui_ensure(page_friend)
        claimed = self.friend_claim_all()
        logger.info(f'Friend claim finished, {claimed} reward popup(s)')
        self.ui_goto_main()
        self.config.task_delay(server_update=True)

    def friend_claim_all(self, max_click=2):
        """
        Press 一键收发 and dismiss its reward popup.

        The first click is routinely swallowed while the friend list fades in.
        A second click is safe: when there is nothing left to send or receive
        the game simply ignores it, so no extra points are spent.

        Args:
            max_click (int): Safety limit.

        Returns:
            int: How many reward popups were handled.
        """
        claimed = 0
        for attempt in range(max_click):
            self.interval_clear(FRIEND_BTN_CLAIM)
            if self.appear_then_click(FRIEND_BTN_CLAIM, offset=30, interval=3):
                logger.info('Click 一键收发')
            else:
                logger.warning('Friend claim button not found')
                break

            if self.wait_until_appear(REWARD_POPUP_TITLE, offset=30, timeout=6):
                if not self.handle_reward_popup():
                    logger.warning('Friend reward popup did not close')
                    break
                claimed += 1
                # The popup is dismissed on the friend page, but the list can
                # repaint while it fades; re-ensure before the next click.
                self.ui_ensure(page_friend)
                continue

            # No popup means either nothing was left or the click was lost.
            # Wait for the page to settle and try once more; the second click is
            # harmless when the first one already did the work.
            self.wait_until_still(FRIEND_BTN_CLAIM.area, timeout=3)
            if attempt == 0:
                logger.info('No friend reward popup, retry once')
                continue
            logger.info('No friend reward popup, stop')
            break

        return claimed
