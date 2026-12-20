"""Admin alerts that fire once when a problem starts and once when it clears."""

DISK_LOW_RATIO = 0.10  # alert when less than 10% of the disk is free


def transition(active, key, failing):
    """Return "down" when `key` starts failing, "up" when it recovers, else None. Updates `active`."""
    if failing and key not in active:
        active.add(key)
        return "down"
    if not failing and key in active:
        active.discard(key)
        return "up"
    return None


def disk_low(usage, ratio=DISK_LOW_RATIO):
    return usage.free < usage.total * ratio
