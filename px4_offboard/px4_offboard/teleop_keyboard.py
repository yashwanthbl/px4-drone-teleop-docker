#!/usr/bin/env python3
"""Keyboard teleop for the PX4 offboard velocity controller.

Keys (hold to move, release to stop):
    SPACE        arm (auto take-off to ~2.5 m) / disarm
    W / S        climb / descend
    Arrow keys   forward / backward / left / right
    A / D        yaw left / right
    H            hover (stop everything)

Terminals only report key presses, not releases, so a key counts as "held"
for a short window after each press. The first press gets a longer window so
the motion does not stop during the operating system's key-repeat delay.
"""
import os
import select
import sys
import termios
import time
import tty

import rclpy
from geometry_msgs.msg import Twist
from px4_msgs.msg import VehicleStatus
from rclpy.node import Node
from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
from std_msgs.msg import Bool

# Speeds (body frame: x forward, y left; z is NED, so negative = up)
XY_VELOCITY = 1.0      # m/s
Z_VELOCITY = 0.8       # m/s
YAW_RATE = 1.0         # rad/s

# Key hold windows (terminal has no key-release events)
FIRST_PRESS_HOLD = 0.55  # s, longer than the macOS key-repeat delay (~0.4 s)
REPEAT_HOLD = 0.20       # s, longer than the key-repeat interval

LOOP_HZ = 30.0

ARROWS = {b'A': 'up', b'B': 'down', b'C': 'right', b'D': 'left'}
LETTERS = {'w': 'w', 's': 's', 'a': 'a', 'd': 'd'}
OPPOSITE = {'up': 'down', 'down': 'up', 'left': 'right', 'right': 'left',
            'w': 's', 's': 'w', 'a': 'd', 'd': 'a'}


class KeyboardTeleop(Node):
    def __init__(self):
        super().__init__('keyboard_teleop')

        qos = QoSProfile(
            reliability=QoSReliabilityPolicy.BEST_EFFORT,
            durability=QoSDurabilityPolicy.TRANSIENT_LOCAL,
            history=QoSHistoryPolicy.KEEP_LAST,
            depth=5,
        )
        self.pub = self.create_publisher(Twist, '/offboard_velocity_cmd', qos)
        self.arm_pub = self.create_publisher(Bool, '/arm_message', qos)
        # Real arming state from PX4, so SPACE always does the right thing
        self.px4_armed = None
        self.create_subscription(VehicleStatus, '/fmu/out/vehicle_status_v1', self.status_cb, qos)

        self.fd = sys.stdin.fileno()
        self.pending = b''          # incomplete escape sequence carried over
        self.held = {}              # key -> time the hold expires
        self.armed = False

        log = self.get_logger().info
        log('=' * 50)
        log('Drone Keyboard Teleop Ready!')
        log('=' * 50)
        log('SPACE       = Arm + take-off  /  Land (in the air)  /  Disarm (on the ground)')
        log('W / S       = Climb / Descend (hold)')
        log('Arrow keys  = Forward / Back / Left / Right (hold)')
        log('A / D       = Yaw left / right (hold)')
        log('H           = Hover (stop)')
        log('=' * 50)

        self.timer = self.create_timer(1.0 / LOOP_HZ, self.loop)

    def status_cb(self, msg):
        self.px4_armed = msg.arming_state == VehicleStatus.ARMING_STATE_ARMED

    # ---------------------------------------------------------------- input
    def read_keys(self):
        """Read every byte waiting on stdin and turn it into key names."""
        data = self.pending
        while select.select([self.fd], [], [], 0)[0]:
            chunk = os.read(self.fd, 1024)
            if not chunk:
                break
            data += chunk
        self.pending = b''

        keys = []
        i = 0
        while i < len(data):
            b = data[i:i + 1]
            if b == b'\x1b':
                # Arrow keys: ESC [ A  or  ESC O A (application cursor mode, used by tmux)
                if i + 2 >= len(data):
                    self.pending = data[i:]   # wait for the rest of the sequence
                    break
                if data[i + 1:i + 2] in (b'[', b'O') and data[i + 2:i + 3] in ARROWS:
                    keys.append(ARROWS[data[i + 2:i + 3]])
                    i += 3
                    continue
                i += 1
                continue
            ch = b.decode(errors='ignore').lower()
            if ch == '\x03':
                raise KeyboardInterrupt()
            if ch == ' ':
                keys.append('space')
            elif ch == 'h':
                keys.append('hover')
            elif ch in LETTERS:
                keys.append(LETTERS[ch])
            i += 1
        return keys

    def press(self, key, now):
        still_held = self.held.get(key, 0.0) > now
        self.held[key] = now + (REPEAT_HOLD if still_held else FIRST_PRESS_HOLD)
        self.held.pop(OPPOSITE.get(key), None)

    def is_held(self, key, now):
        return self.held.get(key, 0.0) > now

    # ----------------------------------------------------------------- loop
    def loop(self):
        now = time.time()

        for key in self.read_keys():
            if key == 'space':
                armed_now = self.px4_armed if self.px4_armed is not None else self.armed
                self.armed = not armed_now
                self.arm_pub.publish(Bool(data=self.armed))
                self.held.clear()
                self.get_logger().info(
                    '*** ARM - taking off ***' if self.armed
                    else '*** LAND / DISARM (lands first if flying) ***')
            elif key == 'hover':
                self.held.clear()
                self.get_logger().info('Hover')
            else:
                self.press(key, now)

        vx = vy = vz = yaw = 0.0
        if self.is_held('up', now):
            vx = XY_VELOCITY
        elif self.is_held('down', now):
            vx = -XY_VELOCITY
        if self.is_held('left', now):
            vy = XY_VELOCITY
        elif self.is_held('right', now):
            vy = -XY_VELOCITY
        if self.is_held('w', now):
            vz = -Z_VELOCITY
        elif self.is_held('s', now):
            vz = Z_VELOCITY
        # Yaw: positive yaw rate turns clockwise (NED), so A (left) is negative
        if self.is_held('a', now):
            yaw = -YAW_RATE
        elif self.is_held('d', now):
            yaw = YAW_RATE

        # Show what the held keys are doing, so you can see the keyboard works
        moves = [name for cond, name in (
            (vx > 0, 'forward'), (vx < 0, 'back'), (vy > 0, 'left'), (vy < 0, 'right'),
            (vz < 0, 'climb'), (vz > 0, 'descend'), (yaw < 0, 'yaw-left'), (yaw > 0, 'yaw-right'),
        ) if cond]
        if moves and self.px4_armed is False:
            self.get_logger().warn('Drone is NOT armed - press SPACE to take off first',
                                   throttle_duration_sec=1.0)
        elif moves:
            self.get_logger().info('Moving: ' + ' + '.join(moves), throttle_duration_sec=0.5)

        twist = Twist()
        twist.linear.x = vx
        twist.linear.y = vy
        twist.linear.z = vz
        twist.angular.z = yaw
        self.pub.publish(twist)


def main(args=None):
    settings = termios.tcgetattr(sys.stdin)
    tty.setcbreak(sys.stdin.fileno())

    rclpy.init(args=args)
    node = KeyboardTeleop()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, settings)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
