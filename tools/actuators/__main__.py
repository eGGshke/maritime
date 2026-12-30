"""ROS 2 транспорт команд, watchdog работает независимо от клиента Foxglove."""

import signal
from time import monotonic

import rclpy
from rclpy.clock import Clock, ClockType
from rclpy.node import Node
from rclpy.signals import SignalHandlerOptions
from mavros_msgs.srv import CommandLong
from maritime_actuator_interfaces.srv import ActuatorHold

from . import (
    COMMAND_FAILED, COMMAND_SERVICE, COMMAND_TIMEOUT_S, CONTROL_SERVICE, MAIN_MODULE, MAV_RESULT_ACCEPTED, NODE_NAME,
    SET_SERVO, SHUTDOWN_INCOMPLETE, SHUTDOWN_TIMEOUT_S, TICK_S,
)
from .controller import Controller, Settings


class Actuators(Node):
    def __init__(self, settings):
        super().__init__(NODE_NAME)
        self.controller = Controller(settings)
        self.client = self.create_client(CommandLong, COMMAND_SERVICE)
        self.service = self.create_service(ActuatorHold, CONTROL_SERVICE, self._request)
        self.timer = self.create_timer(TICK_S, self._tick, clock=Clock(clock_type=ClockType.STEADY_TIME))
        self.future = None
        self.deadline = 0.0
        self.stopping = False

    def _request(self, request, response):
        response.success, response.message = self.controller.request(
            request.target, request.token, request.action, monotonic(), not self.stopping and self.client.service_is_ready())
        return response

    def _complete(self, success, now):
        command = self.controller.inflight
        self.future = None
        self.controller.complete(success, now)
        if not success:
            self.get_logger().warning(COMMAND_FAILED % (command.target, command.direction))

    def _tick(self):
        now = monotonic()
        self.controller.expire(now)
        if self.future is not None:
            if self.future.done():
                try:
                    response = self.future.result()
                    success = response is not None and response.success and response.result == MAV_RESULT_ACCEPTED
                except Exception:
                    success = False
                self._complete(success, now)
            elif now >= self.deadline:
                self.client.remove_pending_request(self.future)
                self._complete(False, now)
            else:
                return
        command = self.controller.next_command(now, self.client.service_is_ready())
        if command is not None:
            request = CommandLong.Request(command=SET_SERVO, broadcast=False, confirmation=0,
                                          param1=float(command.channel), param2=float(command.pwm))
            try:
                self.future = self.client.call_async(request)
                self.deadline = now + COMMAND_TIMEOUT_S
            except Exception:
                self._complete(False, now)

    def shutdown(self):
        self.stopping = True
        self.controller.stop(monotonic())
        deadline = monotonic() + SHUTDOWN_TIMEOUT_S
        while not self.controller.idle and monotonic() < deadline:
            rclpy.spin_once(self, timeout_sec=TICK_S)
        if not self.controller.idle:
            self.get_logger().warning(SHUTDOWN_INCOMPLETE)


def main():
    settings = Settings.load()
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    node = Actuators(settings)
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        while not stopping and rclpy.ok():
            rclpy.spin_once(node, timeout_sec=TICK_S)
    finally:
        if rclpy.ok():
            node.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == MAIN_MODULE:
    main()
