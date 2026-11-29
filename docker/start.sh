#!/bin/bash
# Starts the virtual desktop, then PX4 SITL + Gazebo, the XRCE agent, the offboard
# controller and the keyboard teleop, each in its own tmux window (replaces the
# gnome-terminal windows the original launch files open on Ubuntu).
set -e
source /opt/ros/humble/setup.bash
source /root/px4_ros2_ws/install/setup.bash

# Virtual display shown in the browser at http://localhost:6080/vnc.html
# TigerVNC's Xvnc is the X server and the VNC server in one: it sends only the screen
# regions Gazebo actually redraws, instead of re-scanning the whole screen like x11vnc.
Xvnc :1 -geometry 1280x720 -depth 24 -SecurityTypes None -AlwaysShared \
  -FrameRate 60 -CompareFB 0 -localhost >/tmp/xvnc.log 2>&1 &
sleep 1
fluxbox >/tmp/fluxbox.log 2>&1 &
websockify --web /usr/share/novnc 6080 localhost:5901 >/tmp/novnc.log 2>&1 &

SRC='source /opt/ros/humble/setup.bash && source /root/px4_ros2_ws/install/setup.bash'
# Gazebo world (run.sh passes PX4_GZ_WORLD; default: showcase course)
export PX4_GZ_WORLD="${PX4_GZ_WORLD:-showcase}"
# Gazebo GUI with software OpenGL: Qt's threaded render loop and no vsync waits get more of
# the rendered frames onto the screen (measured ~20% more frames than the default loop)
export QSG_RENDER_LOOP=threaded vblank_mode=0
# PX4 runs headless whenever HEADLESS is set to anything (even 0), so unset it unless it is 1
HEADLESS_ENV=""
if [ "${HEADLESS:-0}" = "1" ]; then HEADLESS_ENV="HEADLESS=1"; fi
unset HEADLESS

tmux new-session -d -s px4 -n sitl \
  "cd /root/PX4-Autopilot && $HEADLESS_ENV make px4_sitl gz_x500; bash"
sleep 3
tmux new-window -t px4 -n agent "MicroXRCEAgent udp4 -p 8888; bash"
sleep 20
# No QGroundControl in the container: allow arming/offboard without a GCS link
tmux send-keys -t px4:sitl "param set NAV_DLL_ACT 0" Enter
tmux send-keys -t px4:sitl "param set COM_RCL_EXCEPT 4" Enter
# Send MAVLink to QGroundControl on the Mac (UDP 14550 on the Docker host)
MAC_IP=$(getent ahostsv4 host.docker.internal | awk 'NR==1{print $1}')
if [ -n "$MAC_IP" ]; then
  tmux send-keys -t px4:sitl "mavlink start -x -u 14557 -r 4000000 -f -t $MAC_IP -o 14550" Enter
fi
tmux new-window -t px4 -n controller \
  "$SRC && ros2 run px4_offboard velocity_offboard_control.py; bash"
tmux new-window -t px4 -n teleop \
  "$SRC && ros2 run px4_offboard teleop_keyboard.py; bash"

# Cinematic chase camera: once the Gazebo window is up, follow the drone from behind
# and keep it centred. Low gains = smooth, film-like camera motion.
if [ -z "$HEADLESS_ENV" ]; then
  (
    until gz topic -l 2>/dev/null | grep -q "^/gui/track$"; do sleep 3; done
    sleep 3
    gz topic -t /gui/track -m gz.msgs.CameraTrack -p \
      'track_mode: FOLLOW_LOOK_AT, follow_target: {name: "x500_0"}, track_target: {name: "x500_0"}, follow_offset: {x: -3.5, y: 0, z: 1.5}, follow_pgain: 0.08, track_pgain: 0.4'
    echo "Gazebo camera is following x500_0" >/tmp/follow.log
  ) &
fi

echo "PX4 stack started. Attach with: docker exec -it px4 tmux attach -t px4"
# Keep the container alive
tail -f /dev/null
