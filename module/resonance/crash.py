from module.resonance.assets import CRASH_EXIT_LABEL, CRASH_HEADER


def is_crash_screen(image):
    return (
        image.shape == (720, 1280, 3)
        and CRASH_HEADER.match(image, offset=(3, 3), similarity=0.95)
        and CRASH_EXIT_LABEL.match(image, offset=(3, 3), similarity=0.95)
    )
