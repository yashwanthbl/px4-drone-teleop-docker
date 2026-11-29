# Ubuntu 22.04 + ROS 2 Humble + Gazebo Harmonic + PX4 v1.17 SITL + Micro XRCE-DDS Agent
# Runs on Apple Silicon (arm64) through Docker Desktop. The Gazebo window is shown in the
# browser through noVNC at http://localhost:6080/vnc.html
FROM ros:humble-ros-base-jammy

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8
SHELL ["/bin/bash", "-c"]

# Build tools, ROS packages used by px4_offboard, and a virtual desktop (Xvfb + noVNC)
RUN apt-get update && apt-get install -y --no-install-recommends \
      git curl wget lsb-release gnupg sudo build-essential cmake ninja-build ccache \
      python3-pip python3-dev python3-colcon-common-extensions \
      libxml2-utils astyle file zip unzip rsync tmux less nano \
      ros-humble-joy ros-humble-joy-teleop ros-humble-twist-mux ros-humble-twist-mux-msgs \
      ros-humble-geometry-msgs ros-humble-nav-msgs ros-humble-trajectory-msgs \
      ros-humble-visualization-msgs ros-humble-sensor-msgs \
      xvfb x11vnc novnc websockify fluxbox xterm mesa-utils libgl1-mesa-dri \
    && rm -rf /var/lib/apt/lists/*

# Gazebo Harmonic (the simulator PX4 v1.17 uses for gz_x500)
RUN curl -sSL https://packages.osrfoundation.org/gazebo.gpg \
      -o /usr/share/keyrings/pkgs-osrf-archive-keyring.gpg \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/pkgs-osrf-archive-keyring.gpg] http://packages.osrfoundation.org/gazebo/ubuntu-stable jammy main" \
      > /etc/apt/sources.list.d/gazebo-stable.list \
 && apt-get update && apt-get install -y --no-install-recommends gz-harmonic \
 && rm -rf /var/lib/apt/lists/*

# PX4 Autopilot v1.17.0 (matches the px4_msgs version this repo pins)
WORKDIR /root
RUN git clone --depth 1 --branch v1.17.0 https://github.com/PX4/PX4-Autopilot.git \
 && cd PX4-Autopilot \
 && git submodule update --init --recursive --depth 1 --jobs 8
RUN pip3 install --no-cache-dir -r PX4-Autopilot/Tools/setup/requirements.txt \
 && pip3 install --no-cache-dir empy==3.3.4 pyros-genmsg
# Simulation libraries PX4's Gazebo plugins need (from PX4's Tools/setup/ubuntu.sh)
RUN apt-get update && apt-get install -y --no-install-recommends \
      bc libunwind-dev libeigen3-dev libopencv-dev pkg-config protobuf-compiler \
      libgstreamer-plugins-base1.0-dev gstreamer1.0-plugins-base gstreamer1.0-plugins-good \
    && rm -rf /var/lib/apt/lists/*
RUN cd PX4-Autopilot && make px4_sitl

# Micro XRCE-DDS Agent (bridge between PX4 and ROS 2)
RUN git clone --depth 1 --branch v2.4.3 https://github.com/eProsima/Micro-XRCE-DDS-Agent.git /tmp/agent \
 && cd /tmp/agent && mkdir build && cd build \
 && cmake .. -DCMAKE_BUILD_TYPE=Release \
 && make -j"$(nproc)" && make install && ldconfig \
 && rm -rf /tmp/agent

# ROS 2 workspace: px4_msgs + this repository's packages
RUN mkdir -p /root/px4_ros2_ws/src \
 && git clone --depth 1 --branch release/1.17 https://github.com/PX4/px4_msgs.git /root/px4_ros2_ws/src/px4_msgs
RUN source /opt/ros/humble/setup.bash \
 && cd /root/px4_ros2_ws && colcon build --packages-select px4_msgs
COPY px4_offboard /root/px4_ros2_ws/src/px4_offboard
COPY px4_bringup /root/px4_ros2_ws/src/px4_bringup
RUN source /opt/ros/humble/setup.bash \
 && cd /root/px4_ros2_ws && colcon build --packages-select px4_offboard px4_bringup

RUN echo "source /opt/ros/humble/setup.bash" >> /root/.bashrc \
 && echo "source /root/px4_ros2_ws/install/setup.bash" >> /root/.bashrc

# Smoother browser view (TigerVNC instead of Xvfb + x11vnc) and ffmpeg for recording demo videos
RUN apt-get update && apt-get install -y --no-install-recommends \
      tigervnc-standalone-server ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Showcase world: lawn + helipad + slalom gates (light geometry, smooth with CPU rendering)
COPY docker/worlds/showcase.sdf /root/PX4-Autopilot/Tools/simulation/gz/worlds/showcase.sdf

# Demo look: full-screen Gazebo with only the 3D view, borderless window, no taskbar
COPY docker/gui.config /root/.gz/sim/8/gui.config
COPY docker/fluxbox-apps /root/.fluxbox/apps
COPY docker/fluxbox-init /root/.fluxbox/init

COPY docker/start.sh /usr/local/bin/start.sh
RUN chmod +x /usr/local/bin/start.sh

ENV DISPLAY=:1
EXPOSE 6080
CMD ["/usr/local/bin/start.sh"]
