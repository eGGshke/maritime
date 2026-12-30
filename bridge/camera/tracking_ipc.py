"""Доступ к единственному PTZController без ISAPI и учётных данных."""
from tools.head_tracking import (
    ACTION, ACTIVE, ARM, AVAILABLE, BUSY, CAMERA_SOCKET, CODE, CONTROL_HZ, DEADLINE, LEASE, MOTION_MODE,
    POSITION, PULSE_MS, RANGES, REASON,
    RELEASE, STATUS, TARGET, TRACK, TRACKING_ERROR, MANUAL_EPOCH, RECOVER, RECOVERABLE,
)
from tools.head_tracking.ipc import Server
from . import REJECTED


def state_payload(state):
    return {AVAILABLE: state.available, BUSY: state.busy, POSITION: state.position.values() if state.position else None,
            RANGES: state.ranges, STATUS: state.status, RECOVERABLE: state.recoverable, MANUAL_EPOCH: state.manual_epoch,
            TRACKING_ERROR: state.tracking_error}


class TrackingEndpoint:
    def __init__(self, controller, path=CAMERA_SOCKET):
        self.controller = controller
        self.server = Server(path, self.handle)

    def handle(self, request):
        action, lease = request.get(ACTION), request.get(LEASE)
        if action == ARM:
            lease, state = self.controller.arm_tracking(request.get(RECOVER) is True, request.get(MANUAL_EPOCH))
            velocity = self.controller.motion.velocity
            return {LEASE: lease, **state_payload(state), MOTION_MODE: velocity.mode, CONTROL_HZ: velocity.hz,
                    PULSE_MS: velocity.pulse_ms}
        if action == STATUS:
            state, active, reason = self.controller.tracking_state(lease, request.get(DEADLINE), request.get(TARGET))
            return {ACTIVE: active, REASON: reason, **state_payload(state)}
        if action == RELEASE:
            self.controller.disarm_tracking(lease)
            return {}
        if action == TRACK:
            target = request.get(TARGET)
            if not isinstance(target, list) or len(target) != 2:
                return {CODE: REJECTED}
            result = self.controller.track(*target, lease, request.get(DEADLINE))
            return {CODE: result.code, POSITION: result.position.values() if result.position else None}
        return {CODE: REJECTED}

    def close(self):
        self.server.close()
