#!/usr/bin/env python3

import time, math, rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, QoSReliabilityPolicy, QoSHistoryPolicy, QoSDurabilityPolicy

from px4_msgs.msg import (
    OffboardControlMode,
    TrajectorySetpoint,
    VehicleCommand,
    VehicleStatus,
    VehicleAttitude,
    VehicleLocalPosition,
)
from geometry_msgs.msg import Twist
from std_msgs.msg import Bool

SETPOINT_RATE_HZ = 50.0
SETPOINT_WARMUP_COUNT = 30
INACTIVITY_TIMEOUT = 5.0  # seconds
VEL_LIMIT_XY = 3.0
VEL_LIMIT_Z = 2.0
YAW_RATE_LIMIT = 2.0

# Smoothing: limit how fast the commanded velocity may change (per second)
ACCEL_XY = 1.5    # m/s^2
ACCEL_Z = 1.5     # m/s^2
ACCEL_YAW = 3.0   # rad/s^2

# Automatic take-off after arming (NED: negative z is up)
TAKEOFF_ALT = 2.5        # m above the arming point
TAKEOFF_VZ = -1.0        # m/s
GROUND_CLEARANCE = 0.5   # m; below this, horizontal/yaw commands are ignored (avoids tipping)

# Disarm after landing. PX4's land detector in SITL sometimes never reports "landed",
# so once the drone is clearly on the ground we force the disarm.
ON_GROUND_HEIGHT = 0.2   # m above the arming point
ON_GROUND_TIME = 2.0     # s at rest before disarming
FORCE_DISARM = 21196.0   # PX4 magic number for a forced arm/disarm


def approach(current, target, max_step):
    """Move current toward target by at most max_step."""
    if target > current:
        return min(target, current + max_step)
    return max(target, current - max_step)


class PX4Offboard(Node):
    def __init__(self):
        super().__init__('px4_offboard_teleop')

        qos = QoSProfile(
            reliability=QoSReliabilityPolicy.BEST_EFFORT,
            durability=QoSDurabilityPolicy.TRANSIENT_LOCAL,
            history=QoSHistoryPolicy.KEEP_LAST,
            depth=5
        )

        # Publishers
        self.ctrl_mode_pub = self.create_publisher(OffboardControlMode, '/fmu/in/offboard_control_mode', qos)
        self.setpoint_pub = self.create_publisher(TrajectorySetpoint, '/fmu/in/trajectory_setpoint', qos)
        self.cmd_pub = self.create_publisher(VehicleCommand, '/fmu/in/vehicle_command', qos)

        # Subscribers
        self.create_subscription(VehicleStatus, '/fmu/out/vehicle_status_v1', self.status_cb, qos)
        self.create_subscription(VehicleAttitude, '/fmu/out/vehicle_attitude', self.att_cb, qos)
        self.create_subscription(VehicleLocalPosition, '/fmu/out/vehicle_local_position_v1', self.pos_cb, qos)
        self.create_subscription(Twist, '/offboard_velocity_cmd', self.vel_cb, qos)
        self.create_subscription(Bool, '/arm_message', self.arm_cb, qos)

        # Internal state
        self.vx = self.vy = self.vz = self.yawspeed = 0.0
        # Smoothed (acceleration-limited) versions of the commands above
        self.s_vx = self.s_vy = self.s_vz = self.s_yawspeed = 0.0
        self.yaw = 0.0  # Current yaw from vehicle
        self.z = 0.0             # Current altitude (NED z) from vehicle
        self.arm_z = 0.0         # Altitude when armed
        self.taking_off = False
        self.landing = False
        self.arm_confirmed = False   # PX4 has reported ARMED since our arm command
        self.vz_meas = 0.0           # Measured vertical speed
        self.ground_since = None     # When the drone came to rest on the ground while landing
        self.target_yaw = 0.0  # Desired yaw setpoint
        self.use_yaw_position = False  # Flag to switch between rate and position control
        self.status = VehicleStatus()
        self.offboard_active = False
        self.armed = False
        self.warmed_up = False
        self.last_cmd_time = time.time()
        self.last_yaw_update = time.time()

        # Timer
        self.create_timer(1.0 / SETPOINT_RATE_HZ, self.loop)
        self.get_logger().info("PX4 Offboard Teleop Node initialized.")

    # -------------------- Callbacks --------------------
    def status_cb(self, msg):
        """Keep our idea of 'armed' in sync with what PX4 actually reports."""
        self.status = msg
        px4_armed = msg.arming_state == VehicleStatus.ARMING_STATE_ARMED
        if px4_armed:
            if not self.armed:
                # PX4 is armed but we thought not (e.g. a disarm PX4 refused, or this node restarted)
                self.get_logger().info("PX4 is armed - taking control again")
                self.armed = True
                self.warmed_up = True
            self.arm_confirmed = True
        elif self.armed and self.arm_confirmed:
            # PX4 disarmed (after landing, or auto-disarm)
            self.get_logger().info("PX4 disarmed")
            self.reset_state()

    def reset_state(self):
        self.armed = False
        self.arm_confirmed = False
        self.taking_off = False
        self.landing = False
        self.warmed_up = False
        self.offboard_active = False
        self.vx = self.vy = self.vz = self.yawspeed = 0.0
        self.s_vx = self.s_vy = self.s_vz = self.s_yawspeed = 0.0

    def att_cb(self, msg):
        q = msg.q
        if len(q) == 4:
            w, x, y, z = q
            self.yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))

    def pos_cb(self, msg):
        self.z = msg.z
        self.vz_meas = msg.vz

    def vel_cb(self, msg: Twist):
        """Handle velocity commands from teleop."""
        self.last_cmd_time = time.time()

        self.vx = max(-VEL_LIMIT_XY, min(VEL_LIMIT_XY, msg.linear.x))
        self.vy = max(-VEL_LIMIT_XY, min(VEL_LIMIT_XY, msg.linear.y))
        self.vz = max(-VEL_LIMIT_Z, min(VEL_LIMIT_Z, msg.linear.z))
        self.yawspeed = max(-YAW_RATE_LIMIT, min(YAW_RATE_LIMIT, msg.angular.z))

        # Start offboard mode on first velocity command (if armed)
        if not self.warmed_up and self.armed:
            self.start_offboard()

    def arm_cb(self, msg: Bool):
        """Handle external arm/disarm command"""
        if msg.data and self.armed and self.landing:
            # Arm pressed again while landing: cancel the landing and take back control
            self.get_logger().info("Landing cancelled - back to Offboard control")
            self.landing = False
            self.warmed_up = False
            self.start_offboard()
            return

        if not msg.data and self.armed and (self.arm_z - self.z) > GROUND_CLEARANCE:
            # PX4 refuses to disarm in the air, so land instead (PX4 disarms after touchdown)
            self.get_logger().info("Disarm requested in the air - LANDING")
            self.publish_cmd(VehicleCommand.VEHICLE_CMD_NAV_LAND)
            self.landing = True
            self.taking_off = False
            return

        if msg.data and not self.armed:
            self.get_logger().info("ARM command received")
            self.start_offboard()  # Prepare offboard mode
            time.sleep(0.2)
            self.publish_cmd(VehicleCommand.VEHICLE_CMD_COMPONENT_ARM_DISARM, param1=1.0)
            self.armed = True
            self.arm_z = self.z
            self.taking_off = True
            self.get_logger().info(f"ARMED - taking off to {TAKEOFF_ALT:.1f} m")
            
        elif not msg.data and self.armed:
            self.get_logger().info("DISARM command received")
            # On the ground (checked above), so force it: PX4's land detector may never say "landed"
            self.publish_cmd(VehicleCommand.VEHICLE_CMD_COMPONENT_ARM_DISARM, param1=0.0, param2=FORCE_DISARM)
            self.reset_state()
            self.get_logger().info("DISARMED")
            # If PX4 refuses, status_cb sees it is still armed and takes control again

    # -------------------- Helpers --------------------
    def micros(self):
        return int(self.get_clock().now().nanoseconds / 1000)

    def publish_mode(self):
        msg = OffboardControlMode()
        msg.timestamp = self.micros()
        msg.position = False
        msg.velocity = True
        msg.acceleration = False
        msg.attitude = False
        msg.body_rate = False
        self.ctrl_mode_pub.publish(msg)

    def publish_setpoint(self, vx, vy, vz, yawspeed):
        msg = TrajectorySetpoint()
        msg.timestamp = self.micros()
        msg.position = [float('nan')] * 3
        msg.velocity = [vx, vy, vz]
        msg.acceleration = [float('nan')] * 3
        msg.jerk = [float('nan')] * 3
        msg.yaw = float('nan')  # We're using yawspeed, not absolute yaw
        msg.yawspeed = yawspeed
        self.setpoint_pub.publish(msg)

    def publish_cmd(self, cmd, **params):
        m = VehicleCommand()
        m.timestamp = self.micros()
        m.command = cmd
        m.target_system = 1
        m.target_component = 1
        m.source_system = 1
        m.source_component = 1
        m.from_external = True
        for k in ["param1","param2","param3","param4","param5","param6","param7"]:
            setattr(m, k, params.get(k, 0.0))
        self.cmd_pub.publish(m)

    # -------------------- Sequence Control --------------------
    def start_offboard(self):
        """Send dummy setpoints before activating OFFBOARD."""
        if self.warmed_up:
            return
        self.get_logger().info("Warming up Offboard mode...")
        for _ in range(SETPOINT_WARMUP_COUNT):
            self.publish_mode()
            self.publish_setpoint(0.0, 0.0, 0.0, 0.0)
            time.sleep(1.0 / SETPOINT_RATE_HZ)
        
        self.get_logger().info("Requesting OFFBOARD mode...")
        self.publish_cmd(VehicleCommand.VEHICLE_CMD_DO_SET_MODE, param1=1.0, param2=6.0)
        self.warmed_up = True
        time.sleep(0.2)
        self.get_logger().info("Offboard mode ready!")

    # -------------------- Main Loop --------------------
    def loop(self):
        now = time.time()
        self.publish_mode()

        # After a landing, disarm once the drone has rested on the ground for a moment
        if self.armed and self.landing:
            on_ground = (self.arm_z - self.z) < ON_GROUND_HEIGHT and abs(self.vz_meas) < 0.15
            if not on_ground:
                self.ground_since = None
            elif self.ground_since is None:
                self.ground_since = now
            elif now - self.ground_since > ON_GROUND_TIME:
                self.get_logger().info("Landed - disarming")
                self.publish_cmd(VehicleCommand.VEHICLE_CMD_COMPONENT_ARM_DISARM,
                                 param1=0.0, param2=FORCE_DISARM)
                self.reset_state()
                self.ground_since = None

        # Track whether PX4 is in Offboard mode right now (it leaves it when landing)
        self.offboard_active = self.status.nav_state == VehicleStatus.NAVIGATION_STATE_OFFBOARD

        # If not yet Offboard or not armed, hold still
        if not self.offboard_active or not self.armed:
            self.publish_setpoint(0.0, 0.0, 0.0, 0.0)
            return

        # Inactivity safety timeout - hover if no commands
        if (now - self.last_cmd_time) > INACTIVITY_TIMEOUT:
            self.get_logger().warn("No teleop input - entering hover failsafe...", throttle_duration_sec=2.0)
            self.vx = self.vy = self.vz = self.yawspeed = 0.0

        # Targets from teleop, adjusted for take-off and ground safety
        t_vx, t_vy, t_vz, t_yaw = self.vx, self.vy, self.vz, self.yawspeed
        height = self.arm_z - self.z   # metres above the arming point
        if self.taking_off:
            if height >= TAKEOFF_ALT or self.vz > 0.0:   # reached altitude, or user pressed descend
                self.taking_off = False
                self.get_logger().info(f"Take-off complete at {height:.1f} m - hovering")
            elif self.vz == 0.0:
                t_vz = TAKEOFF_VZ
        if height < GROUND_CLEARANCE:
            t_vx = t_vy = t_yaw = 0.0

        # Ramp toward the targets for smooth starts and stops
        dt = 1.0 / SETPOINT_RATE_HZ
        self.s_vx = approach(self.s_vx, t_vx, ACCEL_XY * dt)
        self.s_vy = approach(self.s_vy, t_vy, ACCEL_XY * dt)
        self.s_vz = approach(self.s_vz, t_vz, ACCEL_Z * dt)
        self.s_yawspeed = approach(self.s_yawspeed, t_yaw, ACCEL_YAW * dt)

        # Rotate body frame (x forward, y left) → world frame (NED: x north, y east).
        # Body "left" is -east when facing north, so y is flipped.
        cy, sy = math.cos(self.yaw), math.sin(self.yaw)
        wx = self.s_vx * cy + self.s_vy * sy
        wy = self.s_vx * sy - self.s_vy * cy
        wz = self.s_vz

        self.publish_setpoint(wx, wy, wz, self.s_yawspeed)

        # Debug logging
        if abs(self.s_yawspeed) > 0.01:
            self.get_logger().info(
                f"ROTATING: yaw_rate={self.s_yawspeed:.3f} rad/s | current_yaw={math.degrees(self.yaw):.1f}°",
                throttle_duration_sec=0.3,
            )
        else:
            self.get_logger().info(
                f"Setpoint: vx={wx:.2f}, vy={wy:.2f}, vz={wz:.2f}",
                throttle_duration_sec=0.5,
            )


def main(args=None):
    rclpy.init(args=args)
    node = PX4Offboard()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        node.get_logger().info("PX4 Offboard Teleop node shutting down...")
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()