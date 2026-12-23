#!/bin/bash
# Only the three processes from the initial manual launch.
for id in 2187 2227 2168; do
  case "$(ps -p "$id" -o command=)" in
    "gz sim -s -r -v 3 graded_buoyancy.sdf"*|"gz sim -g -v 3 --render-engine ogre2 --render-engine-api-backend metal"*|*"Python chat-bpla/gazebo/bridge.py") kill -TERM "$id" ;;
  esac
done
