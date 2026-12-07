import re

from filelock import FileLock, Timeout

from module.base.button import Button
from module.exception import GameStuckError, TaskFailed
from module.logger import logger
from module.resonance import assets
from module.resonance.dispatch_stock import dispatch_day, dispatch_time
from module.resonance.material_plan import (
    MATERIALS, TASK, load_progress, next_reset, owned_count, parse_targets, save_progress, state_path,
)
from module.resonance.ocr import ResonanceOcr
from module.resonance.operations import CARD_TITLES, OFFSET, STAGE_TEMPLATES, ResonanceOperations
from module.resonance.page import page_resonance_operations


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
        now = dispatch_time()
        day = dispatch_day(now)
        self.config.task_delay(target=next_reset(now), task=TASK)
        targets, error = parse_targets(self.config.cross_get(f'{TASK}.{TASK}.Targets', default=''))
        if error:
            raise TaskFailed(f'Resonance material planner: invalid target on line {error}')
        if not targets:
            return

        name = self.config.config_name
        path = state_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with FileLock(str(path) + '.lock', timeout=0):
                progress = load_progress(name)
                if progress.get('day') == day:
                    return
                progress.update(day=day, active=None, status='Pending')
                save_progress(name, progress)
                try:
                    self.run_targets(targets, progress, day)
                except (GameStuckError, TaskFailed):
                    progress['status'] = 'Interrupted'
                    save_progress(name, progress)
                    raise
        except Timeout:
            logger.info('Resonance material planner is already running for this profile')

    def run_targets(self, targets, progress, day):
        name = self.config.config_name
        opened = False
        for key, target in targets.items():
            owned = owned_count(progress, key)
            if owned is not None and owned >= target:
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
            if record.get('day') != day or owned is None:
                owned = self.scan_material(key)
                scanned_day = dispatch_day()
                progress['materials'][key] = {'owned': owned, 'day': scanned_day}
                progress['status'] = 'Pending'
                save_progress(name, progress)
                if scanned_day != day:
                    break
            if owned >= target:
                continue

            remaining = self.read_remaining()
            if remaining == 0:
                progress['status'] = 'NoAttempts'
            elif dispatch_day() == day:
                progress['status'] = 'Fighting'
                save_progress(name, progress)
                progress['status'] = self.farm_material(key, remaining, day)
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

    def farm_material(self, key, remaining, day):
        stage = MATERIALS[key][0]
        found, _ = self.find_stage('siege', stage)
        if found is None:
            return 'Unavailable'
        if dispatch_day() != day:
            return 'Pending'
        mode = self.config.cross_get(f'{TASK}.{TASK}.UseClarityItem', default='none')
        if self.start_battle(clarity_mode=mode) == 'no_clarity':
            return 'NoClarity'
        result = self.wait_for_victory()
        self.ui_ensure(page_resonance_operations, skip_first_screenshot=False)
        if result == 'defeat':
            return 'Defeat'
        self.select_category('siege')
        if dispatch_day() == day and self.read_remaining() != remaining - 1:
            raise GameStuckError('Resonance planner battle did not consume exactly one reward attempt')
        # shortcut: one verified attempt until a Siege victory replay can confirm actual drops.
        return 'Verify'
