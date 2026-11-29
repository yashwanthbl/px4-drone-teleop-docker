# 🛸 PX4 Drone Teleoperation with ROS 2 (runs in Docker)

Fly a simulated drone with your keyboard. Everything runs inside **one Docker container**,
so you don't need to install ROS 2, PX4 or Gazebo on your computer. The 3D view opens in your
web browser.

**Built with:** ROS 2 Humble · PX4 Autopilot v1.17 · Gazebo Harmonic · Micro XRCE-DDS · Docker

<p align="center">
  <img src="docs/demo.gif" alt="Drone flying through the gates of the showcase course, controlled with the keyboard" width="720">
</p>
<p align="center"><em>Keyboard-controlled flight through the showcase course (shown at 1.5× speed)</em></p>

---

## ✨ What it does

- Starts a full drone simulation: **PX4 flight software + Gazebo physics + ROS 2**.
- Lets you **fly the drone with the keyboard**: take off, move, turn, climb and land.
- Shows the drone in a **3D course** (helipad, gates and pylons) with a camera that follows it.
- Optionally connects to **QGroundControl** to see the drone on a map.
- Can **record a demo video** of your flight.

---

## 📋 Requirements

| What | Details |
|---|---|
| Computer | Mac with Apple Silicon (M1/M2/M3/M4), tested. Linux or Windows with Docker should also work. |
| Memory (RAM) | 8 GB minimum, 16 GB recommended |
| Free disk space | About 15 GB |
| Software | [Docker Desktop](https://www.docker.com/products/docker-desktop/), installed and running |
| Internet | Needed once, for the first build |
| Time | First build takes 30–45 minutes (it compiles PX4). After that, start-up takes about 1 minute. |
| Optional | [QGroundControl](https://qgroundcontrol.com/), to see the drone on a map |

No ROS, PX4 or Linux knowledge is needed to run it. Basic terminal use is enough.

---

## 🚀 How to run it

**1. Download the project**

```bash
git clone https://github.com/yashwanthbl/px4-drone-teleop-docker.git
cd px4-drone-teleop-docker
```

**2. Build the Docker image** (only once, 30–45 minutes)

```bash
docker build -f docker/Dockerfile -t px4-teleop:humble .
```

**3. Start the simulation**

```bash
./docker/run.sh
```

This starts everything, opens the 3D view in your browser and connects your terminal to the
keyboard controls. The 3D view needs about 1–2 minutes to appear the first time.

**4. Fly!** Click inside the terminal (so it receives your key presses) and use:

| Key | Action |
|---|---|
| `SPACE` | Take off (to 2.5 m). Press again in the air to land. |
| `↑` `↓` `←` `→` (hold) | Move forward / back / left / right |
| `W` / `S` (hold) | Climb / descend |
| `A` / `D` (hold) | Turn left / right |
| `H` | Stop and hover |

**5. Stop the simulation**

```bash
docker stop px4
```

---

## 🎛️ Extra options

| Command | What it does |
|---|---|
| `WORLD=baylands ./docker/run.sh` | Fly in a detailed park instead of the course (looks great, but slower) |
| `HEADLESS=1 ./docker/run.sh` | Run without the 3D view (uses less CPU) |
| `./docker/record.sh 30` | Record 30 seconds of the 3D view to `media/` as an MP4 |
| `docker exec -it px4 tmux attach -t px4` | Reconnect to the keyboard controls |

**QGroundControl:** just open it while the simulation runs. It connects automatically.

**Inside the terminal session** there are four windows. Switch with `Ctrl-b` and then a number:
`0` PX4 console · `1` bridge · `2` controller · `3` keyboard. Leave with `Ctrl-b` then `d`.

---

## 🧠 How it works

```
 Keyboard ──► Teleop node ──► Controller node ──► Micro XRCE-DDS ──► PX4 autopilot ──► Gazebo
 (you)        reads keys       turns keys into      bridge between     flies the         physics +
              (ROS 2)          smooth velocity      ROS 2 and PX4      drone             3D view
                               commands (ROS 2)
```

- **Teleop node** (`teleop_keyboard.py`): reads your keys and sends the wanted speed and turn.
- **Controller node** (`velocity_offboard_control.py`): handles take-off, landing and arming,
  and smooths the commands so the drone speeds up and slows down gently.
- **PX4** is real drone flight software running in simulation ("offboard" mode).
- **Gazebo** simulates the physics and draws the 3D world.

---

## 📁 Project structure

```
docker/
  Dockerfile        Builds the container (ROS 2, PX4, Gazebo, bridge)
  run.sh            Starts the simulation and opens the controls
  start.sh          What runs inside the container at start-up
  record.sh         Records a demo video
  worlds/           The 3D course (showcase.sdf)
px4_offboard/       ROS 2 package: keyboard teleop + offboard controller
px4_bringup/        Launch files for a native Ubuntu setup
```

---

## 🛠️ Troubleshooting

| Problem | Fix |
|---|---|
| Keys do nothing | Click inside the terminal first. Press `SPACE` to take off; moving keys only work while flying. |
| 3D view is black | Wait 1–2 minutes after starting, then reload the browser page. |
| `run.sh: no such file` | Run it from the project folder (`cd px4-drone-teleop-docker`). |
| Docker won't start | Make sure Docker Desktop is open and you have about 15 GB free disk space. |
| The 3D view is not very smooth | Docker on a Mac has no graphics card access, so the view renders on the CPU (about 6–8 frames per second). On an Ubuntu PC with a GPU it runs at full speed. |

---

## 🙏 Credits

Based on [px4-drone-teleoperation](https://github.com/MechaMind-Labs/px4-drone-teleoperation)
by Kumar Utkarsh (MechaMind Labs), which runs natively on Ubuntu 22.04.

This version adds:
- a one-command **Docker setup** that runs on macOS (Apple Silicon)
- a **browser 3D view** with a follow camera and a custom course
- more **reliable keyboard control** (smooth movement, correct directions, clear feedback)
- **safer flight logic** (automatic take-off, land-before-disarm, protection against tipping over)

## 📄 License

MIT. See [LICENSE](LICENSE).
