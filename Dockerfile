# syntax=docker/dockerfile:1
FROM ubuntu:26.04 AS python-base
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/maritime

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates build-essential python3 python3-dev python3-venv \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt foxglove/requirements-mavlink.txt /tmp/requirements/
RUN python3 -m venv --system-site-packages .venv \
    && .venv/bin/python -m pip install --no-cache-dir \
        -r /tmp/requirements/requirements.txt -r /tmp/requirements/requirements-mavlink.txt

# Независимый клиент MAVLink Router: Gazebo и ROS2 для него не нужны.
FROM python-base AS mavlink
COPY tools/mavlink/ tools/mavlink/
COPY docker/mavlink-entrypoint.sh docker/mavlink-entrypoint.sh
ENTRYPOINT ["/bin/bash", "/opt/maritime/docker/mavlink-entrypoint.sh"]
CMD []

# Объединение WebSocket-потоков без Gazebo, DDS и преобразования данных.
FROM python-base AS maritime_bridge
COPY tools/maritime_bridge/ tools/maritime_bridge/
ENTRYPOINT [".venv/bin/python", "-u", "-m", "tools.maritime_bridge"]
CMD []

# Нативные Linux-плагины собираются в образе с тем же SDK, который их загружает.
FROM python-base AS simulator
RUN apt-get update && apt-get install -y --no-install-recommends curl gnupg \
    && curl -fsSL https://packages.osrfoundation.org/gazebo.gpg -o /usr/share/keyrings/pkgs-osrf-archive-keyring.gpg \
    && printf 'deb [arch=%s signed-by=/usr/share/keyrings/pkgs-osrf-archive-keyring.gpg] https://packages.osrfoundation.org/gazebo/ubuntu-stable resolute main\n' \
        "$(dpkg --print-architecture)" > /etc/apt/sources.list.d/gazebo-stable.list \
    && apt-get update && apt-get install -y --no-install-recommends \
        gz-jetty libgz-sim10-dev libgz-gui10-dev libgz-common7-graphics-dev \
        cmake pkg-config git lsof procps iproute2 mesa-utils libgl1-mesa-dri \
        libeigen3-dev libxcb-cursor0 python3-gz-transport15 python3-gz-msgs12 \
    && rm -rf /var/lib/apt/lists/*
COPY . .
ARG MARITIME_BUILD_JOBS=4
RUN ./build.command
CMD ["./start.command", "--headless"]

# Официальный ROS2-образ уже содержит правильный apt-репозиторий Resolute.
# Используем удалённый MAVROS; второй экземпляр автопилотного моста не запускаем.
FROM ros:lyrical-ros-base-resolute AS ros2
RUN apt-get update && apt-get install -y --no-install-recommends \
        ros-lyrical-rmw-cyclonedds-cpp ros-lyrical-mavros-msgs \
        ros-lyrical-foxglove-bridge ros-lyrical-xacro ros-lyrical-robot-state-publisher \
        ros-lyrical-sensor-msgs-py ros-lyrical-tf2-msgs \
        ros-lyrical-ament-cmake ros-lyrical-rosidl-default-generators \
        ros-lyrical-rosidl-default-runtime python3-colcon-common-extensions \
        build-essential cmake iproute2 iputils-ping tcpdump \
    && rm -rf /var/lib/apt/lists/*
COPY tools/actuators/interfaces/ /opt/maritime-ros/src/maritime_actuator_interfaces/
COPY bridge/camera/interfaces/ /opt/maritime-ros/src/maritime_camera_interfaces/
RUN /bin/bash -c 'source /opt/ros/lyrical/setup.bash && cd /opt/maritime-ros && colcon build --merge-install \
    && source install/local_setup.bash && ros2 interface show maritime_camera_interfaces/srv/CameraControl >/dev/null \
    && ros2 interface show maritime_actuator_interfaces/srv/ActuatorHold >/dev/null'
COPY tools/actuators/ /opt/maritime/tools/actuators/
COPY docker/ros2-entrypoint.sh /opt/maritime/docker/ros2-entrypoint.sh
ENV RMW_IMPLEMENTATION=rmw_cyclonedds_cpp PYTHONUNBUFFERED=1
WORKDIR /opt/maritime
ENTRYPOINT ["/ros_entrypoint.sh", "/bin/bash", "/opt/maritime/docker/ros2-entrypoint.sh"]

# Отдельный процесс получает только собственные параметры камеры, не переменные приводов.
FROM ros2 AS camera
RUN apt-get update && apt-get install -y --no-install-recommends python3-av python3-pil python3-requests \
    && rm -rf /var/lib/apt/lists/*
COPY bridge/__init__.py bridge/__init__.py
COPY bridge/camera/ bridge/camera/
COPY tools/head_tracking/ tools/head_tracking/
COPY docker/camera-entrypoint.sh docker/camera-entrypoint.sh
ENTRYPOINT ["/ros_entrypoint.sh", "/bin/bash", "/opt/maritime/docker/camera-entrypoint.sh"]
CMD []


# OpenTrack не получает учётных данных камеры, ROS2 и ISAPI ему не нужны.
FROM ubuntu:26.04 AS head_tracking
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/maritime
RUN apt-get update && apt-get install -y --no-install-recommends python3 \
    && rm -rf /var/lib/apt/lists/*
COPY tools/head_tracking/ tools/head_tracking/
ENTRYPOINT ["python3", "-u", "-m", "tools.head_tracking"]
CMD ["serve"]
