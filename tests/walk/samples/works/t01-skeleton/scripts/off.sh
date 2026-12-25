if [ -f "$1/pid" ]; then kill "$(cat "$1/pid")"; rm "$1/pid"; sleep 0.5; fi
