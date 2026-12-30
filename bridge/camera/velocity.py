from math import copysign

from . import MSG_VELOCITY_DIRECTION, MSG_VELOCITY_STALLED, MSG_VELOCITY_ZOOM, NATIVE_SCALE, TOLERANCE


class VelocityLoop:
    """Регулятор в координатах status, знаки ISAPI применяются только на выходе."""

    def __init__(self, config, progress_timeout):
        self.config = config
        self.progress_timeout = progress_timeout
        self.reset()

    def reset(self):
        self.speed = (0, 0)
        self.last_at = None
        self.reference = None
        self.progress_at = None
        self.error = None

    def observe(self, position, now):
        self.error = None
        if self.reference is None:
            return True
        if position.zoom != self.reference[2]:
            self.error = MSG_VELOCITY_ZOOM
            return False
        for axis, speed in enumerate(self.speed):
            if not speed:
                continue
            progress = (position.values()[axis] - self.reference[axis]) * copysign(1, speed)
            if progress < -TOLERANCE[axis]:
                self.error = MSG_VELOCITY_DIRECTION[axis]
                return False
            if now - self.progress_at[axis] >= self.progress_timeout and progress <= 0:
                self.error = MSG_VELOCITY_STALLED[axis]
                return False
            if progress > 0:
                self.reference[axis] = position.values()[axis]
                self.progress_at[axis] = now
        return True

    def plan(self, position, target, ranges, now):
        config = self.config
        dt = 1 / config.hz if self.last_at is None else min(1 / config.hz, max(0, now - self.last_at))
        speeds = []
        for actual, wanted, limits, previous, maximum in zip(position.values(), target, ranges, self.speed, config.max_speed):
            goal = min(limits[1], max(limits[0], wanted))
            error = (goal - actual) / NATIVE_SCALE
            if abs(error) <= config.tolerance_deg:
                speeds.append(0)
                continue
            desired = min(maximum, max(config.min_speed, config.kp * abs(error)))
            if previous * error < 0:
                # Сначала снимаем прежнее направление, затем разгоняемся обратно.
                speeds.append(0)
                continue
            magnitude = abs(previous)
            if desired >= magnitude:
                magnitude = min(desired, magnitude + config.acceleration * dt)
            else:
                magnitude = max(desired, magnitude - config.deceleration * dt)
            # У границы не сохраняем старую высокую скорость.
            if goal in limits:
                magnitude = min(magnitude, desired)
            speeds.append(round(copysign(min(maximum, max(1, magnitude)), error)))
        return tuple(speeds)

    def record(self, position, speed, now):
        current = position.values()
        if self.reference is None:
            self.reference = list(current)
            self.progress_at = [now, now]
        for axis, value in enumerate(speed):
            if not value or self.speed[axis] * value <= 0:
                self.reference[axis] = current[axis]
                self.progress_at[axis] = now
        self.speed, self.last_at = speed, now
