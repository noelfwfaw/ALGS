"""When the weekly runs of this game come back.

The daily clock of 苍雾世界 is 05:00. The framework only knows daily resets -
`task_delay(server_update=True)` - so a task that should run once a week takes
its target from here and hands it over as an absolute time.

The exchange shop is the user of this clock: most of its goods reset monthly,
but some entries (精英演习券) restock weekly, so the shop is visited once a
week rather than once a month.
"""

import datetime


def next_week_refresh(now=None, hour=5):
    """
    The next Monday `hour`:00 weekly reset.

    Shifts `now` back by `hour` before finding the upcoming Monday so a run on
    Monday before 05:00 targets today's 05:00 reset, while a run at or after
    Monday 05:00 targets Monday next week.

    Args:
        now (datetime.datetime or None): Reference timestamp; defaults to now.
        hour (int): Daily/weekly reset hour (default 5).

    Returns:
        datetime.datetime:
    """
    if now is None:
        now = datetime.datetime.now()
    effective = now - datetime.timedelta(hours=hour)
    days = 7 - effective.weekday()
    return (effective + datetime.timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0)
