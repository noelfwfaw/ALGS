import module.config.server as server


class ManualConfig:
    """
    Hard-coded values that are not exposed to users.

    Only framework level constants live here. Game specific constants belong to
    the game package, so the framework stays game independent.
    """

    @property
    def SERVER(self):
        return server.server

    # Task priority, tasks on the left run first.
    # Ordering rule: restart > collect > daily collect > daily sortie > sortie > filler.
    # Keep one task per game block so that games run one after another.
    # The task-reward claim of each game sits at the end of its own block: it is
    # the least important task of the game, and running it last keeps the game
    # from being closed between two tasks of the same game. Missing a task here
    # drops it from the schedule entirely, so every task must be listed.
    #
    # ❗Static blocks alone are NOT enough. They only group tasks that were due
    #   at the same moment; a task of another game becoming due mid-block jumps
    #   to the front of `Filter.apply()` and switches the emulator there and
    #   back (2026-11-09 03:49 / 2026-11-10 05:00+05:20 真机). Runtime
    #   `GameScheduler.prefer_current_game()` drains the due queue of the game
    #   on screen before switching. Keep both: blocks define order *within* a
    #   game, the hook defines which game gets to finish.
    #
    # The Lostsword block was reordered by the user (2026-10-27): the free gifts
    # and the mailbox come first because they are one click each, the timed
    # modes (boss / dungeon / copy / event / star / arena) follow, and the three
    # long ones (maze, main story, round table) close the block. 好感 sits next
    # to them: it is a slow walk through a deep character list, worth nothing
    # compared to a mode that expires.
    #
    # 每日免费召唤 sits right after 宝藏探索: two presses, nothing spent, and the
    # only thing it competes with is the day itself - a queue that gets cut short
    # before this task runs loses the free pull for good.
    #
    # 棕色尘埃2 的免费抽抽乐 same story: two presses a day (服装 / 装备), and the
    # category is the only line so far. The rest of the block follows the order
    # the user asked for on 2026-10-29: 快速狩猎 > 经营管理 > 邮箱 > 日常任务 >
    # 活动 > 通行证, which puts 通行证 last - the least of the daily claims.
    #
    # 活动 is ONE task on purpose (user, 2026-10-29: 属于魔兽的不要分开) - it walks
    # the event page once and does all five things in the order 剧情 → 活动战斗 →
    # 魔兽追踪者 → 活动任务 → 活动商店. Splitting it took a cold start and a trip
    # through the lobby for every single tab of the same page.
    #
    # 卡厄思梦境 was reordered by the user (2026-11-08): 方舟都市 goes first because
    # its 諾諾商店 is a weekly stock that runs out, then the stamina-burning
    # 战斗训练, then the one-press 日常任務. 「唤起」 stays last: it only walks the
    # client back to the main page so the block ends on a known screen, and the
    # real daily tasks sit above it.
    #
    # 交错战线 was reordered by the user (2026-11-09): 任务 and 通行证 go last.
    # Both are claims on what the rest of the block did - the daily/weekly task
    # rewards and the pass points only fill up after the sorties - so they run
    # after 探索/军演/基地 instead of before them.
    # 嘟嘟脸的任务奖励同理，排在同游戏的最后（2026-11-11）。
    #
    # 苍雾的限时活动（艾吉斯未解之迷）排在「核心制造」后面，用户 2026-11-12 指定：
    # 原来的位置在同游戏最前面，现在只在核心制造之后、通行证之前。
    SCHEDULER_PRIORITY = """
    Restart
    > HazeworldMail > HazeworldRoom > HazeworldSupport > HazeworldExercise > HazeworldFriend > HazeworldArmor > HazeworldCore > HazeworldSnowstorm > Hazeworldevent > HazeworldPass > HazeworldTask > HazeworldShop > HazeworldLogistics > HazeworldHonor
    > LostswordTreasure > LostswordSummon > LostswordShop > LostswordMail > LostswordGuild > LostswordFriend > LostswordBoss > LostswordDungeon > LostswordCopy > LostswordEvent > LostswordStar > LostswordWorldBoss > LostswordAvalon > LostswordArena > LostswordMaze > LostswordMain > LostswordRound > LostswordAffection > LostswordTask > LostswordRoulette > LostswordSlime > LostswordPass > LostswordRedeem
    > BrowndustSummon > BrowndustHunt > BrowndustManager > BrowndustMail > BrowndustTask > BrowndustEvent > BrowndustPass
    > BrowndustRedeem
    > ChaoszeroArk > ChaoszeroSimulation > ChaoszeroWeekly > ChaoszeroTwilight > ChaoszeroDaily > ChaoszeroPass > ChaoszeroRedeem > ChaoszeroMain > ChaoszeroRogue
    > CrosscoreMain > CrosscoreRedeem > CrosscoreMail > CrosscoreEvent > CrosscoreExplore > CrosscoreChip > CrosscoreExercise > CrosscoreWeekly > CrosscoreBase > CrosscoreTask > CrosscorePass
    > TrickcalLogin > TrickcalMail > TrickcalFriend > TrickcalOrder > TrickcalDoll > TrickcalEvent > TrickcalDungeon > TrickcalClass > TrickcalPvp > TrickcalTask > TrickcalShop > TrickcalNormalShop > TrickcalPass
    > ResonanceMail > ResonanceDailyLike > ResonanceDispatch > ResonanceMaterialPlanner > ResonanceOperations > ResonancePreparation > ResonanceIsland > ResonancePrison > ResonanceBookMaze > ResonanceWinterTower > ResonanceDeepDive > ResonanceDaily > ResonancePass > ResonanceShop > ResonanceExchange > ResonanceLocalShop > ResonanceTrade
    > PromiliaActivity
    """

    # 工具页（`task.yaml` 里 `page: 'tool'`）能**单独启动**的任务。
    #
    # 这些不是任务，不进 `SCHEDULER_PRIORITY`：调度器永远不挑它们，
    # 只有 WebUI「工具」页点 Start 才会跑一次（`ProcessManager.run_process` 会先在这里查名字），
    # 跑完进程就结束，不排 NextRun。
    TOOL_TASKS = """
    Starsavior2
    CrosscoreStory
    """

    # 已结束的限时活动等归档任务：保留代码、素材、配置定义与翻译（不删除实现），
    # 但从 WebUI 菜单隐藏，且调度器与「全部运行」自动跳过（即使旧配置曾开启 Enable）。
    # 活动复刻时从此处移除任务名并运行 config_updater 即可恢复显示与调度。
    ARCHIVED_TASKS = """
    Hazeworldevent
    """

    """
    module.assets
    """
    ASSETS_FOLDER = './assets'
    ASSETS_MODULE = './module'
    ASSETS_RESOLUTION = (1280, 720)

    """
    module.base
    """
    BUTTON_OFFSET = 30
    WAIT_BEFORE_SAVING_SCREEN_SHOT = 1

    """
    module.device
    """
    DEVICE_OVER_HTTP = False
    FORWARD_PORT_RANGE = (20000, 21000)
    REVERSE_SERVER_PORT = 7903

    ASCREENCAP_FILEPATH_LOCAL = './bin/ascreencap'
    ASCREENCAP_FILEPATH_REMOTE = '/data/local/tmp/ascreencap'

    # `Device.save_screenshot()` 要把出错画面存下来，这两个是它的目录与去抖间隔。
    # 上游把它们写在配置项里，这里裁剪过 argument.yaml，改成常量（否则出错路径
    # 自己会 AttributeError，把真正的错误盖掉）。目录用 `./log/error`，
    # `save_screenshot()` 会连同父目录一起创建（2026-12-19 首次运行时父目录不存在，
    # 只 mkdir 一层曾抛 FileNotFoundError 盖掉任务结果）。
    SCREEN_SHOT_SAVE_INTERVAL = 5
    SCREEN_SHOT_SAVE_FOLDER = './log/error'
    SCREEN_SHOT_SAVE_FOLDER_BASE = './log/error'

    # 'DroidCast', 'DroidCast_raw'
    DROIDCAST_VERSION = 'DroidCast'
    DROIDCAST_FILEPATH_LOCAL = './bin/DroidCast/DroidCast_raw-release-1.0.apk'
    DROIDCAST_FILEPATH_REMOTE = '/data/local/tmp/DroidCast_raw.apk'

    MINITOUCH_FILEPATH_REMOTE = '/data/local/tmp/minitouch'

    HERMIT_FILEPATH_LOCAL = './bin/hermit/hermit.apk'

    SCRCPY_FILEPATH_LOCAL = './bin/scrcpy/scrcpy-server-v1.20.jar'
    SCRCPY_FILEPATH_REMOTE = '/data/local/tmp/scrcpy-server-v1.20.jar'

    MAATOUCH_FILEPATH_LOCAL = './bin/MaaTouch/maatouchsync'
    MAATOUCH_FILEPATH_REMOTE = '/data/local/tmp/maatouchsync'
