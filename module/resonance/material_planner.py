import re

from filelock import FileLock, Timeout

from module.base.button import Button
from module.exception import GameStuckError, TaskFailed
from module.logger import logger
from module.resonance import assets
from module.resonance.dispatch_stock import dispatch_day, dispatch_time
from module.resonance.material_plan import (
    MATERIALS, TASK, load_progress, next_reset, owned_count, parse_targets, pending_recheck,
    recheck_lock, save_progress, state_path,
)
from module.resonance.ocr import ResonanceOcr
from module.resonance.operations import CARD_TITLES, OFFSET, STAGE_TEMPLATES, ResonanceOperations
from module.resonance.page import page_resonance_operations
from module.resonance.siege_rewards import scan_rewards


OWNED = ResonanceOcr((968, 201, 1028, 229), alphabet='0123456789', name='Siege material inventory')


def reward_button(image, stage, slot):
    x1, y1, x2, y2 = CARD_TITLES
    score, title = STAGE_TEMPLATES[stage].match_result(image[y1:y2, x1:x2])
    if score <= 0.88:
        return None
    left, _, right, _ = title.button
    # Each card's three 72 px rewards are centered under the title.
    x = x1 + (left + right) // 2 + (slot - 1) * 77
    if not x1 + 14 <= x <= x2 - 14:
        return None
    box = (x - 10, 486, x + 10, 510)
    return Button(area=box, color=(), button=box, name=f'SIEGE_REWARD_{stage}_{slot}')


def read_owned(image, key):
    title = getattr(assets, 'OP_MATERIAL_' + key.upper())
    if not (assets.OP_MATERIAL_CLOSE.match(image, offset=OFFSET)
            and title.match(image, offset=(2, 2), similarity=0.94)):
        return None
    text = OWNED.ocr(image)
    return int(text) if re.fullmatch(r'[0-9]{1,9}', text) else None


class ResonanceMaterialPlanner(ResonanceOperations):
    def run(self):
        name = self.config.config_name
        path = state_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with FileLock(str(path) + '.lock', timeout=0):
                progress = load_progress(name)
                # Snapshot the request together with the scheduling write. A later request keeps its own due time.
                with recheck_lock(name):
                    now = dispatch_time()
                    day = dispatch_day(now)
                    recheck = pending_recheck(name, progress)
                    self.config.task_delay(target=next_reset(now), task=TASK)
                targets, error = parse_targets(self.config.cross_get(f'{TASK}.{TASK}.Targets', default=''))
                if error:
                    raise TaskFailed(f'Resonance material planner: invalid target on line {error}')
                if not targets or (not recheck and progress.get('day') == day):
                    return
                progress.update(day=day, active=None, status='Pending')
                save_progress(name, progress)
                try:
                    self.run_targets(targets, progress, day, recheck=bool(recheck))
                except (GameStuckError, TaskFailed):
                    progress['status'] = 'Interrupted'
                    save_progress(name, progress)
                    raise
                if recheck and dispatch_day() == day:
                    progress['rechecked'] = recheck
                    save_progress(name, progress)
        except Timeout:
            logger.info('Resonance material planner is already running for this profile')

    def run_targets(self, targets, progress, day, recheck=False):
        name = self.config.config_name
        opened = False
        remaining = None
        for key, target in targets.items():
            owned = owned_count(progress, key)
            if not recheck and owned is not None and owned >= target:
                cached_day = (progress.get('materials') or {}).get(key, {}).get('day', 'unknown')
                logger.info(
                    '素材刷取缓存命中: %s 已有 %d >= 目标 %d (采样日=%s)，跳过扫描',
                    key, owned, target, cached_day,
                )
                continue
            if dispatch_day() != day:
                break
            progress.update(active=key, status='Scanning')
            save_progress(name, progress)
            if not opened:
                self.ui_ensure(page_resonance_operations, skip_first_screenshot=False)
                self.select_category('siege')
                opened = True
            record = progress['materials'].get(key, {})
            if recheck or record.get('day') != day or owned is None:
                owned = self.scan_material(key)
                scanned_day = dispatch_day()
                progress['materials'][key] = {'owned': owned, 'day': scanned_day}
                progress['status'] = 'Pending'
                save_progress(name, progress)
                if scanned_day != day:
                    break
            if owned >= target:
                continue

            if remaining is None:
                remaining = self.read_remaining()
            while owned < target and remaining > 0 and dispatch_day() == day:
                progress['status'] = 'Fighting'
                save_progress(name, progress)
                status, owned = self.farm_material(key, owned, remaining, day)
                progress['status'] = status
                progress['materials'][key] = {'owned': owned, 'day': day}
                save_progress(name, progress)
                if status != 'Pending':
                    self.ui_goto_main()
                    return
                remaining -= 1
            if owned >= target:
                continue
            progress['status'] = 'NoAttempts' if remaining == 0 else 'Pending'
            save_progress(name, progress)
            break
        if opened:
            self.ui_goto_main()

    def scan_material(self, key):
        stage, slot = MATERIALS[key][:2]

        def visible(_category):
            button = reward_button(self.device.image, stage, slot)
            return {stage: button} if button else {}

        found, _ = self.find_stage('siege', stage, visible_buttons=visible)
        if found is None:
            raise TaskFailed(f'Resonance material card unavailable: {stage}/{key}')
        previous = None
        owned = None
        for _ in self.loop(timeout=10, skip_first=False):
            if owned is not None:
                if self.ui_page_appear(page_resonance_operations, offset=OFFSET):
                    return owned
                self.ui_additional()
                continue
            value = read_owned(self.device.image, key)
            if value is not None and value == previous:
                owned = value
                self.ui_additional()
            previous = value
        raise GameStuckError(f'Resonance material inventory did not stabilize: {key}')

    def farm_material(self, key, owned, remaining, day):
        stage = MATERIALS[key][0]
        found, _ = self.find_stage('siege', stage)
        if found is None:
            return 'Unavailable', owned
        if dispatch_day() != day:
            return 'Pending', owned
        mode = self.config.cross_get(f'{TASK}.{TASK}.UseClarityItem', default='none')
        if self.start_battle(clarity_mode=mode) == 'no_clarity':
            return 'NoClarity', owned
        rewards = None

        def read_settlement():
            nonlocal rewards
            rewards = scan_rewards(self)

        result = self.wait_for_victory(on_victory=read_settlement)
        self.ui_ensure(page_resonance_operations, skip_first_screenshot=False)
        if result == 'defeat':
            return 'Defeat', owned
        self.select_category('siege')
        if dispatch_day() != day:
            return 'Pending', owned
        if self.read_remaining() != remaining - 1:
            raise GameStuckError('Resonance planner battle did not consume exactly one reward attempt')
        if rewards is None:
            logger.warning(f'Resonance Siege settlement could not be verified, rechecking stock: {key}')
            return 'Pending', self.scan_material(key)
        gained = rewards.get(key, 0)
        logger.info(f'Resonance Siege reward: {key} +{gained}, {remaining - 1}/3 attempts left')
        return 'Pending', owned + gained
