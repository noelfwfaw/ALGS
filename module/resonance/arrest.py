"""Capture prisoners from the common battle result screens."""

from module.base.timer import Timer
from module.logger import logger
from module.resonance import assets
from module.resonance.ocr import ResonanceOcr


OFFSET = (5, 5)
ARREST_TOAST = ResonanceOcr((390, 336, 890, 384), threshold=140, name='Arrest toast')


def new_arrest_state():
    """Keep attempts and click timers local to one battle."""
    return {
        'attempted': False, 'open_clicks': 0, 'open_timer': Timer(2.0), 'max_clicked': False,
        'confirm_clicks': 0, 'confirm_timer': Timer(2.0), 'confirmed': False,
        'aborted': False, 'victory_seen': False, 'victory_settle': Timer(0.6),
    }


def _handle_arrest_screens(ui, state):
    """Handle arrest quantity modal, animation skip, and arrest result screens."""
    # The explanation text changes between clients. Require all three controls as fallback.
    if ui.appear(assets.ARREST_MODAL, offset=OFFSET) or (
            state['open_clicks'] and ui.appear(assets.ARREST_MAX, offset=OFFSET)
            and ui.appear(assets.ARREST_CANCEL, offset=OFFSET)
            and ui.appear(assets.ARREST_CONFIRM, offset=OFFSET)):
        state['attempted'] = True
        if state['aborted']:
            ui.appear_then_click(assets.ARREST_CANCEL, offset=OFFSET, interval=1.5)
            return True
        if state['confirm_clicks'] >= 2:
            if state['confirm_timer'].reached():
                logger.warning('逮捕确认未生效，取消逮捕')
                state['aborted'] = True
                ui.appear_then_click(assets.ARREST_CANCEL, offset=OFFSET, interval=1.5)
            return True
        if not state['max_clicked'] and ui.appear_then_click(assets.ARREST_MAX, offset=OFFSET, interval=1):
            state['max_clicked'] = True
            return True
        if ui.appear_then_click(assets.ARREST_CONFIRM, offset=OFFSET, interval=2):
            state['confirmed'] = True
            state['confirm_clicks'] += 1
            state['confirm_timer'].reset()
        return True
    if ui.appear(assets.ARREST_ANIM_SKIP, offset=OFFSET):
        state['attempted'] = True
        state['confirmed'] = True
        ui.appear_then_click(assets.ARREST_ANIM_SKIP, offset=OFFSET, interval=1)
        return True
    if ui.appear(assets.ARREST_RESULT, offset=OFFSET):
        state['attempted'] = True
        state['confirmed'] = True
        ui.appear_then_click(assets.ARREST_RESULT, offset=OFFSET, interval=1.5)
        return True
    if state['confirmed'] and ui.appear_tap_blank(offset=(40, 100), similarity=0.80):
        ui.appear_then_click_tap_blank(offset=(40, 100), similarity=0.80, interval=1.5)
        return True
    return False


def handle_battle_arrest(ui, state, victory_ready):
    """Return True while capture needs the screen before normal victory settlement."""
    if _handle_arrest_screens(ui, state):
        return True
    if not victory_ready or state['attempted']:
        return False
    if state['open_clicks'] and not state.get('toast_checked'):
        band = ui.device.image[336:384, 390:890]
        if band.mean() < 100 and ui.image_color_count(band, (255, 255, 255), threshold=60, count=60):
            state['toast_checked'] = True
            text = str(ARREST_TOAST.ocr(ui.device.image))
            if (any(word in text for word in ('逮捕', '囚犯', '收押'))
                    and any(word in text for word in ('不足', '已满', '上限', '无法', '不够'))):
                logger.info('本场无法逮捕：%s', text)
                state['attempted'] = True
                return False
    if state['open_clicks'] and not state['open_timer'].reached():
        return True
    if (ui.appear(assets.OP_WIN_ARREST, offset=OFFSET)
            and assets.OP_WIN_ARREST.appear_on(ui.device.image, threshold=35)):
        if state['open_clicks'] >= 2:
            logger.warning('逮捕入口未打开弹窗，跳过逮捕')
            state['attempted'] = True
            try:
                ui.device.save_screenshot(genre='arrest_unresponsive', interval=300)
            except OSError as exc:
                logger.warning('保存逮捕诊断失败：%s', exc)
            return False
        if ui.appear_then_click(assets.OP_WIN_ARREST, offset=OFFSET, interval=1.5):
            state['open_clicks'] += 1
            state['open_timer'].reset()
            state['toast_checked'] = False
            state['victory_seen'] = True
            state['victory_settle'].reset()
        return True
    if not state['victory_seen']:
        state['victory_seen'] = True
        state['victory_settle'].reset()
        return True
    if not state['victory_settle'].reached():
        return True
    state['attempted'] = True
    return False
