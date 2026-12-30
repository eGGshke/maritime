import logging
import os
from time import monotonic

import rclpy
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CompressedImage
from maritime_camera_interfaces.msg import CameraState
from maritime_camera_interfaces.srv import CameraControl

from tools.head_tracking import ENV_CAMERA_SOCKET
from tools.head_tracking.ipc import IPCError
from .tracking_ipc import TrackingEndpoint

from . import (
    CAMERA_QOS_DEPTH, CONTROL_SERVICE, DISCOVERY_INTERVAL_S, DISCOVERY_S, EXECUTOR_THREADS, FRAME_ID, FRAME_INTERVAL_S,
    IMAGE_TOPIC, IMAGE_TYPE, JPEG_FORMAT, LOG_CAMERA_AUTH, LOG_CAMERA_CONFIG, LOG_EXTERNAL_VIDEO, LOG_FORMAT,
    LOG_VIDEO_TYPE_CONFLICT, LOG_TRACKING_IPC, MAIN_MODULE,
    MSG_DISABLED, NODE_NAME, NS_PER_S, STATE_INTERVAL_S, STATE_TOPIC,
)
from .config import AuthGate, CameraConfig, MotionConfig
from .controller import PTZController
from .isapi import ISAPIClient
from .video import VideoSource


class CameraNode(Node):
    def __init__(self, config):
        super().__init__(NODE_NAME)
        self.config, self.gate = config, AuthGate()
        self.controller = self.video = self.image_pub = self.tracking_endpoint = None
        self.disabled_status = MSG_DISABLED
        self.auth_reported = self.external_reported = False
        self.discover_at = monotonic() + DISCOVERY_S
        self.image_group = MutuallyExclusiveCallbackGroup()
        self.service_group = ReentrantCallbackGroup()
        self.state_pub = self.create_publisher(CameraState, STATE_TOPIC, CAMERA_QOS_DEPTH)
        self.state_timer = self.create_timer(STATE_INTERVAL_S, self._publish_state)
        if config is None:
            self.get_logger().warning(LOG_CAMERA_CONFIG)
            return
        self.video = VideoSource(config, self.gate)
        try:
            motion = MotionConfig.from_env()
        except ValueError as error:
            self.disabled_status = str(error)
            self.get_logger().error(self.disabled_status)
        else:
            self.controller = PTZController(ISAPIClient(config, self.gate, timeout=motion.http_timeout_s), self.gate, motion)
            self.controller.start()
            path = os.environ.get(ENV_CAMERA_SOCKET)
            if path:
                try:
                    self.tracking_endpoint = TrackingEndpoint(self.controller, path)
                except (OSError, IPCError):
                    self.get_logger().warning(LOG_TRACKING_IPC)
            self.control = self.create_service(CameraControl, CONTROL_SERVICE, self._control,
                                               callback_group=self.service_group)
        self.video.start()
        self.discovery = self.create_timer(DISCOVERY_INTERVAL_S, self._discover, callback_group=self.image_group)
        self.image_timer = self.create_timer(FRAME_INTERVAL_S, self._publish_image, callback_group=self.image_group)

    def _discover(self):
        if monotonic() < self.discover_at:
            return
        others = [info for info in self.get_publishers_info_by_topic(IMAGE_TOPIC)
                  if info.node_name != self.get_name() or info.node_namespace != self.get_namespace()]
        if others or self.gate.blocked.is_set():
            self.video.enable(False)
            if self.image_pub is not None:
                self.destroy_publisher(self.image_pub)
                self.image_pub = None
            if others and not self.external_reported:
                if all(info.topic_type == IMAGE_TYPE for info in others):
                    self.get_logger().info(LOG_EXTERNAL_VIDEO)
                else:
                    self.get_logger().warning(LOG_VIDEO_TYPE_CONFLICT)
            self.external_reported = bool(others)
        elif self.image_pub is None:
            self.external_reported = False
            qos = QoSProfile(depth=CAMERA_QOS_DEPTH, reliability=ReliabilityPolicy.BEST_EFFORT)
            self.image_pub = self.create_publisher(CompressedImage, IMAGE_TOPIC, qos)
            self.video.enable(True)

    def _publish_image(self):
        if self.image_pub is None:
            return
        frame = self.video.take()
        if frame is None:
            return
        message = CompressedImage()
        message.header.frame_id = FRAME_ID
        message.header.stamp.sec, message.header.stamp.nanosec = divmod(frame.stamp_ns, NS_PER_S)
        message.format = JPEG_FORMAT
        message.data = frame.data
        self.image_pub.publish(message)

    def _publish_state(self):
        message = CameraState()
        if self.controller is None:
            message.status = self.disabled_status
        else:
            state = self.controller.snapshot()
            message.control_available, message.busy, message.stop_available = state.available, state.busy, state.stop_available
            message.status = state.status
            if state.position is not None:
                message.position_valid = True
                message.azimuth, message.elevation, message.absolute_zoom = state.position.values()
        if self.gate.blocked.is_set() and not self.auth_reported:
            self.get_logger().error(LOG_CAMERA_AUTH)
            self.auth_reported = True
        self.state_pub.publish(message)

    def _control(self, request, response):
        result = self.controller.manual(request.action)
        response.success, response.result, response.message = result.success, result.code, result.message
        return response

    def close(self):
        if self.tracking_endpoint is not None:
            self.tracking_endpoint.close()
        if self.controller is not None:
            self.controller.close()
        if self.video is not None:
            self.video.close()


def main():
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    rclpy.init()
    node = CameraNode(CameraConfig.from_env())
    executor = MultiThreadedExecutor(num_threads=EXECUTOR_THREADS)
    executor.add_node(node)
    try:
        executor.spin()
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.close()
        executor.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == MAIN_MODULE:
    main()
