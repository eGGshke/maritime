from math import exp

from . import ANGLE_LIMIT, NATIVE_SCALE, YAW_CYCLE


def yaw_delta(value, neutral):
    return ((value % YAW_CYCLE - neutral % YAW_CYCLE + ANGLE_LIMIT) % YAW_CYCLE) - ANGLE_LIMIT


def clamp(value, lower, upper):
    return min(upper, max(lower, value))


class Calibration:
    def __init__(self, config, head, position, ranges, clock):
        self.config, self.head, self.position, self.ranges, self.clock = config, head, tuple(position), ranges, clock
        self.filtered = [float(position[0]), float(position[1])]
        self.updated = clock()

    def target(self, head):
        config = self.config
        # Входные углы конечны; ограничение перед умножением защищает от переполнения.
        pitch = clamp(head.pitch, -ANGLE_LIMIT, ANGLE_LIMIT) - clamp(self.head.pitch, -ANGLE_LIMIT, ANGLE_LIMIT)
        deltas = (yaw_delta(head.yaw, self.head.yaw), pitch)
        now = self.clock()
        alpha = 1 if config.smoothing == 0 else 1 - exp(-max(0, now - self.updated) / config.smoothing)
        self.updated = now
        for axis, (delta, gain) in enumerate(zip(deltas, (config.yaw_gain, config.pitch_gain))):
            value = self.position[axis]
            if abs(delta) > config.dead_zone:
                value += delta * gain * NATIVE_SCALE
            value = clamp(value, *self.ranges[axis])
            self.filtered[axis] += alpha * (value - self.filtered[axis])
        return tuple(round(value) for value in self.filtered)
