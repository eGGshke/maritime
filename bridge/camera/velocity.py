from math import copysign

from . import MSG_VELOCITY_DIRECTION, MSG_VELOCITY_SETTLING, MSG_VELOCITY_STALLED, MSG_VELOCITY_ZOOM, NATIVE_SCALE, TOLERANCE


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
        self.stopping_at = [None, None]
        self.stable_at = [None, None]
        self.last_direction = [0, 0]
        self.grace_until = [None, None]

    @property
    def settled(self):
        return not any(self.speed) and all(value is None for value in self.stopping_at)

    def observe(self, position, now):
        self.error = None
        if self.reference is None:
            return True
        if position.zoom != self.reference[2]:
            self.error = MSG_VELOCITY_ZOOM
            return False
        for axis, speed in enumerate(self.speed):
            actual = position.values()[axis]
            if not speed:
                stopping = self.stopping_at[axis]
                if stopping is not None:
                    if abs(actual - self.reference[axis]) > TOLERANCE[axis]:
                        self.stable_at[axis] = now
                        self.reference[axis] = actual
                    if now - self.stable_at[axis] >= self.config.reversal_settle_s:
                        self.stopping_at[axis] = self.stable_at[axis] = None
                        self.reference[axis] = actual
                    elif now - stopping >= self.config.reversal_timeout_s:
                        self.error = MSG_VELOCITY_SETTLING[axis]
                        return False
                continue
            progress = (actual - self.reference[axis]) * copysign(1, speed)
            if progress < -TOLERANCE[axis]:
                grace = self.grace_until[axis]
                if (grace is None or now >= grace
                        or -progress > self.config.direction_tolerance_deg * NATIVE_SCALE):
                    self.error = MSG_VELOCITY_DIRECTION[axis]
                    return False
            if now - self.progress_at[axis] >= self.progress_timeout and progress <= 0:
                self.error = MSG_VELOCITY_STALLED[axis]
                return False
            if progress > 0:
                self.reference[axis] = actual
                self.progress_at[axis] = now
                self.grace_until[axis] = None
        return True

    def plan(self, position, target, ranges, now):
        config = self.config
        dt = 1 / config.hz if self.last_at is None else min(1 / config.hz, max(0, now - self.last_at))
        speeds = []
        for axis, (actual, wanted, limits, previous, maximum) in enumerate(
                zip(position.values(), target, ranges, self.speed, config.max_speed)):
            goal = min(limits[1], max(limits[0], wanted))
            error = (goal - actual) / NATIVE_SCALE
            if self.stopping_at[axis] is not None or abs(error) <= config.tolerance_deg:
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
            if goal in limits or abs(error) <= config.brake_zone_deg:
                magnitude = min(magnitude, desired)
            speeds.append(round(copysign(min(maximum, max(1, magnitude)), error)))
        return tuple(speeds)

    def record(self, position, speed, now):
        current = position.values()
        if self.reference is None:
            self.reference = list(current)
            self.progress_at = [now, now]
        for axis, value in enumerate(speed):
            previous = self.speed[axis]
            if previous and not value:
                self.stopping_at[axis] = self.stable_at[axis] = now
                self.grace_until[axis] = None
                self.reference[axis] = current[axis]
            elif value and previous * value <= 0:
                self.reference[axis] = current[axis]
                self.progress_at[axis] = now
                direction = copysign(1, value)
                self.grace_until[axis] = (now + self.config.direction_grace_s
                                          if self.last_direction[axis] == -direction else None)
                self.last_direction[axis] = direction
        self.speed, self.last_at = speed, now

    def acknowledge(self, now):
        # Отсчитываем торможение и инерцию от подтверждения команды устройством.
        for axis in range(len(self.speed)):
            if self.stopping_at[axis] == self.last_at:
                self.stopping_at[axis] = self.stable_at[axis] = now
            if self.grace_until[axis] == self.last_at + self.config.direction_grace_s:
                self.grace_until[axis] = now + self.config.direction_grace_s
