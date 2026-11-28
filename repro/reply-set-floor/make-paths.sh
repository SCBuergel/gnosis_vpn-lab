#!/bin/bash
# Build RUN_DATA_DIR/paths/<client>.log.gz from the worker logs that `drive.py collect` copied:
#   make-paths.sh RUN_DATA_DIR
# Keeps the reply-set rebuilds and the relay verdict lines. (../por-classes/pull-paths.py did the
# same for the morning run, straight from the clients.)
D=${1:?run data dir}; mkdir -p "$D/paths"
for dir in "$D"/recorders/client*; do
  c=$(basename "$dir")
  tar xzOf "$dir/worker-log.tar.gz" --wildcards './worker.log.*' |
    grep -E "rebuilt weighted path collection|relayer judged dead|revived by a reply|lapsed into probation|probe out through|SURB generation advanced|establishing connection|connection established" |
    gzip > "$D/paths/$c.log.gz"
done
