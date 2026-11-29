#!/bin/bash
# Record the Gazebo view to an MP4 for demos / portfolio.
# It captures the virtual screen inside the container directly, so the video is smooth
# even if the browser view lags.
#
#   ./docker/record.sh          record 30 s  -> media/demo-<time>.mp4
#   ./docker/record.sh 60       record 60 s
#
# Start it, then fly with the keyboard while it records.
set -e
SECONDS_TO_RECORD="${1:-30}"
OUT_DIR="$(cd "$(dirname "$0")/.." && pwd)/media"
NAME="demo-$(date +%Y%m%d-%H%M%S).mp4"
mkdir -p "$OUT_DIR"

echo "Recording ${SECONDS_TO_RECORD} s of the Gazebo view... fly now!"
docker exec px4 ffmpeg -loglevel error -y -f x11grab -draw_mouse 0 -framerate 30 \
  -video_size 1280x720 -i :1 -t "$SECONDS_TO_RECORD" \
  -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -movflags +faststart "/tmp/$NAME"
docker cp "px4:/tmp/$NAME" "$OUT_DIR/$NAME" >/dev/null
docker exec px4 rm -f "/tmp/$NAME"
echo "Saved: $OUT_DIR/$NAME"
