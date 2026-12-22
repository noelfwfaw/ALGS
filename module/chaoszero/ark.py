"""方舟都市的三个每日动作：政策室批政策、咖啡廳点餐、諾諾商店扫货。

页面链（2026-10-30 实机量的，1280x720）：

    主界面右侧竖排菜单第五项「方舟都市」(1215, 386)
        → 方舟都市：底部一条横排入口
            政策室 (295, 605) / 星光食堂 / 庭院咖啡廳 (583, 605) /
            治療中心 / 研究設施 / 諾諾商店
        → 政策室（2026-11-08 改版后先过一道「災難修復作戰」）：
            政策批完、倒數归零后先弹一张结算图（右下紫色「確認」，和战斗结算是
            同一枚按钮，模板 RESULT_CONFIRM 判得上，启动循环已经点得掉）→ 回
            方舟都市。这张结算图也会**在批准页中间**弹出来（批掉最后一份时倒數
            正好归零，2026-11-13 09:14 实测），所以 `policy_stamp()`、
            `policy_open()`、`ark_back_to_city()`、`ark_enter()` 里都就地按
            「確認」把它关掉，否则返回键按不动、印章也拖不动，整段卡死。
            **此时再进政策室看到的不是卡叠，而是「目標設定」页**：
            三份作戰目標卡 → 选一份 → 右下「目標設定完成」变蓝 → 作战副官页
            → 左下「自動配置」→ 右下「完成」→ 才回到卡叠首页
        → 政策室首页：左边四项都市指数，右边一叠政策卡，底部
            「需要討論的政策 8/8」或「政策招募公告中 04:57:43 5/8」
        → 点卡片堆 (950, 360) → 批准页：左右两份政策文件 + 中间一枚金印章，
            底部「請拖曳印章到文件上以完成批准」
        → 把印章从底座 (958, 600) 拖到某一份文件上 → 该份文件亮起并预览
            都市指数的变化 → 点一下画面 → 直接翻到下一份政策
        → 咖啡廳：右下角「點餐」(1088, 634) → 菜單面板（內用 +120 體力 /
            外帶 +1 埃忒耳充電貨幣）→ 选中一项「點餐」变蓝 → 点 (940, 628)
            → 冲咖啡的过场（右上「跳過」）→「獲得道具」→ 点一下关掉
        → 諾諾商店：底部横排最右「諾諾商店」(980, 620) → 三列网格的商品页
            （2026-11-08 实测 5 行 11 件，一屏只放两行，要往下滚）→ 点一张卡
            弹商品窗 → 带数量选择的先按「MAX」买满限量 →「購買」→「獲得道具」
            → 点面板外的空白关掉

**批准一份政策会消耗一天**：左上「倒數 25 天」在盖章后变成 24。倒數就是作戰的
評估計時，所以批得越多、評估來得越快。配置里 `PolicyTimes = 0` 表示"把卡叠里
待批的都用完"。

咖啡廳的「今天还能不能点」只看右下「點餐」按钮右上角那枚角标，不试点：
红菱形 = 还有次数（page_2 实测红色像素 4.8%），橙色圆底白勾 = 今天已经点过
（红色 0%、橙色 5.2%）。两种状态下按钮本身都能匹配上（CAFE_ORDER 0.911 /
1.000），所以旧版"点一下看菜单弹不弹"的写法等于先盲点了一次。

流程固定为：进咖啡廳 → 等角标明确（橙勾就直接退出去諾諾商店）→ 红菱形才按
「點餐」→ 选「內用」→ 确认 → 过场与「獲得道具」→ 回到咖啡廳再判一次角标。
这一次是**退出检测**：橙勾出现才算这次点餐真的用掉了；之后点左上返回键回
方舟都市，主流程接着进諾諾商店。
"""

import cv2
import numpy as np

from module.base.timer import Timer
from module.chaoszero.assets import (ARK_TITLE, ARK_WAR_AUTO, ARK_WAR_TARGET, CAFE_DINEIN,
                                     CAFE_ORDER, LOBBY_ARK, POLICY_EMPTY,
                                     POLICY_STAMP, POLICY_TITLE, RESULT_CONFIRM, REWARD_HINT,
                                     SHOP_CLOSE, SHOP_COIN, SHOP_LOCK, SHOP_MAX, SHOP_SOLD,
                                     SHOP_TITLE)
from module.chaoszero.chaoszero_ui import CHAOSZERO_BACK, ChaoszeroUI
from module.chaoszero.page import page_cafe, page_main
from module.config.utils import get_server_last_update
from module.exception import GameStuckError, TaskFailed
from module.logger import logger

# 主界面右侧竖排菜单第五项「方舟都市」的图标中心。
ARK_ENTRY = (1215, 386)
# 主界面的闲置态：停手二十秒后整个 UI 会收起来只剩一张全屏立绘，这时**第一下
# 点击只负责把界面叫醒**，而且不能点在人物身上（那会进入对话互动，界面继续不
# 响应）。这一下点画面顶部中间，那里永远是空的。
ARK_WAKE = (640, 96)

# 方舟都市底部那排入口。
ARK_POLICY = (295, 605)
ARK_CAFE = (583, 605)
ARK_SHOP = (980, 620)

# 政策室。
POLICY_CARDS = (950, 360)          # 首页那叠政策卡
POLICY_STAMP_GRAB = (958, 600)     # 印章底座（拖动的起点）
POLICY_PAPER_LEFT = (720, 300)     # 左边文件
POLICY_PAPER_RIGHT = (1090, 300)   # 右边文件
# 印章底座那一块：印章还在座上时是亮的（实测亮像素 64%、均值 190），拖走以后
# 只剩深色的台面（亮像素 0.1%、均值 50）。这是"这一份盖没盖"的唯一可靠判据 ——
# 底部那行「請拖曳印章…」在盖完之后**仍然在**，拿它判会一路绿灯。
POLICY_STAMP_BASE = (900, 555, 1025, 655)
POLICY_STAMP_PIXELS = 3000

# 批准页左右两份文件的「纸面」范围，奖励图标就排在里面第一列。
POLICY_LEFT_CARD = (645, 130, 875, 480)
POLICY_RIGHT_CARD = (975, 130, 1250, 480)
# 奖励图标方块的大小（实测 47x47）。索引箭头太小、文字太扁，都落不进这个范围。
POLICY_ICON_MIN = 34
POLICY_ICON_MAX = 62
# 一次最多批几份，防止"全批"在某个判据失灵时空转。
POLICY_MAX_PER_RUN = 10

# 災難修復作戰的「目標設定」（政策批完、倒數归零后必过的一道）。
# 三份目標卡的点击点：卡片一排三张，卡面中部是空白的。
ARK_WAR_CARDS = ((237, 400), (656, 400), (1072, 400))
# 右下那枚「目標設定完成」/「完成」：没选中时是灰白（蓝像素 0%），选中后整枚变蓝
# （实测 83.8%；部分蓝色渐变区域的 B 通道在 155~199 之间，不能写死 B > 200）。
ARK_WAR_OK_POINT = (1046, 676)
ARK_WAR_OK_AREA = (854, 655, 1240, 700)
ARK_WAR_OK_BLUE = 0.4

# 咖啡廳。菜單打開时点「內用」卡片中心（spec 框 740,246-843,340），
# 卡片任意位置都能选中，取中心是为了转场时也不落到卡片外。
CAFE_DINEIN_POINT = (791, 293)
CAFE_CONFIRM = (940, 628)          # 菜單底部的「點餐」
# 菜单底部那枚「點餐」：没选东西时是灰白（均值 158,158,158，橙色像素 0%），选中
# 「內用」以后整枚变橙（实测均值 240,134,61，橙色像素 88.8%）。用它判"选没选中"。
# 2026-11-04 之前这里判的是**蓝色** —— 旧版菜单确实是变蓝，改版后整枚变橙，
# 于是一直判"没选中"，`cafe_order()` 在 20 秒里对着「內用」连点了 100 次。
CAFE_CONFIRM_AREA = (830, 615, 1050, 645)
CAFE_CONFIRM_ORANGE = 0.4
# 只取按钮右上角，避免场景背景稀释动画中的小角标。
CAFE_ORDER_BADGE = (1218, 612, 1247, 641)
CAFE_ORDER_BADGE_RATIO = 0.05

# 页面切换一律按状态机走：入口/返回箭头还在就每帧再点，目标页判据一命中就
# 退出。不要用固定重试间隔——转场 2~3 秒，等 N 秒再点要么在转场里多点一次，
# 要么把被吃掉的点击白等过去（2026-11-11 真机日志）。

# 諾諾商店。三列网格、一屏两行六格，商品从上往下排；买掉一件后面的会往上顶，
# 所以每买一件就从头重新扫，不记位置。
SHOP_CELLS = ((637, 225), (881, 225), (1124, 225),
              (637, 537), (881, 537), (1124, 537))
# 每格按中心裁一块找「單元幣」的图标。这个图标跟着商品一起走位，所以不能用
# 固定屏幕坐标的 appear()，只能在每格范围内滑窗匹配。
SHOP_CELL_HALF = (110, 140)
SHOP_COIN_SIMILARITY = 0.85
# 弹窗右下那枚「購買」：亮橙色能买（实测橙色占比 57.6%），灰掉的不能买（0%）。
SHOP_BUY_AREA = (860, 530, 1090, 580)
SHOP_BUY_POINT = (975, 554)
SHOP_BUY_ORANGE = 0.3
# 「MAX」药丸只在带数量选择的弹窗里出现。可按时是白的（均值 242.8），买满后
# 变灰（188.6）——用这个判断"这一件已经点到上限了没有"，比等数字栏变化可靠：
# 数字栏在弹窗滑入时也会变，会误判成已经点中。
SHOP_MAX_POINT = (550, 556)
SHOP_MAX_AREA = (472, 536, 628, 576)
SHOP_MAX_MEAN = 215
# 「獲得道具」窗口：白色面板会吃掉点击，只有点面板外的空白才关得掉。
# 面板下边缘约 y=495，「點擊畫面可關閉視窗」在 655~690，这一枪打在中间的背景上。
SHOP_REWARD_CLOSE = (640, 600)
# 一屏最多六件，买掉一件就重扫，留点余量防止判据失灵时空转。
SHOP_MAX_PER_RUN = 12
# 商品列表纵向滚动：一屏只放两行，往下还有三行（2026-11-08 实测 5 行 11 件）。
# 行距 312px，拖拽和滚动是 1:1、没有惯性（拖 400px 就滚 400px），所以每次精确拖
# 一行，固定格心就一直对得上；滚到底时列表被夹住，也正好是行距的整数倍。
SHOP_SCROLL_FROM = (900, 600)
SHOP_SCROLL_TO = (900, 288)
SHOP_SCROLL_AREA = (520, 80, 1260, 700)
SHOP_SCROLL_PAGES = 6
# 没有库存的卡盖着「售罄」，没解锁的盖着「鎖定」。两种都点不出可买的弹窗，硬点
# 只能等满十秒超时，所以先认出来跳过（这两枚模板在普通卡上最高只到 0.33）。
SHOP_CELL_MARK = 0.65
# 列表末尾空着的那格点下去什么都不会开，只能干等十秒。卡片上总有白字（名、价、
# 限购），空位没有任何亮点 —— 用亮度上限一眼就能分出来（实测空位最高 148）。
SHOP_CELL_LIGHT = 180
# 持有量已经到上限的商品（例：特殊安全單元碼 7/3），「購買」永远是灰的，买不掉。
# 一次运行里记住它，后面再扫到就直接跳过 —— 否则每买掉一件、它往上顶一格，
# 都会被重新点开、等十秒、再关掉。记的是**卡面**不是格子：买掉别的商品后它换格。
# 同一张卡换格后逐像素一致，10px 的余量留给拖拽的亚像素误差；不同商品之间
# 卡面差得远（同款同价才会撞上，而那种商品牌面本来就该一起跳过）。
SHOP_CAPPED_SIMILARITY = 0.9
SHOP_CAPPED_OFFSET = 10


class ChaoszeroArk(ChaoszeroUI):
    """方舟都市 —— 政策室批政策 + 咖啡廳领体力 + 諾諾商店扫货。"""

    # ---------------------------------------------------------------- 页面判据

    def ark_appear(self):
        """Returns: bool: 在方舟都市首页。"""
        return bool(self.appear(ARK_TITLE, offset=(20, 20)))

    def policy_appear(self):
        """Returns: bool: 在政策室里（首页和批准页都算）。"""
        return bool(self.appear(POLICY_TITLE, offset=(20, 20)))

    def approval_appear(self):
        """Returns: bool: 在政策批准页（两份文件 + 印章）。"""
        return bool(self.appear(POLICY_STAMP, offset=(20, 20)))

    def war_target_appear(self):
        """Returns: bool: 在災難修復作戰的「目標設定」页（三份作戰目標卡）。"""
        return bool(self.appear(ARK_WAR_TARGET, offset=(20, 20)))

    def war_team_appear(self):
        """Returns: bool: 在災難修復作戰的「作戰副官」页（三个空槽 + 自動配置）。"""
        return bool(self.appear(ARK_WAR_AUTO, offset=(20, 20)))

    def war_result_appear(self):
        """Returns: bool: 在災難修復作戰的评估结算页（右下紫色「確認」）。"""
        return bool(self.appear(RESULT_CONFIRM, offset=(20, 20)))

    def war_result_close(self, timeout=20):
        """
        Press 確認 on the 災難修復作戰 result page and wait for it to leave.

        批掉最后一份政策时，作戰的倒數可能正好归零：游戏不抖卡叠，直接把
        「完成XXX」的评估结算页顶上来（实测 2026-11-13 09:14，三项指数没达标
        也照样结算）。这一屏上返回键是死的、印章也拖不动，只有右下那颗紫色
        「確認」能走 —— 和启动循环里用的是同一枚模板（匹配 0.99）。

        Pages:
            in: 災難修復作戰结算页
            out: 方舟都市

        Args:
            timeout (int): Seconds to wait for the page to go.

        Returns:
            bool: If the result page is gone.
        """
        logger.info('災難修復作戰 result, press 確認')
        if self.appear(RESULT_CONFIRM, offset=(20, 20)):
            self.device.click(RESULT_CONFIRM)
            if self.wait_until_disappear(RESULT_CONFIRM, offset=(20, 20), timeout=timeout, settle=2):
                return True
            logger.warning('The 災難修復作戰 result page did not close')
            return False
        logger.warning('The result page is already gone')
        return True

    def ui_war_ok_ready(self):
        """
        Whether 目標設定完成 / 完成 has turned blue, i.e. it is pressable.

        Returns:
            bool: If the button is active.
        """
        image = self.image_crop(ARK_WAR_OK_AREA).astype(int)
        r, b = image[:, :, 0], image[:, :, 2]
        blue = np.count_nonzero((b > 150) & (r < 120) & (b - r > 60))
        return bool(blue > ARK_WAR_OK_BLUE * image.shape[0] * image.shape[1])

    def war_ok_wait(self, timeout=15):
        """
        Wait until the bottom right button turns blue.

        Args:
            timeout (int): Seconds.

        Returns:
            bool: If the button is active.
        """
        timeout = Timer(timeout, count=3).start()
        for _ in self.loop(timeout=timeout):
            if self.ui_war_ok_ready():
                return True
        else:
            return False

    def cafe_menu_appear(self):
        """Returns: bool: 咖啡廳的菜單面板开着。"""
        return bool(self.appear(CAFE_DINEIN, offset=(20, 20)))

    def ui_stamp_ready(self):
        """
        Whether the stamp is still sitting on its stand.

        True means the current proposal has NOT been stamped yet.

        Returns:
            bool: If the stand still holds the stamp.
        """
        image = self.image_crop(POLICY_STAMP_BASE)
        return bool(np.count_nonzero(image.mean(axis=2) > 150) > POLICY_STAMP_PIXELS)

    def ui_cafe_confirm_ready(self):
        """
        Whether the menu's 點餐 button has gone orange, i.e. a dish is selected.

        Returns:
            bool: If the button is active.
        """
        image = self.image_crop(CAFE_CONFIRM_AREA).astype(int)
        r, g, b = image[:, :, 0], image[:, :, 1], image[:, :, 2]
        orange = np.count_nonzero((r > 200) & (g > 90) & (g < 180) & (b < 110))
        return bool(orange > CAFE_CONFIRM_ORANGE * image.shape[0] * image.shape[1])

    def cafe_order_state(self):
        """Read the order badge once the cafe and its order button are visible."""
        if self.ui_page_appear(page_cafe, offset=(20, 20)) and self.appear(CAFE_ORDER, offset=(20, 20)):
            r, g, b = self.image_crop(CAFE_ORDER_BADGE).transpose(2, 0, 1)
            if np.mean((r > 170) & (g < 100) & (b < 110)) > CAFE_ORDER_BADGE_RATIO:
                return 'available'
            if np.mean((r > 190) & (g > 130) & (g < 200) & (b < 120)) > CAFE_ORDER_BADGE_RATIO:
                return 'ordered'

    # ---------------------------------------------------------------- 走去方舟都市

    def ark_enter(self, timeout=90):
        """
        Walk the lobby into 方舟都市.

        The lobby collapses its whole UI after ~20 seconds without input. The
        first tap on the idle artwork only wakes it up, and if that tap lands on
        the character it starts a chat instead and the menu stays dead — so the
        wake tap goes to the empty top of the screen, and the menu entry is only
        pressed once `LOBBY_ARK` is actually visible.

        Pages:
            in: page_main
            out: 方舟都市

        Args:
            timeout (int): Seconds.

        Returns:
            bool: If 方舟都市 is open.
        """
        timeout = Timer(timeout, count=3).start()

        for _ in self.loop(timeout=timeout):
            if self.ark_appear():
                logger.info('At 方舟都市')
                return True

            if self.ui_additional():
                continue

            # 上一个任务可能把游戏停在災難修復作戰的结算页（那一屏没有入口，
            # 返回键也不管用）。认出它就按「確認」出去，别去点唤醒点。
            if self.war_result_appear():
                self.war_result_close()
                continue

            # 状态机：入口还在就再点一次，页面一换下一帧就退出。不设固定重试
            # 间隔——转场要 2~3 秒，等 N 秒再点要么在转场里多点一次，要么把
            # 被吃掉的点击白等过去。
            self.device.click_record_clear()

            if self.appear(LOBBY_ARK, offset=(20, 20)):
                logger.debug('Lobby, open 方舟都市')
                self.tap_point(*ARK_ENTRY)
            else:
                logger.debug('Lobby is idle, tap the top to wake the UI up')
                self.tap_point(*ARK_WAKE)
        else:
            logger.warning('Can not open 方舟都市')
            return False

    # ---------------------------------------------------------------- 政策室

    def policy_card_rewards(self, area):
        """
        Count the *extra* rewards printed on one proposal.

        每份政策都必带一条「獲得N個政策點數」，所以"图标数 - 1"就是额外奖励的条数。
        奖励图标是纸面上唯一那种 47x47 的彩色圆角方块 —— 都市指数的箭头只有十几
        像素高，文字更扁，都落不进这个尺寸范围，所以用连通域数就行，**不需要认识
        具体是什么道具**。这也是为什么它天生适配以后新加的奖励种类。

        Args:
            area (tuple): 这张卡的纸面范围。

        Returns:
            tuple: (额外奖励条数, 图标总数)
        """
        image = self.image_crop(area).astype(int)
        high = image.max(axis=2)
        low = image.min(axis=2)
        mask = (((high - low) > 55) & (high > 50)).astype(np.uint8)
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)

        icons = 0
        for index in range(1, count):
            _, _, width, height, size = stats[index]
            if POLICY_ICON_MIN <= width <= POLICY_ICON_MAX \
                    and POLICY_ICON_MIN <= height <= POLICY_ICON_MAX and size > 500:
                icons += 1
        return max(0, icons - 1), icons

    def policy_pick(self):
        """
        Choose the proposal with more extra rewards.

        「政策點數不重要」，所以只比额外奖励的条数；一样多就盖左边（或听配置）。

        Returns:
            str: 'left' or 'right'.
        """
        left_extra, left_icons = self.policy_card_rewards(POLICY_LEFT_CARD)
        right_extra, right_icons = self.policy_card_rewards(POLICY_RIGHT_CARD)
        logger.info(f'Reward icons: left {left_icons} ({left_extra} extra), '
                    f'right {right_icons} ({right_extra} extra)')

        if right_extra > left_extra:
            logger.info('The right proposal gives more')
            return 'right'
        if left_extra > right_extra:
            logger.info('The left proposal gives more')
            return 'left'
        logger.info('Same reward count, keep it simple')
        return 'left'

    def war_set(self):
        """
        Walk 目標設定 → 作戰副官 → 政策室首页.

        三份目標卡的奖励图标都是 4 个（C/B/A/S），数不出条数差别；门槛从左到右
        是 185/190/195，所以直接选门槛最低的最左那份。副官丢给「自動配置」。

        Pages:
            in: 目標設定页 | 作戰副官页
            out: 政策室首页

        Returns:
            bool: If the proposal deck is back.
        """
        if not self.war_team_appear():
            if not self.war_target_appear():
                logger.warning('Not at the 災難修復作戰 page')
                return False

            logger.info('災難修復作戰, pick the first target')
            # 卡页是滑进来的，第一下点击常被转场吃掉；以「目標設定完成」变蓝为
            # 证据重试，卡已经选中时这个循环一次都不点就出来了。
            timeout = Timer(20, count=2).start()
            press = Timer(2, count=2)
            for _ in self.loop(timeout=timeout):
                if self.ui_war_ok_ready():
                    break
                if press.reached():
                    press.reset()
                    self.device.click_record_clear()
                    self.tap_point(*ARK_WAR_CARDS[0])
            else:
                logger.warning('目標設定完成 did not turn active')
                return False

            logger.info('Press 目標設定完成')
            self.device.click_record_clear()
            self.tap_point(*ARK_WAR_OK_POINT)

            timeout = Timer(25, count=2).start()
            press = Timer(3, count=2).start()
            settled = 0
            for _ in self.loop(timeout=timeout):
                if self.war_team_appear():
                    settled += 1
                    if settled >= 2:
                        break
                else:
                    settled = 0
                    if press.reached() and self.war_target_appear():
                        press.reset()
                        self.device.click_record_clear()
                        if self.ui_war_ok_ready():
                            logger.info('Retry 目標設定完成')
                            self.tap_point(*ARK_WAR_OK_POINT)
                        else:
                            self.tap_point(*ARK_WAR_CARDS[0])
            else:
                logger.warning('The 作戰副官 page did not open')
                return False
        elif not self.wait_until_appear(ARK_WAR_AUTO, offset=(20, 20), timeout=5, settle=2):
            logger.warning('The 作戰副官 page did not open')
            return False

        logger.info('Press 自動配置')
        timeout = Timer(15, count=3).start()
        press = Timer(3, count=2)
        first_click = True
        for _ in self.loop(timeout=timeout):
            if self.ui_war_ok_ready():
                break
            if self.appear(ARK_WAR_AUTO, offset=(20, 20)) and press.reached():
                press.reset()
                self.device.click_record_clear()
                if not first_click:
                    logger.info('Retry 自動配置')
                first_click = False
                self.device.click(ARK_WAR_AUTO)
        else:
            logger.warning('完成 did not turn active')
            return False

        # 点「完成」后要等卡叠回来；「完成」还亮着就说明这一下没吃住，隔 4 秒补点。
        logger.info('Press 完成')
        self.device.click_record_clear()
        self.tap_point(*ARK_WAR_OK_POINT)

        timeout = Timer(30, count=2).start()
        press = Timer(4, count=2).start()
        for _ in self.loop(timeout=timeout):
            if self.appear(POLICY_TITLE, offset=(20, 20)):
                logger.info('Target set, back at 政策室')
                return True
            if press.reached() and self.war_team_appear() and self.ui_war_ok_ready():
                press.reset()
                self.device.click_record_clear()
                self.tap_point(*ARK_WAR_OK_POINT)
        else:
            logger.warning('Did not get back to 政策室 after setting the target')
            return False

    def policy_open(self, timeout=45):
        """
        Walk from 方舟都市 (or 政策室 首页) to the approval screen.

        Pages:
            in: 方舟都市 | 政策室（首页）
            out: 批准页

        Args:
            timeout (int): Seconds.

        Returns:
            bool: If the approval screen is up.
        """
        timeout = Timer(timeout, count=3).start()

        for _ in self.loop(timeout=timeout):
            if self.approval_appear():
                if self.ui_stamp_ready():
                    return True
                continue
            if self.ui_additional():
                continue

            # 作戰结算页：批掉最后一份时倒數归零会直接弹出来。不接这一支，
            # 45 秒里只会对着结算画面点卡叠，最后报「批准页没打开」。
            if self.war_result_appear():
                if not self.war_result_close():
                    return False
                timeout.reset()
                continue

            # 政策室首页右边那个空槽写着「新增政策」= 今天没有待批的了，
            # 不用再等 45 秒的「打不开」。
            if self.appear(POLICY_EMPTY, offset=(20, 20)):
                logger.info('The deck is empty')
                return False

            # 作戰剛評估算完的那一次，进政策室先落在「目標設定」页，卡叠要等
            # 设完目标才看得到。少了这一支，45 秒里只会对着卡面点 (950, 360)，
            # 最后报「批准页没打开」，卡叠里待批的几份一份也批不掉。
            if self.war_target_appear() or self.war_team_appear():
                logger.info('災難修復作戰 waits for a new target')
                if not self.war_set():
                    return False
                timeout.reset()
                continue

            if self.policy_appear() and self.get_interval_timer('policy_cards', 2).reached_and_reset():
                self.tap_point(*POLICY_CARDS)
            elif self.ark_appear() and self.get_interval_timer('ark_policy', 2).reached_and_reset():
                self.tap_point(*ARK_POLICY)
        else:
            logger.warning('The approval screen did not open')
            return False

    def policy_stamp(self, timeout=60):
        """
        Drag the stamp onto one of the two proposals and walk to the next one.

        The stamp lands on the document and stays there; one more tap then flips
        to the following proposal with the stamp back on its stand. So the whole
        step is "drag, then tap until the stamp is back on its stand".

        Pages:
            in: 批准页（印章在座上）
            out: 批准页（下一份，印章在座上）

        Args:
            timeout (int): Seconds.

        Returns:
            bool: If one proposal was approved.
        """
        # 批准页滑进来时模板判据会提前放行，奖励图标要在完全画好的帧上数。
        if not self.wait_until_appear(POLICY_STAMP, offset=(20, 20), timeout=5, settle=2):
            return False
        if not self.ui_stamp_ready():
            return False

        side = self.config.ChaoszeroArk_PolicySide
        if side not in ('left', 'right'):
            side = self.policy_pick()
        target = POLICY_PAPER_RIGHT if side == 'right' else POLICY_PAPER_LEFT
        logger.info(f'Stamp the {side} proposal')

        self.device.drag(POLICY_STAMP_GRAB, target,
                         point_random=(0, 0, 0, 0), hold_duration=0.4)

        # 拖动本身会被转场吃掉（实测同一个点时有成功时有失败），离座才是证据。
        moved = Timer(6, count=3).start()
        while not moved.reached():
            self.device.screenshot()
            self.device.stuck_record_clear()
            if not self.ui_stamp_ready():
                break
        else:
            logger.warning('The stamp did not leave its stand')
            return False

        timeout = Timer(timeout, count=3).start()
        for _ in self.loop(timeout=timeout):
            self.device.stuck_record_clear()
            if self.ui_additional():
                continue
            if self.approval_appear() and self.ui_stamp_ready():
                logger.info('Proposal approved')
                return True
            # 批掉最后一份会直接回政策室首页，右边那个空槽写着「新增政策」。
            # 少了这一支，循环会一直点画面正中，最后撞上 12 次点击上限。
            if self.appear(POLICY_EMPTY, offset=(20, 20)):
                logger.info('Proposal approved, the deck is empty now')
                return True
            # 最后一份批完正好撞上倒數归零：游戏跳到作戰结算页，印章自然
            # 不会回座。这一份已经批进去了，关掉结算页当成功返回，下一轮
            # `policy_open()` 会先给新作戰设目标。
            if self.war_result_appear():
                if not self.war_result_close():
                    return False
                logger.info('Proposal approved, the operation was evaluated')
                return True
        else:
            logger.warning('The stamp never came back to its stand')
            return False

    def policy_run(self, times):
        """
        Approve proposals — `times` of them, or every one the deck offers.

        仅在确认卡叠为空时提前结束，打不开则按失败间隔重试。
        第一份给足时间，后面几份缩到 20 秒 —— 真的还有货的时候它是立刻就开的。

        Pages:
            in: 方舟都市
            out: 方舟都市

        Args:
            times (int): How many proposals to approve, 0 = all of them.

        Returns:
            bool: Whether the requested approvals finished or the deck is empty.
        """
        logger.hr('政策室 全批' if times <= 0 else f'政策室 x{times}', level=2)

        # A cafe retry must not consume another batch of limited approvals.
        day = get_server_last_update(self.config.Scheduler_ServerUpdate).date().isoformat()
        key = 'ChaoszeroArk.Storage.Storage'
        progress = self.config.cross_get(key, {}) or {}
        limit = times if times > 0 else POLICY_MAX_PER_RUN
        done = 0
        if times > 0 and progress.get('day') == day:
            done = progress.get('approved', 0)

        timeout = 45
        for index in range(done, limit):
            if not self.policy_open(timeout=timeout):
                # 卡叠空着是正常状态（都批完了），不是失败。
                if self.appear(POLICY_EMPTY, offset=(20, 20)):
                    logger.info('No proposals waiting, nothing to approve')
                    return True
                logger.warning('The proposal deck did not open')
                return False
            if not self.policy_stamp():
                logger.warning(f'Proposal {index + 1}: stamping failed')
                return False
            done += 1
            timeout = 20
            if times > 0:
                self.config.cross_set(key, dict(progress, day=day, approved=done))

        logger.info(f'{done} proposal(s) approved')
        return done > 0

    def ark_back_to_city(self, timeout=30):
        """
        Walk from 政策室 back to 方舟都市.

        Pages:
            in: 政策室（首页或批准页）
            out: 方舟都市

        Args:
            timeout (int): Seconds.

        Returns:
            bool: If 方舟都市 is back.
        """
        timeout = Timer(timeout, count=3).start()
        back = Timer(1.5)

        for _ in self.loop(timeout=timeout):
            self.device.stuck_record_clear()
            if self.ark_appear():
                return True
            if self.ui_additional():
                continue
            if self.ui_page_appear(page_main):
                return self.ark_enter()
            if self.war_result_appear():
                if not self.war_result_close():
                    return False
                continue
            if (self.policy_appear() or self.war_target_appear() or self.war_team_appear()
                    or self.ui_page_appear(page_cafe)) and back.reached_and_reset():
                self.device.click(CHAOSZERO_BACK)
        else:
            logger.warning('Did not get back to 方舟都市')
            return False

    # ---------------------------------------------------------------- 諾諾商店

    def shop_appear(self):
        """Returns: bool: 在諾諾商店商品网格页。"""
        return bool(self.appear(SHOP_TITLE, offset=(20, 20)))

    def ui_shop_buy_ready(self):
        """
        Whether the 購買 button is orange, i.e. the product can be bought.

        灰掉的「購買」= 持有量超上限（例：特殊安全單元碼 7/3）或者钱不够，
        这种直接跳过，不点。

        Returns:
            bool: If the button is active.
        """
        image = self.image_crop(SHOP_BUY_AREA).astype(int)
        r, g, b = image[:, :, 0], image[:, :, 1], image[:, :, 2]
        orange = np.count_nonzero((r > 200) & (g > 90) & (g < 180) & (b < 110))
        return bool(orange > SHOP_BUY_ORANGE * image.shape[0] * image.shape[1])

    def shop_cell_coin(self, cell):
        """
        Whether the product in this grid cell is 單元幣.

        「單元幣」永远不买。它的图标会随商品列表上移换格子，所以按格子中心裁
        一块滑窗匹配，不能按固定坐标 appear()。

        Args:
            cell (tuple): 格子中心。

        Returns:
            bool: If this is the 單元幣 product.
        """
        SHOP_COIN.ensure_template()
        x, y = cell
        half_x, half_y = SHOP_CELL_HALF
        image = self.image_crop((x - half_x, y - half_y, x + half_x, y + half_y))
        result = cv2.matchTemplate(image, SHOP_COIN.image, cv2.TM_CCOEFF_NORMED)
        return bool(result.max() > SHOP_COIN_SIMILARITY)

    def shop_cell_mark(self, cell):
        """
        Which overlay this product card is covered by, if any.

        「售罄」= 这一轮的库存已经买完，「鎖定」= 还没解锁。两种都点不出可买的
        弹窗，硬点只会把 `shop_buy()` 里那十秒的等待耗光，所以先认出来直接跳过。

        Args:
            cell (tuple): 格子中心。

        Returns:
            str: '售罄' / '鎖定' / ''（都不是）。
        """
        x, y = cell
        half_x, half_y = SHOP_CELL_HALF
        image = self.image_crop((x - half_x, y - half_y, x + half_x, y + half_y))
        scores = {}
        for name, button in (('鎖定', SHOP_LOCK), ('售罄', SHOP_SOLD)):
            button.ensure_template()
            scores[name] = cv2.matchTemplate(image, button.image, cv2.TM_CCOEFF_NORMED).max()
        name = max(scores, key=scores.get)
        if scores[name] > SHOP_CELL_MARK:
            return name
        return ''

    def shop_cell_empty(self, cell):
        """
        Whether this grid cell holds nothing at all.

        Args:
            cell (tuple): 格子中心。

        Returns:
            bool: If the cell is empty.
        """
        x, y = cell
        half_x, half_y = SHOP_CELL_HALF
        image = self.image_crop((x - half_x, y - half_y, x + half_x, y + half_y))
        return bool(image.max() < SHOP_CELL_LIGHT)

    def shop_cell_image(self, cell):
        """
        Take a copy of one product card.

        Args:
            cell (tuple): 格子中心。

        Returns:
            np.ndarray: Card image, owned by the caller.
        """
        x, y = cell
        half_x, half_y = SHOP_CELL_HALF
        return self.image_crop((x - half_x, y - half_y, x + half_x, y + half_y), copy=True)

    def shop_cell_capped(self, cell):
        """
        Whether this cell holds a product whose 購買 was already grey in this run.

        Such a product cannot be bought at all: its holding is at the cap (例：
        特殊安全單元碼 7/3). Every purchase above it pushes it one cell up, so
        the memory is the card image, not the slot - see `shop_capped`.

        Args:
            cell (tuple): 格子中心。

        Returns:
            bool: If this is a product already found at its cap.
        """
        if not self.shop_capped:
            return False
        x, y = cell
        half_x, half_y = SHOP_CELL_HALF
        offset = SHOP_CAPPED_OFFSET
        search = self.image_crop((x - half_x - offset, y - half_y - offset,
                                  x + half_x + offset, y + half_y + offset))
        for capped in self.shop_capped:
            if cv2.matchTemplate(search, capped, cv2.TM_CCOEFF_NORMED).max() > SHOP_CAPPED_SIMILARITY:
                return True
        return False

    def shop_wait_grid(self, timeout=3):
        """
        Wait until the product grid is back and fully drawn.

        弹窗的 X 先消失、面板还在淡出，这时候格子里的图标是虚的 —— 拿这一帧去找
        「單元幣」会找不到，于是把單元幣当成普通商品点开买掉（2026-11-08 实机撞上
        过一次）。所以每次关完弹窗，都要等网格彻底停稳再往下扫。

        Args:
            timeout (int): Seconds.
        """
        self.wait_until_settled(SHOP_TITLE, timeout=timeout)
        self.wait_until_still(SHOP_SCROLL_AREA, timeout=timeout, skip_first_screenshot=False)

    def shop_open(self, timeout=45):
        """
        Walk from 方舟都市 into 諾諾商店.

        Pages:
            in: 方舟都市
            out: 諾諾商店

        Args:
            timeout (int): Seconds.

        Returns:
            bool: If the shop is open.
        """
        timeout = Timer(timeout, count=3).start()

        for _ in self.loop(timeout=timeout):
            if self.shop_appear():
                # 页面是滑进来的，标题判据在转场里就会命中；这时点商品会被吃掉。
                self.shop_wait_grid()
                logger.info('At 諾諾商店')
                return True
            self.device.click_record_clear()
            logger.debug('方舟都市, open 諾諾商店')
            self.tap_point(*ARK_SHOP)
        else:
            logger.warning('Can not open 諾諾商店')
            return False

    def shop_close(self, timeout=20):
        """
        Walk from 諾諾商店 back to 方舟都市.

        Pages:
            in: 諾諾商店
            out: 方舟都市

        Args:
            timeout (int): Seconds.

        Returns:
            bool: If 方舟都市 is back.
        """
        timeout = Timer(timeout, count=3).start()

        for _ in self.loop(timeout=timeout):
            if self.ark_appear():
                return True
            self.device.click_record_clear()
            self.device.click(CHAOSZERO_BACK)  # alas-lint: allow - only called after shop_open(), so we are inside 諾諾商店; the arrow is fixed chrome
        else:
            logger.warning('Did not get back to 方舟都市')
            return False

    def ui_shop_max_ready(self):
        """
        Whether MAX is still white (pressable). 买满以后 MAX 会变灰。

        Returns:
            bool: If MAX can still be pressed.
        """
        return bool(self.image_crop(SHOP_MAX_AREA).mean() > SHOP_MAX_MEAN)

    def shop_set_max(self, timeout=6):
        """
        Press MAX until it greys out, i.e. the quantity is at its limit.

        Args:
            timeout (int): Seconds.

        Returns:
            bool: If MAX is grey now.
        """
        timeout = Timer(timeout, count=2).start()
        press = Timer(2, count=2)

        for _ in self.loop(timeout=timeout):
            if not self.ui_shop_max_ready():
                return True
            if press.reached():
                press.reset()
                self.device.click_record_clear()
                self.tap_point(*SHOP_MAX_POINT)
        else:
            return False

    def shop_dialog_close(self, timeout=8):
        """
        Close the product dialog with the top right X.

        Args:
            timeout (int): Seconds.

        Returns:
            bool: If the dialog is gone.
        """
        if self.appear(SHOP_CLOSE, offset=(20, 20)):
            self.device.click_record_clear()
            self.device.click(SHOP_CLOSE)
        if not self.wait_until_disappear(SHOP_CLOSE, offset=(20, 20), timeout=timeout, settle=1):
            return False
        self.shop_wait_grid()
        return True

    def shop_buy(self, cell):
        """
        Open one product and buy it out, or skip it.

        「購買」灰掉（持有量超上限 / 钱不够）就关掉弹窗跳过，绝不点。

        Args:
            cell (tuple): 格子中心。

        Returns:
            str: 'bought' / 'skip' / 'empty' / 'error'.
        """
        # 卡片也是滑进来的，第一下常被转场吃掉；以右上角 X 出现为准重试。
        timeout = Timer(10, count=2).start()
        press = Timer(2, count=2)
        for _ in self.loop(timeout=timeout):
            if self.appear(SHOP_CLOSE, offset=(20, 20)):
                break
            if press.reached():
                press.reset()
                self.device.click_record_clear()
                self.tap_point(*cell)
        else:
            # 重试了十秒还是打不开，说明这一格是空的（商品已经买光、列表缩了）。
            logger.info('Nothing in this cell')
            return 'empty'
        # 弹窗是滑进来的，按钮颜色要在完全画好的帧上取。
        self.wait_until_settled(SHOP_CLOSE, timeout=5)

        # 带数量选择的商品先按 MAX 买满限量。
        if self.appear(SHOP_MAX, offset=(20, 20)):
            self.shop_set_max()

        timeout = Timer(5, count=2).start()
        for _ in self.loop(timeout=timeout):
            if self.ui_shop_buy_ready():
                break
        else:
            logger.info('The 購買 button is grey, skip this product')
            self.shop_dialog_close()
            return 'skip'

        # 「購買」也会被转场吃掉：弹窗还开着就重按，直到「獲得道具」出现。
        logger.info('Buy it')
        timeout = Timer(12, count=2).start()
        press = Timer(2, count=2)
        for _ in self.loop(timeout=timeout):
            if self.appear(REWARD_HINT, offset=(20, 20)):
                break
            # 只有「購買」还是橙色（弹窗还在）才重按。买成功以后弹窗换成「獲得
            # 道具」，这里就变灰了；再按会点到窗口外的空白，把窗口关掉还顺手
            # 点开下一件商品。
            if self.appear(SHOP_CLOSE, offset=(20, 20)) and self.ui_shop_buy_ready():
                if press.reached():
                    press.reset()
                    self.device.click_record_clear()
                    self.tap_point(*SHOP_BUY_POINT)
            elif self.shop_appear():
                # 有的商品买完直接回网格，没有「獲得道具」这一步。
                self.shop_wait_grid()
                return 'bought'
        else:
            logger.warning('The purchase did not go through')
            return 'error'

        # 关「獲得道具」：白色面板会吞点击，只能点面板外的空白。
        timeout = Timer(15, count=3).start()
        tap = Timer(3, count=2)
        for _ in self.loop(timeout=timeout):
            if self.appear(REWARD_HINT, offset=(20, 20)):
                # 只在「獲得道具」还亮着的时候点；转场空档不点，免得点到网格上的卡。
                if tap.reached():
                    tap.reset()
                    self.tap_point(*SHOP_REWARD_CLOSE)
            elif self.shop_appear():
                # 窗口盖住整屏时商品网格的标题判不上，标题回来了才算关掉。
                # 回来这一帧可能还在滑动，下一轮要按这帧认「單元幣」，必须站稳。
                self.shop_wait_grid()
                return 'bought'
        else:
            logger.warning('The 獲得道具 window did not close')
            return 'error'

    def shop_scan(self):
        """
        Scan the six visible cells from top to bottom and buy the first one on offer.

        Returns:
            str: 'bought' / 'none' / 'empty' / 'error'.
        """
        for cell in SHOP_CELLS:
            if self.shop_cell_empty(cell):
                logger.info('Empty slot, skip')
                continue
            if self.shop_cell_capped(cell):
                logger.info('At its holding cap, skip')
                continue
            if self.shop_cell_coin(cell):
                logger.info('單元幣, do not buy')
                continue
            mark = self.shop_cell_mark(cell)
            if mark:
                logger.info(f'{mark}, skip')
                continue
            card = self.shop_cell_image(cell)
            result = self.shop_buy(cell)
            if result == 'skip':
                # 「購買」是灰的：持有量到上限，这一轮不会再变。记下卡面，它跟着
                # 货架往上顶以后照样认得出来，不用再点开等一次十秒。
                self.shop_capped.append(card)
                continue
            return result
        return 'none'

    def shop_scroll(self):
        """
        Scroll the shelf down by exactly one row.

        Returns:
            bool: If the shelf moved. False means it is already at the bottom.
        """
        self.device.screenshot()
        before = self.image_crop(SHOP_SCROLL_AREA, copy=True)
        self.device.drag(SHOP_SCROLL_FROM, SHOP_SCROLL_TO,
                         point_random=(0, 0, 0, 0), hold_duration=0.4)
        self.wait_until_still(SHOP_SCROLL_AREA, timeout=3, skip_first_screenshot=False)
        after = self.image_crop(SHOP_SCROLL_AREA, copy=True)
        diff = np.mean(np.abs(after.astype(np.int16) - before.astype(np.int16)))
        if diff < 3:
            logger.info('The shelf is already at the bottom')
            return False
        return True

    def shop_run(self):
        """
        Buy the shelf out, top to bottom.

        一屏两行，往下还有三行，所以扫完一屏没有能买的就向下拖一行再扫，拖不动
        就是到底了。每买一件后面的商品会往上顶，所以每买一件都回到这一屏的第一
        格重扫。持有量到上限的商品（「購買」灰）一轮只认一次，之后整轮跳过。

        Pages:
            in: 諾諾商店
            out: 諾諾商店

        Returns:
            bool: If at least one product was bought.
        """
        logger.hr('諾諾商店', level=2)

        # 这一轮已经确认到持有上限的商品（「購買」灰掉）。`shop_scan()` 再扫到
        # 它们的卡面就跳过；每次运行重新记，所以下一次任务仍会去试一次 —— 那时
        # 上限可能已经因为用掉或升级而放开。
        self.shop_capped = []

        bought = 0
        for _ in range(SHOP_SCROLL_PAGES):
            while bought < SHOP_MAX_PER_RUN:
                if self.shop_scan() != 'bought':
                    break
                bought += 1
            if bought >= SHOP_MAX_PER_RUN:
                break
            if not self.shop_scroll():
                break

        logger.info(f'{bought} product(s) bought')
        return bought > 0

    # ---------------------------------------------------------------- 咖啡廳

    def cafe_open(self, timeout=45):
        """Enter the cafe and return its order state once the badge renders."""
        timeout = Timer(timeout, count=3)
        retry = Timer(1.5, count=2)
        for _ in self.loop(timeout=timeout):
            self.device.stuck_record_clear()
            if self.ui_additional():
                continue
            state = self.cafe_order_state()
            if state:
                return state
            if self.ark_appear() and retry.reached():
                retry.reset()
                self.tap_point(*ARK_CAFE)
        if not (self.ark_appear() or self.ui_page_appear(page_cafe, offset=(20, 20))):
            raise GameStuckError('Timed out entering 庭院咖啡廳')
        logger.warning('Could not confirm the cafe order badge')

    def cafe_menu(self, timeout=25):
        """
        Press 點餐 and wait for the menu to slide in.

        Pages:
            in: 庭院咖啡廳
            out: 庭院咖啡廳（菜單开着）

        Args:
            timeout (int): Seconds.

        Returns:
            bool: If the menu opened.
        """
        timeout = Timer(timeout, count=3).start()
        for _ in self.loop(timeout=timeout):
            if self.ui_additional():
                continue
            if self.cafe_menu_appear():
                return True
            if self.cafe_order_state() == 'available':
                self.appear_then_click(CAFE_ORDER, offset=(20, 20), interval=3)
        else:
            return False

    def cafe_order(self, timeout=180):
        """
        Pick 內用 and confirm, then walk back to the cafe.

        內用 gives +120 體力 straight away; 外帶 hands out a charge coin worth 60
        that has to be spent later, so it is strictly worse while stamina is not
        capped. The order runs a coffee-brewing cutscene (with a 跳過 button in
        the top right) and ends on a 「獲得道具」 window that any tap closes.

        Pages:
            in: 庭院咖啡廳（菜單开）
            out: 庭院咖啡廳

        Args:
            timeout (int): Seconds.

        Returns:
            bool: If the order went through and the cafe is back.
        """
        logger.info('Choose 內用')
        # 1.5 秒一下：菜单是滑进来的，刚打开那一下常被转场吃掉；而每帧都点会在
        # 判据失灵时变成狂点（2026-11-04 旧判据下 20 秒点了 100 次）。
        press = Timer(1.5, count=2)
        for _ in self.loop(timeout=20):
            if self.ui_additional() or not self.cafe_menu_appear():
                continue
            if self.ui_cafe_confirm_ready():
                break
            if press.reached():
                press.reset()
                self.device.click_record_clear()
                self.tap_point(*CAFE_DINEIN_POINT)
        else:
            logger.warning('The 內用 dish did not get selected')
            return False

        # 菜单先关掉才算点中了「點餐」。剛选完「內用」后按钮还在过渡，首下可能被吞
        # （2026-12-22 11:00 实机 0.19s 后点一次未关直接死等 10s），菜单还开着且按钮
        # 亮橙时按 2.5s 重试，连续两帧看不到菜单再进入后续等待。
        logger.info('Order it')
        confirm_press = Timer(2.5, count=2)
        gone_frames = 0
        for _ in self.loop(timeout=10):
            if self.ui_additional():
                gone_frames = 0
                continue
            if self.cafe_menu_appear():
                gone_frames = 0
                if self.ui_cafe_confirm_ready() and confirm_press.reached():
                    confirm_press.reset()
                    self.device.click_record_clear()
                    self.tap_point(*CAFE_CONFIRM)
                continue
            gone_frames += 1
            if gone_frames >= 2:
                break
        else:
            return False

        # 过场 + 「獲得道具」 + 回到咖啡廳，都在这一段里。回到咖啡廳还不够：
        # 菜单关掉只说明点中了「點餐」，转场吃掉点击时订单并不会生效。角标从
        # 红菱形变成橙勾才是"这一次真的用掉了"的证据，也是主流程的退出检测。
        timeout = Timer(timeout, count=3).start()
        tap = Timer(3, count=2)
        red_frames = 0

        for _ in self.loop(timeout=timeout):
            self.device.stuck_record_clear()
            if self.ui_additional():
                continue
            if self.reward_appear():
                red_frames = 0
                if tap.reached():
                    tap.reset()
                    self.reward_close()
                continue
            state = self.cafe_order_state()
            if state == 'ordered':
                logger.info('Stamina claimed, no cafe order left today')
                return True
            if state == 'available':
                # 已经回到咖啡廳而角标还是红菱形：转场吃掉点击时订单不会生效。
                # 连续几帧都这样就直接判失败，不空等 180 秒。
                red_frames += 1
                if red_frames >= 5:
                    logger.warning('Back at the cafe but the order is still available')
                    return False
            else:
                red_frames = 0
        else:
            logger.warning('The cafe never came back with the order consumed')
            return False

    def cafe_close(self, timeout=30):
        """Click back on the cafe and confirm the city has returned."""
        retry = Timer(1.5, count=2)
        for _ in self.loop(timeout=Timer(timeout, count=3)):
            if self.ui_additional():
                continue
            if self.ark_appear():
                return True
            if self.ui_page_appear(page_cafe, offset=(20, 20)) and retry.reached():
                retry.reset()
                self.device.click(CHAOSZERO_BACK)
        logger.warning('Did not get back to 方舟都市 from the cafe')
        return False

    def cafe_run(self):
        """
        Visit 庭院咖啡廳, resolve today's order and return to 方舟都市.

        Pages:
            in: 方舟都市
            out: 方舟都市

        Returns:
            bool: If today's order was accounted for and the city was reached.
        """
        logger.hr('庭院咖啡廳', level=2)

        if not self.ark_enter(timeout=45):
            return False

        state = self.cafe_open()
        done = False
        if state == 'ordered':
            logger.info('No cafe order left today, leave it')
            done = True
        elif state == 'available':
            if self.cafe_menu():
                done = self.cafe_order()
            if not done:
                logger.warning('The cafe order did not finish')

        return self.cafe_close() and done

    # ---------------------------------------------------------------- 收尾

    def ark_quit(self, timeout=45):
        """
        Walk back to the lobby.

        Pages:
            in: any
            out: page_main

        Args:
            timeout (int): Seconds.

        Returns:
            bool: If the lobby is back.
        """
        timeout = Timer(timeout, count=3).start()
        # 系统返回键连按会把客户端弹出游戏，留 1 秒节流；这不是等页面切换。
        retry = Timer(1, count=2)

        for _ in self.loop(timeout=timeout):
            if self.ui_page_appear(page_main):
                logger.info('Back at page_main')
                return True
            if retry.reached():
                retry.reset()
                self.device.adb_shell(['input', 'keyevent', '4'])
        else:
            # 返回键不一定按得动（政策室首页见过按不动），最后交给启动循环。
            logger.info('Back keys did not land, walk the boot screens')
            return self.ui_quit_to_main()

    def _retry_ark(self, reason):
        self.config.task_delay(success=False)
        # The next task skips boot if a stuck client is still in the foreground.
        if self.ui_page_appear(page_main):
            raise TaskFailed(reason)
        if self.device.app_is_running():
            self.device.app_stop()
        raise TaskFailed(reason)

    def run(self):
        """
        Task: 方舟都市的每日 —— 政策室批政策 + 咖啡廳领体力 + 諾諾商店购买。

        Pages:
            in: page_main
            out: page_main
        """
        logger.hr('方舟都市', level=1)

        # 守卫（固定两行）：三个动作全关就不启动游戏，直接把任务关掉。
        if not (self.config.ChaoszeroArk_PolicyEnable or self.config.ChaoszeroArk_CafeOrder
                or self.config.ChaoszeroArk_ShopPurchase):
            logger.info('Policy approval, cafe order and shop purchase are all off')
            self.config.Scheduler_Enable = False
            self.config.task_stop()

        # 上一个任务可能把游戏停在模擬或政策室里（这些页面之间没有 link，
        # `ui_goto` 走不了），先自己退到主界面。
        if not self.ui_page_appear(page_main):  # alas-lint: allow - "not at the lobby" is the question; ui_quit_to_main() is bounded
            logger.info('Not at the lobby, walk back first')
            self.ui_quit_to_main()

        if not self.ark_enter():
            self._retry_ark('Cannot open 方舟都市')

        policy_failed = False
        if self.config.ChaoszeroArk_PolicyEnable:
            times = int(self.config.ChaoszeroArk_PolicyTimes)
            # 批不批得成都要回方舟都市：下一步的咖啡廳跟政策室没关系。
            policy_failed = not self.policy_run(times)
            if policy_failed:
                logger.warning('Policy approval did not finish')
            if not self.ark_back_to_city():
                self._retry_ark('Could not return to 方舟都市 after policy approval')
        else:
            logger.info('Policy approval is off')

        cafe_failed = False
        if self.config.ChaoszeroArk_CafeOrder:
            # 入口判角标 → 有次数才点 → 点完再判一次（退出检测）→ 回方舟都市。
            cafe_failed = not self.cafe_run()
            if cafe_failed and not self.ark_appear():
                self._retry_ark('Could not return to 方舟都市 after the cafe')
        else:
            logger.info('Cafe order is off')

        if self.config.ChaoszeroArk_ShopPurchase:
            # 咖啡廳出来先回方舟都市，商店的入口在那条横排上。
            if self.ark_back_to_city() and self.shop_open():
                self.shop_run()
                self.shop_close()
        else:
            logger.info('Shop purchase is off')

        if not self.ark_quit():
            self._retry_ark('Could not return to the lobby after 方舟都市')
        if policy_failed:
            self._retry_ark('Policy approval did not finish')
        if cafe_failed:
            self._retry_ark('The daily cafe order could not be confirmed')
        self.config.task_delay(server_update=True)
