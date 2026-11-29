#!/bin/bash
# Start (or restart) the PX4 + ROS 2 simulation on macOS and open the keyboard teleop.
#
#   ./docker/run.sh                  showcase course (helipad + slalom gates), view in the browser
#   WORLD=default ./docker/run.sh    plain grey world (lightest)
#   WORLD=baylands ./docker/run.sh   other PX4 worlds: baylands (detailed park, slower), lawn, forest, walls
#   HEADLESS=1 ./docker/run.sh       no Gazebo window at all
set -e
VIEW_URL="http://localhost:6080/vnc.html?autoconnect=true&resize=scale&quality=9&compression=0"

docker rm -f px4 >/dev/null 2>&1 || true
EXTRA_ENV=(-e PX4_GZ_WORLD="${WORLD:-showcase}")
if [ "${HEADLESS:-0}" = "1" ]; then EXTRA_ENV+=(-e HEADLESS=1); fi
docker run -d --name px4 -p 6080:6080 "${EXTRA_ENV[@]}" --shm-size=1g px4-teleop:humble >/dev/null

echo "Simulation starting (world: ${WORLD:-showcase})."
echo "Gazebo view: $VIEW_URL"
if [ "${HEADLESS:-0}" != "1" ] && command -v open >/dev/null; then open "$VIEW_URL" 2>/dev/null || true; fi
echo "Waiting ~30 s for PX4 and the ROS 2 bridge (the 3D view needs 1-2 min to appear)..."
sleep 30
cat <<'EOF'

  Keyboard teleop - click in this terminal first, then:
    SPACE       arm + take off   (press again in the air to land)
    Arrows      move  (hold)          W / S   climb / descend (hold)
    A / D       turn  (hold)          H       hover
  tmux: Ctrl-b 0..3 switch windows (3 = teleop), Ctrl-b d detach

EOF
docker exec -it px4 tmux attach -t px4 \; select-window -t teleop
