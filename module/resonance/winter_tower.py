"""Limited-time dungeon roguelike event 冬之塔 for 雷索纳斯."""

import numpy as np

from module.base.button import Button
from module.base.timer import Timer
from module.exception import GameStuckError, TaskFailed
from module.logger import logger
from module.resonance import assets
from module.resonance.book_maze import compute_clarity_wait_minutes
from module.resonance.clarity import handle_clarity_recovery
from module.resonance.page import page_resonance_activity
from module.resonance.resonance_ui import ResonanceUI
from module.resonance.winter_tower_logic import (
    ALTAR_CONFIRM_BOX,
    BAG_FIRST_USE_BOX,
    BAG_ITEMS_BTN_BOX,
    BOARD_X0,
    BOARD_X1,
    BOARD_Y0,
    BOARD_Y1,
    BOSS_WARN_CANCEL_BOX,
    BOTTOM_DIALOG_TAP_BOX,
    COMBAT_BREAK_BOX,
    COMBAT_DODGE_BOX,
    COMBAT_ITEMS_BOX,
    COMBAT_ITEM_LEAVE_BOX,
    COMBAT_ITEM_USE_BOX,
    COMBAT_MAGIC_BOX,
    COMBAT_SLASH_BOX,
    EQUIP_KEEP_BOX,
    LETHAL_CANCEL_BOX,
    LETHAL_ITEM_BOX,
    MAGIC_CAST_BOX,
    SETTINGS_GEAR_BOX,
    SETTINGS_RESTART_BOX,
    SPELL_CARDS,
    STORY_SKIP_BOX,
    choose_next_board_target,
    choose_spell_card,
    classify_board,
    combat_item_use_ready,
    combat_state,
    count_orbs,
    decide_floating_menu_action,
    detect_bottom_dialog,
    detect_combat_items_modal,
    detect_floating_menu,
    detect_generic_pink_modal,
    enemy_hp_ratio,
    find_winter_tower_tab,
    has_story_skip_button,
    is_break_active,
    pick_best_magic_card,
    player_hp_ratio,
    read_encounter_info,
    read_floating_menu_options,
    read_hud_stats,
    read_magic_damage,
    read_modal_title,
    read_slash_damage,
    scan_magic_cards,
    should_equip_comparison,
    tile_box,
    tile_has_wall_brick,
)


OFFSET = (5, 5)
CLARITY_COST_NEW_RUN = 50
MAX_FRONTIER_DEATHS = 3
SHOP_BUY_X1 = 910
SHOP_BUY_X2 = 1090
SHOP_ROW_YS = (252, 376, 500)


def _box_button(box, name):
    return Button(area=box, color=(), button=box, name=name)


def _point_button(x, y, name, half=14):
    return _box_button((x - half, y - half, x + half, y + half), name)


def _new_floor_mem():
    return {
        'done': set(),
        'walls': set(),
        'walkable': set(),
        'deferred_enemies': {},
        'locked_doors': set(),
        'fountains': set(),
        'attempts': {},
    }


def _new_combat_ctx():
    return {
        'last_no_spell_orbs': -1,
        'items_checked_empty': False,
        'slash_dmg': None,
        'try_dodge': False,
        'dodged_once': False,
        'selected_card': None,
        'turn_count': 0,
    }


class ResonanceWinterTower(ResonanceUI):
    """Automate exploration, tactical combat, and soul farming in 雷索纳斯「冬之塔」."""

    def run(self):
        self.ui_ensure(page_resonance_activity, skip_first_screenshot=False)
        if not self._open_winter_tower_hub():
            logger.info('冬之塔活动页签未出现，跳过本次任务')
            self.ui_goto_main()
            self.config.task_delay(server_update=True)
            return

        entry = self._enter_winter_tower()
        if isinstance(entry, tuple) and entry[0] == 'no_clarity':
            logger.info('冬之塔开启新棋局澄明度不足，%d 分钟后重试', entry[1])
            self.ui_goto_main()
            self.config.task_delay(minute=entry[1])
            return

        result = self._run_tower_loop()
        if isinstance(result, tuple) and result[0] == 'no_clarity':
            self._exit_tower()
            logger.info('冬之塔澄明度不足，已结算退出，%d 分钟后继续', result[1])
            self.ui_goto_main()
            self.config.task_delay(minute=result[1])
            return

        self._exit_tower()
        self.ui_goto_main()
        if result == 'stalled':
            self.config.task_delay(minute=15)
            raise TaskFailed('冬之塔棋盘推进受阻，已保存进度并结算观测者之魂')
        self.config.task_delay(server_update=True)

    def _open_winter_tower_hub(self):
        """Select 冬之塔 in Activity Center; return False if the event tab is absent."""
        if self.appear(assets.WINTER_TOWER_HUB_CHECK, offset=OFFSET):
            return True
        retry = Timer(2)
        for _ in self.loop(timeout=10, skip_first=True):
            if self.appear(assets.WINTER_TOWER_HUB_CHECK, offset=OFFSET):
                return True
            pos = find_winter_tower_tab(self.device.image)
            if self.appear(assets.ACTIVITY_LIMITED_TAB, offset=OFFSET) and pos is not None and retry.reached():
                cx, cy = pos
                self.device.click(_box_button((cx - 40, cy - 15, cx + 40, cy + 15), 'WINTER_TOWER_TAB'))
                retry.reset()
        return self.appear(assets.WINTER_TOWER_HUB_CHECK, offset=OFFSET)

    def _in_tower_screen(self):
        return (
            self.appear(assets.WINTER_TOWER_BACK, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_DEATH_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_MAGIC_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_EQUIP_COMPARE, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_SPELL_CHOOSE, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_ITEMS_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_SETTINGS_MODAL, offset=OFFSET)
            or self.appear(assets.WINTER_TOWER_SETTLE_CONFIRM, offset=OFFSET)
            or combat_state(self.device.image) is not None
            or detect_bottom_dialog(self.device.image)
            or detect_generic_pink_modal(self.device.image) is not None
        )

    def _handle_clarity_if_shown(self):
        """Handle standard Clarity prompt/recovery. Return None if not shown, True if recovered, or wait minutes."""
        if not (
            self.appear(assets.CLARITY_PROMPT, offset=OFFSET)
            or self.appear(assets.CLARITY_RECOVERY_CHECK, offset=OFFSET)
        ):
            return None
        mode = getattr(self.config, 'ResonanceWinterTower_UseClarityItem', 'none')
        if handle_clarity_recovery(self, mode, needed=CLARITY_COST_NEW_RUN):
            self.device.stuck_record_clear()
            return True
        return compute_clarity_wait_minutes(None, cost=CLARITY_COST_NEW_RUN)

    def _enter_winter_tower(self):
        """Tap 进入冬之塔 and wait out loading (`星阶正在浮现……`) until the dungeon board is ready."""
        retry = Timer(2.5)
        loading_timer = Timer(45).start()
        for _ in self.loop(timeout=60, skip_first=True):
            clarity_res = self._handle_clarity_if_shown()
            if clarity_res is True:
                loading_timer.reset()
                continue
            if isinstance(clarity_res, int):
                if self.appear(assets.CLARITY_PROMPT_CANCEL, offset=OFFSET):
                    self.appear_then_click(assets.CLARITY_PROMPT_CANCEL, offset=OFFSET, interval=1.5)
                return ('no_clarity', clarity_res)
            if self.appear(assets.WINTER_TOWER_LOADING, offset=(10, 10)):
                self.device.stuck_record_clear()
                if loading_timer.reached():
                    raise GameStuckError('Resonance Winter Tower loading screen timed out')
                continue
            if self._in_tower_screen():
                return 'entered'
            if self.appear(assets.WINTER_TOWER_HUB_CHECK, offset=OFFSET) and retry.reached():
                self.device.click(assets.WINTER_TOWER_HUB_CHECK)
                retry.reset()
                loading_timer.reset()
        raise GameStuckError('Resonance Winter Tower did not enter dungeon board')

    def _exit_tower(self):
        """Back out of Winter Tower cleanly via `←` -> `本次结算 / 确认返回` to bank 观测者之魂."""
        retry = Timer(1.5)
        for _ in self.loop(timeout=35):
            self.device.stuck_record_clear()
            if (
                self.appear(assets.WINTER_TOWER_HUB_CHECK, offset=OFFSET)
                or self.appear(assets.ACTIVITY_LIMITED_TAB, offset=OFFSET)
            ):
                return True
            if self.appear(assets.CLARITY_PROMPT_CANCEL, offset=OFFSET):
                self.appear_then_click(assets.CLARITY_PROMPT_CANCEL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_SETTLE_CONFIRM, offset=(15, 35)):
                self.appear_then_click(assets.WINTER_TOWER_SETTLE_CONFIRM, offset=(15, 35), interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_DEATH_MODAL, offset=OFFSET):
                self.appear_then_click(assets.WINTER_TOWER_DEATH_MODAL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_MAGIC_MODAL, offset=OFFSET):
                self.appear_then_click(assets.WINTER_TOWER_MAGIC_MODAL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_ITEMS_MODAL, offset=OFFSET):
                self.appear_then_click(assets.WINTER_TOWER_ITEMS_MODAL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_SETTINGS_MODAL, offset=OFFSET):
                self.appear_then_click(assets.WINTER_TOWER_SETTINGS_MODAL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_EQUIP_COMPARE, offset=OFFSET) and retry.reached():
                self.device.click(_box_button(EQUIP_KEEP_BOX, 'WT_EQUIP_KEEP'))
                retry.reset()
                continue
            if self.appear(assets.WINTER_TOWER_ALTAR_MODAL, offset=OFFSET):
                self.appear_then_click(assets.WINTER_TOWER_ALTAR_MODAL, offset=OFFSET, interval=1.5)
                continue
            if self.appear(assets.WINTER_TOWER_BOSS_WARN, offset=OFFSET) and retry.reached():
                self.device.click(_box_button(BOSS_WARN_CANCEL_BOX, 'WT_BOSS_CANCEL'))
                retry.reset()
                continue
            if self.appear(assets.WINTER_TOWER_LETHAL_WARN, offset=OFFSET) and retry.reached():
                self.device.click(_box_button(LETHAL_CANCEL_BOX, 'WT_LETHAL_CANCEL'))
                retry.reset()
                continue
            ci_modal = detect_combat_items_modal(self.device.image)
            if ci_modal is not None and retry.reached():
                self.device.click(_point_button(*ci_modal['leave_xy'], name='WT_COMBAT_ITEM_LEAVE'))  # alas-lint: allow - guarded by detect_combat_items_modal
                retry.reset()
                continue
            if detect_bottom_dialog(self.device.image) and retry.reached():
                box = STORY_SKIP_BOX if has_story_skip_button(self.device.image) else BOTTOM_DIALOG_TAP_BOX
                self.device.click_record_clear()
                self.device.click(_box_button(box, 'WT_DIALOG_DISMISS'))  # alas-lint: allow - guarded by detect_bottom_dialog
                retry.reset()
                continue
            modal = detect_generic_pink_modal(self.device.image)
            if modal is not None and retry.reached():
                title = read_modal_title(self.device.image, modal)
                if '结算' in title:
                    cx = (modal['x1'] + modal['x2']) // 2
                    cy = modal['y2'] - 38
                    self.device.click(_point_button(cx, cy, name='WT_SETTLE_CENTER'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                else:
                    self.device.click(_point_button(*modal['right_btn_xy'], name='WT_MODAL_EXIT'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                retry.reset()
                continue
            # Top-left Back is disabled during active combat; finish any active combat turn first
            cst = combat_state(self.device.image)
            if cst == 'animating':
                continue
            if cst == 'ready':
                if retry.reached():
                    self.device.click_record_clear()
                    box = COMBAT_BREAK_BOX if is_break_active(self.device.image) else COMBAT_SLASH_BOX
                    self.device.click(_box_button(box, 'WT_EXIT_FINISH_COMBAT'))  # alas-lint: allow - guarded by combat_state == 'ready'
                    retry.reset()
                continue
            if self.appear(assets.WINTER_TOWER_BACK, offset=OFFSET):
                self.appear_then_click(assets.WINTER_TOWER_BACK, offset=OFFSET, interval=2.0)
                continue
        raise GameStuckError('Resonance Winter Tower did not return to event hub')

    def _click_shop_affordable(self, image):
        """Click the first bright crimson `购买`/`学习` button in an NPC shop modal if present."""
        for cy in SHOP_ROW_YS:
            roi = image[cy - 16:cy + 16, SHOP_BUY_X1:SHOP_BUY_X2]
            r = float(roi[:, :, 0].mean())
            g = float(roi[:, :, 1].mean())
            if r > 110.0 and (r - g) > 42.0:
                cx = (SHOP_BUY_X1 + SHOP_BUY_X2) // 2
                self.device.click(_point_button(cx, cy, 'WT_SHOP_BUY'))  # alas-lint: allow - caller verified shop modal & bright crimson button
                return True
        return False

    def _handle_magic_modal(self, state):
        """Inspect castable spells inside `魔法宝典`, verify damage vs Slash, and cast or close."""
        img = self.device.image
        cctx = state['combat']
        hp_r = player_hp_ratio(img)
        cards = scan_magic_cards(img)
        orbs = cctx.get('last_orbs', 1)
        tough = enemy_hp_ratio(img) > 0.35 or cctx['turn_count'] >= 4

        selected = cctx.get('selected_card')
        if selected is not None:
            # Verify previewed spell damage against normal Slash before committing non-utility spells
            magic_dmg = read_magic_damage(img)
            slash_dmg = cctx.get('slash_dmg')
            is_utility = selected['heal'] > 5 or selected['shield'] > 30 or selected['thumbs'] > 50
            cctx['selected_card'] = None
            if (not is_utility) and magic_dmg is not None and slash_dmg is not None and magic_dmg < int(slash_dmg * 1.05):
                logger.info('冬之塔法术预览伤害 %d 低于普攻 %d（抗性），改用普攻', magic_dmg, slash_dmg)
                cctx['last_no_spell_orbs'] = orbs
                self.device.click(assets.WINTER_TOWER_MAGIC_MODAL)  # alas-lint: allow - guarded by WINTER_TOWER_MAGIC_MODAL in caller
                return
            self.device.click(_box_button(MAGIC_CAST_BOX, 'WT_MAGIC_CAST'))  # alas-lint: allow - guarded by WINTER_TOWER_MAGIC_MODAL
            cctx['last_no_spell_orbs'] = -1
            return

        pick = pick_best_magic_card(cards, hp_ratio=hp_r, enemy_is_tough=tough, orb_count=orbs)
        if pick is None:
            cctx['last_no_spell_orbs'] = orbs
            self.device.click(assets.WINTER_TOWER_MAGIC_MODAL)  # alas-lint: allow - guarded by WINTER_TOWER_MAGIC_MODAL in caller
            return
        cctx['selected_card'] = pick
        self.device.click(_point_button(pick['cx'], pick['cy'], f"WT_SPELL_{pick['row']}_{pick['col']}"))  # alas-lint: allow - guarded by WINTER_TOWER_MAGIC_MODAL

    def _handle_combat_turn(self, state):
        """Execute one ready combat turn: Break > critical item > smart magic > dodge/slash."""
        img = self.device.image
        cctx = state['combat']
        cctx['turn_count'] += 1
        self.device.click_record_clear()
        self.device.stuck_record_clear()

        hp_r = player_hp_ratio(img)
        orbs = count_orbs(img)
        cctx['last_orbs'] = orbs
        slash = read_slash_damage(img)
        if slash is not None and slash > 0:
            cctx['slash_dmg'] = slash

        if is_break_active(img):
            logger.info('冬之塔战斗 T%d: 触发金色击溃', cctx['turn_count'])
            self.device.click(_box_button(COMBAT_BREAK_BOX, 'WT_COMBAT_BREAK'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return

        if hp_r < 0.36 and enemy_hp_ratio(img) > 0.16 and not cctx['items_checked_empty']:
            logger.info('冬之塔战斗 T%d: HP=%.0f%%，尝试使用战斗道具回血', cctx['turn_count'], hp_r * 100)
            self.device.click(_box_button(COMBAT_ITEMS_BOX, 'WT_COMBAT_ITEMS'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return

        want_magic = (
            orbs > 0
            and orbs != cctx['last_no_spell_orbs']
            and (hp_r < 0.68 or orbs >= 4 or cctx['turn_count'] <= 2 or enemy_hp_ratio(img) > 0.45)
        )
        if want_magic:
            self.device.click(_box_button(COMBAT_MAGIC_BOX, 'WT_COMBAT_MAGIC'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return

        if cctx.get('try_dodge'):
            cctx['try_dodge'] = False
            cctx['dodged_once'] = True
            logger.info('冬之塔战斗 T%d: 致命风险尝试回避', cctx['turn_count'])
            self.device.click(_box_button(COMBAT_DODGE_BOX, 'WT_COMBAT_DODGE'))  # alas-lint: allow - guarded by combat_state == 'ready'
            return

        self.device.click(_box_button(COMBAT_SLASH_BOX, 'WT_COMBAT_SLASH'))  # alas-lint: allow - guarded by combat_state == 'ready'

    def _handle_floating_menu(self, state, menu):
        """Parse and act on a board floating action menu, updating floor memory."""
        img = self.device.image
        options = read_floating_menu_options(img, menu)
        encounter = read_encounter_info(img)
        hud = read_hud_stats(img)
        depth = hud['depth'] or state['current_depth']
        if depth is not None:
            state['current_depth'] = depth
            if state['deepest_depth'] is None or depth > state['deepest_depth']:
                state['deepest_depth'] = depth
        fmem = state['floors'].setdefault(depth or 0, _new_floor_mem())
        pend = state['pending_target']
        pend_pos = (pend[0], pend[1]) if pend else None
        pend_reason = pend[2] if pend else ''
        allow_risky = pend_reason in ('fight_boss_or_gatekeeper', 'fight_safe_deferred')

        action, idx = decide_floating_menu_action(
            options, encounter, hud, depth, state['deepest_depth'], allow_risky=allow_risky
        )
        logger.info('冬之塔菜单 %s -> %s[%d] (pos=%s, reason=%s)', options, action, idx, pend_pos, pend_reason)

        top_text = options[0] if options else ''
        chosen_text = options[idx] if 0 <= idx < len(options) else ''
        if pend_pos is not None:
            if action == 'leave':
                if any('战斗' in o or '挑战' in o for o in options):
                    # Always defer living enemies (even if encounter OCR missed a digit), never mark done!
                    fmem['deferred_enemies'][pend_pos] = {
                        'hp': encounter.get('hp') or 400,
                        'atk': encounter.get('atk') or 70,
                        'def': encounter.get('def') or 20,
                    }
                elif any('泉水' in o for o in options):
                    fmem['fountains'].add(pend_pos)
                elif '开门' in top_text or '打开宝箱' in top_text:
                    fmem['locked_doors'].add(pend_pos)
                else:
                    fmem['done'].add(pend_pos)
            else:
                if any(k in chosen_text for k in ('拉下', '铜柄', '搜刮', '拾取', '阅读', '点燃', '调查')):
                    fmem['done'].add(pend_pos)
                elif any(k in chosen_text for k in ('战斗', '挑战')):
                    fmem['deferred_enemies'].pop(pend_pos, None)
                    state['combat'] = _new_combat_ctx()
                elif '购买' in chosen_text or '研修' in chosen_text:
                    fmem['done'].add(pend_pos)

        if 0 <= idx < len(menu['rows']):
            cx, cy = menu['rows'][idx]
            self.device.click(_point_button(cx, cy, f'WT_MENU_ROW_{idx}'))  # alas-lint: allow - guarded by detect_floating_menu
        state['pending_target'] = None
        # Chest sparkle and lore inspect modals can take ~1.5s to pop up; wait before next board tap
        if action == 'click' and any(k in chosen_text for k in ('打开宝箱', '调查', '搜刮', '阅读')):
            return 1.8
        return 1.0

    def _board_snapshot(self, image):
        return image[int(BOARD_Y0):BOARD_Y1, int(BOARD_X0):BOARD_X1]

    def _step_board_explore(self, state):
        """Plan and execute the next board tile interaction on the active 8x8 floor."""
        img = self.device.image
        cur_board = self._board_snapshot(img)
        prev_board = state.get('prev_board')
        state['prev_board'] = cur_board.copy()
        if prev_board is not None:
            diff = float(np.abs(cur_board.astype(np.int16) - prev_board.astype(np.int16)).mean())
            if diff > 1.8:
                # Grimm or animations are still moving; wait for settle cleanly
                self.device.stuck_record_clear()
                state['still_frames'] = 0
                return 'walking'
        state['still_frames'] = state.get('still_frames', 0) + 1
        if state['still_frames'] < 2:
            return 'settling'

        hud = read_hud_stats(img)
        depth = hud['depth'] or state['current_depth']
        if depth is not None:
            if state['current_depth'] != depth:
                logger.info('冬之塔进入深度 %d (HP=%s/%s ATK=%s DEF=%s 魂=%s 观测者之魂=%s)',
                            depth, hud['hp'], hud['max_hp'], hud['atk'], hud['def'], hud['soul'], hud['obs_soul'])
                state['current_depth'] = depth
                state['pending_target'] = None
                state['stall'].reset()
                if state['deepest_depth'] is None or depth > state['deepest_depth']:
                    state['deepest_depth'] = depth
                    state['frontier_deaths'] = 0
        fmem = state['floors'].setdefault(depth or 0, _new_floor_mem())

        # If keys or combat stats improved, re-open previously locked doors
        key_sig = (hud['keys']['bronze'], hud['keys']['blood'], hud['keys']['master'])
        if state.get('last_keys') is not None and key_sig != state['last_keys']:
            if sum(key_sig) > sum(state['last_keys']):
                fmem['locked_doors'].clear()
        state['last_keys'] = key_sig

        if state['frontier_deaths'] >= MAX_FRONTIER_DEATHS:
            logger.info('冬之塔在深度 %s 阵亡达 %d 次，保留进度并结算观测者之魂', state['deepest_depth'], state['frontier_deaths'])
            return 'done'

        grid, player_pos = classify_board(img)
        if player_pos is None:
            return 'no_player'

        # Reconcile outcome of previous board tap once Grimm settled without opening a menu
        pend = state['pending_target']
        if pend is not None:
            pr, pc, preason, prev_pos = pend
            enc = read_encounter_info(img)
            if enc.get('is_depleted'):
                fmem['done'].add((pr, pc))
                if player_pos == (pr, pc):
                    fmem['walkable'].add((pr, pc))
            elif enc.get('is_enemy') and (pr, pc) != player_pos:
                fmem['deferred_enemies'][(pr, pc)] = {
                    'hp': enc['hp'], 'atk': enc['atk'], 'def': enc['def'],
                }
            elif player_pos == (pr, pc):
                if grid[pr][pc] == 'entity':
                    fmem['walkable'].add((pr, pc))
                fmem['done'].add((pr, pc))
            elif player_pos == prev_pos:
                tries = fmem['attempts'].get((pr, pc), 0) + 1
                fmem['attempts'][(pr, pc)] = tries
                if tries >= 2:
                    fmem['done'].add((pr, pc))
                    # Only block BFS traversal when the tile actually has wall brickwork (never wall off corridors)
                    if preason not in ('portal_advance', 'portal_climb') and tile_has_wall_brick(img, pr, pc):
                        fmem['walls'].add((pr, pc))
            else:
                # Moved closer or picked up along the way; mark if still entity after 2 tries
                tries = fmem['attempts'].get((pr, pc), 0) + 1
                fmem['attempts'][(pr, pc)] = tries
                if tries >= 3:
                    fmem['done'].add((pr, pc))
            state['pending_target'] = None

        target = choose_next_board_target(grid, player_pos, depth, state['deepest_depth'], fmem, hud)
        if target is None:
            logger.info('冬之塔深度 %s 无更多可达目标，结算本次进度', depth)
            return 'done'

        tr, tc, reason = target
        # Before challenging a risky boss/gatekeeper at low HP, try drinking 星屑泉水 from bag
        if reason == 'fight_boss_or_gatekeeper' and hud['hp_ratio'] < 0.72 and not state['bag_heal_empty']:
            logger.info('冬之塔挑战强敌前 HP=%.0f%%，打开道具栏尝试回血', hud['hp_ratio'] * 100)
            state['want_bag_heal'] = True
            self.device.click(_box_button(BAG_ITEMS_BTN_BOX, 'WT_BAG_ITEMS'))  # alas-lint: allow - guarded by WINTER_TOWER_BACK
            state['still_frames'] = 0
            return 'bag_heal'

        logger.info('冬之塔深度 %s 格林%s -> 目标(%d,%d) [%s]', depth, player_pos, tr, tc, reason)
        self.device.click_record_clear()
        self.device.click(_box_button(tile_box(tr, tc), f'WT_TILE_{tr}_{tc}'))  # alas-lint: allow - guarded by WINTER_TOWER_BACK and classify_board
        state['pending_target'] = (tr, tc, reason, player_pos)
        state['still_frames'] = 0
        state['stall'].reset()
        return 'tapped'

    def _run_tower_loop(self):
        """Drive the Winter Tower dungeon state loop until completion, power wall, or clarity wait."""
        state = {
            'current_depth': None,
            'deepest_depth': None,
            'frontier_deaths': 0,
            'floors': {},
            'combat': _new_combat_ctx(),
            'pending_target': None,
            'prev_board': None,
            'still_frames': 0,
            'last_keys': None,
            'want_bag_heal': False,
            'bag_heal_empty': False,
            'spell_card_picked': False,
            'shop_bought': False,
            'stall': Timer(90).start(),
            'action': Timer(0.6),
        }

        for _ in self.loop(timeout=1800, skip_first=True):
            img = self.device.image

            # 1. Loading & Clarity recovery
            if self.appear(assets.WINTER_TOWER_LOADING, offset=(10, 10)):
                self.device.stuck_record_clear()
                state['stall'].reset()
                state['prev_board'] = None
                continue
            clarity_res = self._handle_clarity_if_shown()
            if clarity_res is True:
                state['stall'].reset()
                continue
            if isinstance(clarity_res, int):
                return ('no_clarity', clarity_res)

            if not state['action'].reached():
                continue

            # 2. Dedicated modal handlers
            if self.appear(assets.WINTER_TOWER_DEATH_MODAL, offset=OFFSET):
                state['frontier_deaths'] += 1
                logger.info('冬之塔格林阵亡 (前沿第 %d 次)，返回篝火满血复活', state['frontier_deaths'])
                state['combat'] = _new_combat_ctx()
                state['pending_target'] = None
                state['bag_heal_empty'] = False
                self.device.click(assets.WINTER_TOWER_DEATH_MODAL)
                state['action'] = Timer(1.8).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_SETTLE_CONFIRM, offset=(15, 35)):
                self.device.click(assets.WINTER_TOWER_SETTLE_CONFIRM)
                return 'done'

            if self.appear(assets.WINTER_TOWER_BOSS_WARN, offset=OFFSET):
                pend = state['pending_target']
                allow_boss = (pend is not None and pend[2] == 'fight_boss_or_gatekeeper') or player_hp_ratio(img) >= 0.72
                if allow_boss:
                    logger.info('冬之塔确认挑战强敌/首领')
                    state['combat'] = _new_combat_ctx()
                    self.device.click(assets.WINTER_TOWER_BOSS_WARN)
                else:
                    logger.info('冬之塔暂缓挑战强敌，先探索其他区域')
                    self.device.click(_box_button(BOSS_WARN_CANCEL_BOX, 'WT_BOSS_CANCEL'))
                state['action'] = Timer(1.2).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_LETHAL_WARN, offset=OFFSET):
                cctx = state['combat']
                if not cctx['items_checked_empty']:
                    self.device.click(_box_button(LETHAL_ITEM_BOX, 'WT_LETHAL_ITEMS'))
                elif not cctx['dodged_once'] and enemy_hp_ratio(img) > 0.18:
                    cctx['try_dodge'] = True
                    self.device.click(_box_button(LETHAL_CANCEL_BOX, 'WT_LETHAL_CANCEL'))
                else:
                    self.device.click(assets.WINTER_TOWER_LETHAL_WARN)
                state['action'] = Timer(1.4).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_EQUIP_COMPARE, offset=OFFSET):
                if should_equip_comparison(img):
                    logger.info('冬之塔装备比较: 新装备更优，换上新装')
                    self.device.click(assets.WINTER_TOWER_EQUIP_COMPARE)
                else:
                    logger.info('冬之塔装备比较: 保留原装')
                    self.device.click(_box_button(EQUIP_KEEP_BOX, 'WT_EQUIP_KEEP'))
                state['action'] = Timer(1.2).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_SPELL_CHOOSE, offset=OFFSET):
                if not state['spell_card_picked']:
                    idx = choose_spell_card(img)
                    logger.info('冬之塔三选一法术: 选择卡片 %d', idx)
                    self.device.click(_box_button(SPELL_CARDS[idx], f'WT_SPELL_CARD_{idx}'))
                    state['spell_card_picked'] = True
                    state['action'] = Timer(0.7).start()
                else:
                    self.device.click(assets.WINTER_TOWER_SPELL_CHOOSE)
                    state['spell_card_picked'] = False
                    state['action'] = Timer(1.2).start()
                state['stall'].reset()
                continue
            state['spell_card_picked'] = False

            if self.appear(assets.WINTER_TOWER_ALTAR_MODAL, offset=OFFSET):
                if player_hp_ratio(img) >= 0.72:
                    logger.info('冬之塔盲愚的献祭台: HP充足，确认献祭换取永久属性')
                    self.device.click(_box_button(ALTAR_CONFIRM_BOX, 'WT_ALTAR_CONFIRM'))
                else:
                    logger.info('冬之塔盲愚的献祭台: HP偏低，离开祭坛')
                    self.device.click(assets.WINTER_TOWER_ALTAR_MODAL)
                state['action'] = Timer(1.2).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_MAGIC_MODAL, offset=OFFSET):
                self._handle_magic_modal(state)
                state['action'] = Timer(0.9).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_ITEMS_MODAL, offset=OFFSET):
                if state['want_bag_heal'] and player_hp_ratio(img) < 0.75:
                    use_btn = img[BAG_FIRST_USE_BOX[1]:BAG_FIRST_USE_BOX[3], BAG_FIRST_USE_BOX[0]:BAG_FIRST_USE_BOX[2]]
                    if float(use_btn[:, :, 0].mean()) > 75.0:
                        logger.info('冬之塔行囊道具: 使用星屑泉水回复生命')
                        self.device.click(_box_button(BAG_FIRST_USE_BOX, 'WT_BAG_USE'))
                        state['want_bag_heal'] = False
                        state['action'] = Timer(1.0).start()
                        state['stall'].reset()
                        continue
                    state['bag_heal_empty'] = True
                state['want_bag_heal'] = False
                self.device.click(assets.WINTER_TOWER_ITEMS_MODAL)
                state['action'] = Timer(0.9).start()
                state['stall'].reset()
                continue

            if self.appear(assets.WINTER_TOWER_SETTINGS_MODAL, offset=OFFSET):
                if getattr(self.config, 'ResonanceWinterTower_RestartNewRun', False) and state.get('want_restart'):
                    self.device.click(_box_button(SETTINGS_RESTART_BOX, 'WT_SETTINGS_RESTART'))
                else:
                    self.device.click(assets.WINTER_TOWER_SETTINGS_MODAL)
                state['action'] = Timer(1.0).start()
                continue

            if self.appear(assets.WINTER_TOWER_RESTART_MODAL, offset=OFFSET):
                if getattr(self.config, 'ResonanceWinterTower_RestartNewRun', False) and state.get('want_restart'):
                    self.device.click(assets.WINTER_TOWER_RESTART_MODAL)
                    state['want_restart'] = False
                else:
                    self.device.click(_box_button((610, 408, 748, 444), 'WT_RESTART_CANCEL'))
                state['action'] = Timer(1.5).start()
                continue

            # 3. Combat items popup (check BEFORE bottom dialog!), bottom dialogs, and generic pink modals
            ci_modal = detect_combat_items_modal(img)
            if ci_modal is not None:
                if combat_item_use_ready(img, ci_modal) and player_hp_ratio(img) < 0.50:
                    self.device.click(_point_button(*ci_modal['use_xy'], name='WT_COMBAT_ITEM_USE'))  # alas-lint: allow - guarded by detect_combat_items_modal
                else:
                    state['combat']['items_checked_empty'] = True
                    self.device.click(_point_button(*ci_modal['leave_xy'], name='WT_COMBAT_ITEM_LEAVE'))  # alas-lint: allow - guarded by detect_combat_items_modal
                state['action'] = Timer(1.3).start()
                state['stall'].reset()
                continue

            if detect_bottom_dialog(img):
                state['pending_target'] = None
                if has_story_skip_button(img):
                    logger.info('冬之塔剧情对话: 点击跳过剧情')
                    self.device.click_record_clear()
                    self.device.click(_box_button(STORY_SKIP_BOX, 'WT_STORY_SKIP'))  # alas-lint: allow - guarded by detect_bottom_dialog
                else:
                    dlg_roi = img[570:685, 180:1100]
                    prev_dlg = state.get('prev_dialog')
                    if prev_dlg is None or float(np.abs(dlg_roi.astype(np.int16) - prev_dlg.astype(np.int16)).mean()) > 1.0:
                        self.device.click_record_clear()
                    state['prev_dialog'] = dlg_roi.copy()
                    self.device.click(_box_button(BOTTOM_DIALOG_TAP_BOX, 'WT_DIALOG_NEXT'))  # alas-lint: allow - guarded by detect_bottom_dialog
                state['action'] = Timer(0.7).start()
                state['stall'].reset()
                continue
            state['prev_dialog'] = None

            modal = detect_generic_pink_modal(img)
            if modal is not None:
                # A delayed modal (e.g. lore inspect or chest drop) interrupts any in-flight board tap
                state['pending_target'] = None
                title = read_modal_title(img, modal)
                logger.info('冬之塔弹窗: %s', title)
                lx, ly = modal['left_btn_xy']
                left_roi = img[max(0, ly - 16):min(720, ly + 16), max(0, lx - 55):min(1280, lx + 55)]
                has_left_btn = left_roi.size > 0 and float(left_roi.max()) > 130.0 and float(left_roi.mean()) > 32.0
                if title.startswith('获得') and has_left_btn:
                    self.device.click(_point_button(lx, ly, name='WT_EQUIP_NOW'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                elif any(k in title for k in ('通关', '胜利', '结局')):
                    self.device.click(_point_button(*modal['right_btn_xy'], name='WT_VICTORY_OK'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                    if getattr(self.config, 'ResonanceWinterTower_RestartNewRun', False):
                        state['want_restart'] = True
                        state['deepest_depth'] = None
                        state['floors'].clear()
                        state['frontier_deaths'] = 0
                    else:
                        return 'done'
                elif ('购买' in title or '研修' in title) and not state['shop_bought']:
                    if self._click_shop_affordable(img):
                        state['shop_bought'] = True
                    else:
                        self.device.click(_point_button(*modal['right_btn_xy'], name='WT_SHOP_LEAVE'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                else:
                    state['shop_bought'] = False
                    self.device.click(_point_button(*modal['right_btn_xy'], name='WT_MODAL_CLOSE'))  # alas-lint: allow - guarded by detect_generic_pink_modal
                state['action'] = Timer(1.0).start()
                state['stall'].reset()
                continue
            state['shop_bought'] = False

            # 4. Active combat loop
            cst = combat_state(img)
            if cst == 'animating':
                self.device.stuck_record_clear()
                state['stall'].reset()
                state['prev_board'] = None
                continue
            if cst == 'ready':
                self._handle_combat_turn(state)
                state['action'] = Timer(1.1).start()
                state['stall'].reset()
                state['prev_board'] = None
                continue

            # 5. Board floating action menu
            menu = detect_floating_menu(img)
            if menu is not None:
                wait_s = self._handle_floating_menu(state, menu)
                state['action'] = Timer(wait_s).start()
                state['stall'].reset()
                continue

            # 6. Board exploration
            if self.appear(assets.WINTER_TOWER_BACK, offset=OFFSET):
                if state.get('want_restart') and getattr(self.config, 'ResonanceWinterTower_RestartNewRun', False):
                    self.device.click(_box_button(SETTINGS_GEAR_BOX, 'WT_OPEN_SETTINGS'))
                    state['action'] = Timer(1.0).start()
                    continue
                step = self._step_board_explore(state)
                if step == 'done':
                    return 'done'
                if step in ('tapped', 'bag_heal', 'no_player'):
                    state['action'] = Timer(0.8).start()
                if state['stall'].reached():
                    return 'stalled'
                continue

            # 7. Returned unexpectedly to event hub
            if self.appear(assets.WINTER_TOWER_HUB_CHECK, offset=OFFSET):
                return 'done'

            if state['stall'].reached():
                return 'stalled'

        logger.info('冬之塔达到单次 30 分钟运行上限，保存进度并结算观测者之魂')
        return 'done'
