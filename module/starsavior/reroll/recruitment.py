"""星之救援者的抽卡、验号与每轮结果记录。"""

import json
import os
import time

import numpy as np

from module.logger import logger
from module.starsavior.assets import (
    E_69_1, E_171_1, E_171_3, E_176_2, E_180_1, E_181_1, E_182_1, E_183_1,
    E_183_2, E_184_1, E_185_1, E_186_1, E_187_1, E_188_1, E_189_1, E_190_1,
    E_191_1, E_192_1, E_210_1,
)
from module.starsavior.reroll.target import TARGET_MODE_ANY, check_targets

# 抽卡结果页底部的「观测10次」= `E_182_1`(665,654,838,679)，没资源时同一块变成
# `E_183_1`(663,654,839,680) —— 两张 area 几乎完全重叠，模板分不出亮暗。
# 真机量出来能抽的时候是**蓝底**（这片蓝像素占 0.558），抽不动时是灰的。
# 用户 2026-11-06 21:52：「抽卡的里我也是用了亮暗」。
GACHA_FULL_AREA = (0, 0, 1280, 720)       # 判"画面换没换"用全屏，最保险

# ❗抽卡这几个按钮**不能用 area 中心**：spec 框的矩形普遍比按钮矮一截，
#   area 中心正好落在按钮上边框上，点了完全没反应 —— 真机 2026-11-06 22:00
#   就是因为这个来回戳「再次观测」和「确认」戳了 50 多次。
#   下面这些是手动点通了才记下来的（按钮真正的视觉中心）。
GACHA_TAP_RESULT = (751, 672)    # 结果页「观测10次」（area 中心是 666，偏上 6px）
GACHA_TAP_CONFIRM = (540, 678)   # 结果页「确认」（area (507,654,549,677) 只框到左半）
GACHA_TAP_DRAW = (1142, 672)     # 抽卡界面「观测10次」
GACHA_TAP_DIALOG = (728, 492)    # 确认框「确认」
GACHA_TAP_BACK = (120, 46)       # 观测界面左上角首页/返回按钮
GACHA_RESULT_BOX = (665, 654, 838, 679)   # 结果页底部的「观测10次」
GACHA_DRAW_BOX = (1052, 660, 1232, 685)   # 抽卡界面右下角的「观测10次」
GACHA_BLUE_ON = 0.25

# 验号前的引导（8 个）。
#
# ❗这里只放**引导本身**，不能放 193 / 195 / 196：
#   193 是左上返回箭头，列表页同一个位置也有一个 —— 放进来 press 会在列表上
#   一直点它，直接把列表点退出去了；
#   195 是「突破极限」入口、196 是那个面板的 ✕ —— 放进来 press 会替我们开面板、
#   关面板，把页面搅乱。这三个由 scan.py 在需要时按顺序点。
VERIFY = (
    E_185_1, E_186_1, E_187_1, E_188_1,
    E_189_1, E_190_1, E_191_1, E_192_1,
)

# 一条只有「时间 + 角色列表」，一轮约 100 字节，500 轮也就 50KB 上下。
SCAN_LOG_LIMIT = 500


class Recruitment:
    """复用 UI 的截图循环、出现判据、点击与等待方法。

    依赖任务的 at_main_screen、open_menu、press、wait_area_changed，
    以及扫描器的 back_to_list、close_review 和 scan_rescuers。
    targets、target_mode 和 stop_ssr 由刷初始任务的配置提供。
    """

    def gacha(self):
        """抽卡：观测 → 确认 → skip → 再次观测，一直抽到没资源。

        用户 2026-11-06 21:52 给的流程：
            主页面点 `171_3` → `180_1`（观测10次）→ `181_1`（确认）→ skip
            → `182_1`（再次观测）→ skip → `182_1` …
            → 直到 `183_1` 没资源 → `183_2`（确认，退出结果页）
            → `184_1` 没资源 → `184_2`（返回主页面）

        ❗「有没有资源」不能靠模板判：
          · 结果页底部「观测10次」`E_182_1`(665,654,838,679) 和没资源的
            `E_183_1`(663,654,839,680) area 几乎完全重叠；
          · 抽卡界面的 `E_180_1`(1052,660,1232,685) 和 `E_184_1`(1052,659,1232,684) 一样。
          只能量**蓝底占比**（真机亮的 0.558、灰的 0）。
        """
        logger.hr('抽卡', level=1)
        self.device.screenshot()

        # 入口：**先确认真的在主界面**（右上四格 `E_171_1`），再点左侧「观测」。
        # ❗不能用 `E_171_3` 当"在主界面"的判据：菜单页是半透明浮层，底下
        #   主界面的「观测」还露着，它照样 True；在菜单页点观测只是把菜单收起，
        #   并不会进观测页（真机 00:41 的 20 秒超时就是这么来的）。
        # ❗点 `E_171_3.area` 的中心 (108,493)。旧注释说要点 (100,520)，
        #   但 00:42 实测 area 中心立刻 `E_180_1` 出现。用 `.area` 不用
        #   `.button`：后者会被 match 的 offset 改写（硬约束 136）。
        # ❗新号侧栏「观测」被教学遮罩挡着，点了没反应；右上四格菜单里的
        #   「观测」格子能直接进（2026-11-13 08:58 真机实测）。所以先走
        #   `E_171_1` → `E_210_1` → `E_180_1`，菜单格子认不到再退回侧栏。
        entered = False
        if self._at_gacha_draw() or self.appear(E_183_2, offset=(20, 20)):
            # 已经在观测页/结果页（手动进来 / 上一轮没退出去）就别再点入口。
            # 观测页右上角有铃铛，`E_171_1` 在真机上会误匹配，点下去只会
            # 打开通知（2026-11-13 09:48 实测）。
            entered = True
        elif self.appear(E_171_1, offset=(10, 10)):
            self.click_button(E_171_1, '主界面 → 菜单')
            entered = False
            if self.wait_until_appear(E_210_1, offset=(10, 10), timeout=6):
                self.click_button(E_210_1, '菜单 → 观测')
                entered = self.wait_until_appear(E_180_1, offset=(20, 20), timeout=20)
            else:
                logger.info('抽卡：菜单里没有「观测」格子，退回侧栏入口')
                # ❗菜单是半透明浮层，侧栏「观测」在它底下照样露着；不先收起
                #   菜单就点侧栏，只会把菜单关掉，人还站在大厅（2026-11-13
                #   09:37 新号实测：E_210 超时 → 点 E_171_3 → E_180 超时）。
                #   菜单页右上四格 E_171_1 还在，再点一次就是收起。
                if self.appear(E_171_1, offset=(10, 10)):
                    self.tap_at(1221, 36, '菜单页 收起')
                    self.wait_until_still(GACHA_FULL_AREA, timeout=2, threshold=3.0)
                if self.appear(E_171_1, offset=(10, 10)):
                    cx = (E_171_3.area[0] + E_171_3.area[2]) // 2
                    cy = (E_171_3.area[1] + E_171_3.area[3]) // 2
                    self.tap_at(cx, cy, '主界面 → 观测')
                entered = self.wait_until_appear(E_180_1, offset=(20, 20), timeout=20)
            if not entered:
                logger.warning('抽卡：没能进到观测界面')
                return False

        # ❗既不在主界面也不在观测/结果页就别进循环：四条分支一个都不认得时
        #   只会在下面空转到 900 秒（真机 00:36 上游 claim_task 没回主界面就
        #   撞过一次）。上游已经补了返回步骤，这里再挡一道。
        if not (self.appear(E_171_1, offset=(10, 10))
                or self._at_gacha_draw()
                or self.appear(E_183_2, offset=(20, 20))):
            logger.warning('抽卡：既不在主界面也不在观测页，退出')
            return False

        pull_in_flight = False
        pull_started_at = 0.0
        for _ in self.loop(timeout=900):
            # 抽卡动画 / 结果页光效期间几十秒没有可点元素，别让看门狗把
            # 正常等待判成 Game died（硬约束 152，上限交给本循环 timeout）。
            self.device.stuck_record_clear()
            self.device.screenshot()
            before = self.device.image.copy()

            # ---- ① 确认框**必须最先判** ----
            # ❗弹窗是模态的，底下结果页的「确认」(`E_183_2`) 和按钮照样匹配得上，
            #   只是被遮罩压暗了 —— 先判结果页的话会走进"观测灰了"那条分支，
            #   把弹窗点掉、再点「再次观测」、再被误判……真机 2026-11-06 22:03
            #   就是这么来回戳了 60 多次（用户：「点了观测左边的确认？」「是因为
            #   判断到了没资源吗？」—— 都不是，是判据顺序被弹窗骗了）。
            if self.appear(E_181_1, offset=(20, 20)):
                self.tap_at(GACHA_TAP_DIALOG[0], GACHA_TAP_DIALOG[1], '确认抽卡')
                self.wait_until_disappear(E_181_1, offset=(20, 20), timeout=5, settle=2)
                self.device.click_record_clear()
                pull_in_flight = True
                pull_started_at = time.time()
                # 点完确认框后会有短暂过渡帧（`E_180_1` / `E_184_1` / 旧 `E_183_2` 还在、
                # 但按钮已变暗），等画面切到抽卡动画（`E_69_1`）或离开起手屏再继续判别。
                for _ in self.loop(timeout=4):
                    self.device.stuck_record_clear()
                    if self.appear(E_69_1, offset=(20, 20)):
                        break
                    if not (self._at_gacha_draw() or self.appear(E_183_2, offset=(20, 20))):
                        break
                continue

            # ---- ② 抽卡动画：右上角 SKIP（`E_69_1`）----
            if self.appear(E_69_1, offset=(20, 20)):
                self.click_button(E_69_1, '抽卡动画 → 跳过')
                self.wait_until_disappear(E_69_1, offset=(20, 20), timeout=3, settle=2)
                pull_in_flight = False
                continue

            # ---- ③ 抽卡结果页（底部有白色「确认」）----
            if self.appear(E_183_2, offset=(20, 20)):
                pull_in_flight = False
                if self.box_is_blue(GACHA_RESULT_BOX) or self.appear(E_182_1, offset=(20, 20)):
                    self._tap_gacha_pull(GACHA_TAP_RESULT, '再次观测')
                elif self.appear(E_183_1, offset=(20, 20)):
                    logger.info('抽卡：结果页的观测已经灰了，点确认退出')
                    self.tap_at(GACHA_TAP_CONFIRM[0], GACHA_TAP_CONFIRM[1], '结果页 → 确认')
                    self.wait_area_changed(GACHA_FULL_AREA, before, timeout=4)
                continue

            # ---- ④ 抽卡界面（底部「观测10次」`E_180_1` 亮 / `E_184_1` 灰）----
            # 不单独拿 `E_184_2` 当判据：全黑/低方差转场帧会零方差误命中（硬约束 163）。
            if self._at_gacha_draw():
                if pull_in_flight and time.time() - pull_started_at < 15:
                    continue
                pull_in_flight = False
                if self.box_is_blue(GACHA_DRAW_BOX) or self.appear(E_180_1, offset=(20, 20)):
                    self._tap_gacha_pull(GACHA_TAP_DRAW, '观测10次')
                elif self.appear(E_184_1, offset=(20, 20)):
                    logger.info('抽卡：观测10次已经灰了（没资源），返回主界面')
                    # ❗「返回主界面」这一下**常常正好弹好评弹窗**，整屏盖住主界面：
                    #   `E_171_3` 等不到，紧接着 `open_menu()` 也判「打不开菜单页」，
                    #   验号于是在错误画面上空读（真机 2026-11-07 13:23 实测：
                    #   `wait_until_appear(E_171_3) timeout` → 「一个 SSR 都没读到」）。
                    #   这里一边等主界面一边按掉它，按掉之后主界面就露出来了。
                    last_back = 0.0
                    for _ in self.loop(timeout=20):
                        self.device.stuck_record_clear()
                        if self.at_main_screen() or self.appear(E_171_3, offset=(10, 10)):
                            break
                        self.close_review()
                        if (last_back == 0.0 or time.time() - last_back >= 4) \
                                and self._at_gacha_draw():
                            self.tap_at(GACHA_TAP_BACK[0], GACHA_TAP_BACK[1], '观测界面 → 返回')
                            last_back = time.time()
                    logger.info('抽卡：回到主界面，抽卡结束')
                    return True
                continue

        logger.warning('抽卡：900 秒还没抽完')
        return False

    def _at_gacha_draw(self, offset=(20, 20)):
        """Whether the 观测界面 10-pull button (`E_180_1` lit / `E_184_1` grey) is on screen."""
        return self.appear(E_180_1, offset=offset) or self.appear(E_184_1, offset=offset)

    def _tap_gacha_pull(self, pos, label):
        """Tap a gacha 10-pull button until the confirm dialog (`E_181_1`) appears."""
        for _ in range(3):
            self.tap_at(pos[0], pos[1], label)
            if self.wait_until_appear(E_181_1, offset=(20, 20), timeout=2.5):
                break
            self.wait_until_still(GACHA_FULL_AREA, timeout=2, threshold=3.0)
        self.device.click_record_clear()

    def box_is_blue(self, box):
        """这一块是不是蓝色按钮（能点的状态）。见 `gacha` 里的说明。"""
        image = self.device.image
        if image is None:
            return False
        a = np.asarray(image[box[1]:box[3], box[0]:box[2]], dtype=np.int32)
        r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
        return float(((b > 150) & (r < 120) & (g < 160)).mean()) > GACHA_BLUE_ON

    def verify(self):
        """
        验号：从上往下一行一行点，SSR 才算。

        用户 2026-11-06 18:45 定的流程：点一行 → 看左上角那块稀有度 →
        不是 SSR 就整个结束（列表是 SSR 在前）→ 是 SSR 就记团名和人名、
        进详情、点突破极限、看「获得了多少个」。

        读的是「突破极限 → 所需材料 N/1」的 N，**不是**详情页右上角那个「共鸣」——
        实测丝卡蕾详情页写 0、突破极限页却是 2/1，两个数不是一回事。

        只读当前一屏。露一半的那一行不点（圆心在面板边缘上，点它是点屏幕外）。
        """
        logger.hr('验号', level=2)
        self.target_hit = False
        self.target_detail = ()
        self.last_scan = ()
        self.ssr_hit = False
        self.ssr_count = 0

        # 入口：菜单页的「救援者」`E_176_2`(825,321,878,391) —— 用户 21:30 指的。
        # 路径是 主界面 → 四格菜单 `E_171_1` → 菜单页 → 救援者。
        if self.open_menu():
            self.device.screenshot()
            if self.appear(E_176_2, offset=(10, 10)):
                self.click_button(E_176_2, '菜单页 → 救援者')
                self.wait_until_disappear(E_176_2, offset=(10, 10), timeout=5, settle=2)
            else:
                logger.warning('验号：菜单页上没有「救援者」图标')
        else:
            logger.warning('验号：打不开菜单页，当成已经在救援者页面')

        # 点进救援者**必定有一段引导**（185~192），用户 2026-11-06 22:07：
        # 「就像旅程那里一样，先引导后验号」。引导走完会停在详情页，
        # 下面 `back_to_list()` 负责退回来。
        # ❗`restore_after=2`：只有 8 页、一页约 1 秒，等 8 秒才重扫太久
        #   （用户 16:2x：「不用8秒那么久」）。
        # ❗`idle=5`（默认 12）：8 页点完就是尾巴，真机 16:49 记到的最长间隔
        #   只有 page_187 → page_188 的 2.4s，12 秒纯属白等（用户 16:5x：
        #   「是这里等了12秒吧。缩短」）。
        self.press(VERIFY, '救援者引导', timeout=600, idle=5, restore_after=2)
        # 引导最后一步可能是点左上返回。press 的静默（现在 idle=5）已经等过了，
        # 这里再兜一次「回列表」，免得带着详情页进去扫。
        self.back_to_list()

        accounts = self.scan_rescuers()
        self.last_scan = accounts
        if not accounts:
            logger.warning('验号：一个 SSR 都没读到')
            return False

        # SSR 数量兜底：`ssr_count` 按**只数**算 —— 列表每个角色一行，行里的
        # `count` 是 1+重复数（用户 2026-11-13 改口：「重复的也算上，就当出了
        # 多少个 SSR，重复也是有价值的」）。重复数没读出来（None）按 1 只算。
        self.ssr_count = sum((a.get('count') or 1) for a in accounts)
        self.ssr_hit = bool(self.stop_ssr and self.ssr_count >= self.stop_ssr)
        if self.stop_ssr:
            logger.info('验号：SSR %d 只（含重复）/ 兜底阈值 %d → %s'
                        % (self.ssr_count, self.stop_ssr,
                           '达标，这轮停下不重置' if self.ssr_hit else '还不够，继续刷'))

        # ❗目标来自 GUI（`Starsavior2.Target` + `Target2`~`Target7`，最多 7 只），
        #   不再读 `config/state` 里那份 json：全都留「不指定」就**不做达标判定**，
        #   只把这一轮的号记下来（跑完就停、不重置）。
        targets = self.targets or []
        if not targets:
            logger.info('验号：没有设置目标角色，这一轮只做记录')
            self.save_scan(accounts)
            self.target_hit = False
            logger.info('验号：读到 %d 个 SSR' % len(accounts))
            return True

        hit, detail = check_targets(accounts, targets, self.target_mode)
        self.save_scan(accounts)
        logger.info('验号：读到 %d 个 SSR' % len(accounts))
        for row in detail:
            logger.info('验号目标 %s：需要 %d 只，实际 %d 只 → %s'
                        % (row['label'], row['need'], row['got'],
                           '凑够' if row['hit'] else '不够'))
        self.target_hit = hit
        self.target_detail = detail
        if hit:
            logger.info('验号：%s，这一轮停在号上不重置'
                        % ('任意一个角色凑够' if self.target_mode == TARGET_MODE_ANY
                           else '挂上的目标全部凑够'))
        return True

    def save_scan(self, accounts):
        """把这一轮的号记一笔：**只有时间和角色（各几只）**，给人事后翻。

        ❗这份文件**只写不读** —— 达标判定只看 GUI 配置 + 当前这一帧的扫描结果，
          所以 `targets` / `target_detail` / `ssr` / `total` 这些字段脚本自己都用不上，
          删掉（用户 2026-11-07：「无用的话简洁点，就时间，角色，多少只就行」）。
        旧格式（带 targets / characters 是 dict）读进来会顺手归一，
        跑一轮之后整个文件就都是新格式了。

        写到 `config/state/`：那里的东西是**状态**不是配置，
        `config_updater` 不会去覆盖它（`config/*.json` 顶层的会被管）。
        """
        directory = './config/state'
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, 'starsavior_accounts.json')

        log = []
        if os.path.exists(path):
            try:
                with open(path, encoding='utf-8') as f:
                    log = json.load(f)
                if not isinstance(log, list):
                    log = []
            except (ValueError, OSError):
                log = []

        log = [self.compact_scan(row) for row in log]
        log.append({
            'time': time.strftime('%Y-%m-%d %H:%M:%S'),
            'characters': self.format_scan_characters(accounts),
        })
        # 只留最近 SCAN_LOG_LIMIT 轮，别让文件无限长
        log = log[-SCAN_LOG_LIMIT:]

        # 一轮一行，不展开成 indent 那种一大片 —— 翻二十轮只要滚二十行
        with open(path, 'w', encoding='utf-8') as f:
            f.write('[\n')
            f.write(',\n'.join('  ' + json.dumps(row, ensure_ascii=False) for row in log))
            f.write('\n]\n')
        logger.info('验号：已记到 %s（累计 %d 轮）' % (path, len(log)))

    @staticmethod
    def format_scan_characters(accounts):
        """`[{'label': '亚瑟菈@星光华尔兹', 'count': 2}]` → `['亚瑟菈@星光华尔兹 ×2']`。"""
        return ['%s ×%d' % (a.get('label') or a.get('name') or '?', a.get('count') or 1)
                for a in accounts]

    @classmethod
    def compact_scan(cls, row):
        """旧条目（带 targets / target_detail / ssr）压成「时间 + 角色列表」。"""
        if not isinstance(row, dict):
            return {'time': '', 'characters': []}
        chars = row.get('characters') or []
        if chars and isinstance(chars[0], dict):
            chars = cls.format_scan_characters(chars)
        return {'time': row.get('time') or '', 'characters': chars}
