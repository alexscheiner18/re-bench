#!/bin/bash
# All tests of the app beside each other, each part in a throwaway container: no network, no model, and nothing of yours is touched.
#   bench/all_tests.sh [image]              tests what is in the image (normally rebench:latest)
#   SOURCE=here bench/all_tests.sh [image]  tests the app/ folder next to it instead, so changes can be tried without building
# TESTS_AT_ONCE=3 is for a small computer. test_processors.py needs more memory and is started by itself, see its first lines.
cd "$(dirname "$0")/.." || exit 1
IMAGE=${1:-rebench:latest}; OUT=$(mktemp -d); HERE=$PWD; export IMAGE OUT HERE SOURCE
half=$(($(nproc) / 2)); at_once=${TESTS_AT_ONCE:-$((half > 2 ? half : 2))}

part() {
  name=$(echo "$*" | tr -c 'a-z_\n' '-' | cut -c1-40); start=$(date +%s); file=$1; shift
  [ -f "$HERE/bench/$file.py" ] || { echo "$file: not in this version"; return; }
  app=(); [ "$SOURCE" = here ] && app=(-v "$HERE/app:/app:ro")
  [ -d "$HERE/bridge" ] && app+=(-v "$HERE/bridge:/bridge:ro")       # not in the image: it runs on the computer with the hardware
  [ -f "$HERE/host/strata.py" ] && app+=(-v "$HERE/host:/host:ro")
  box=rebench-test-$(basename "$OUT")-$name
  timeout 600 docker run --rm --name "$box" --network none --cap-drop ALL --security-opt no-new-privileges:true --memory 2g --cpus 2 --pids-limit 400 \
    --tmpfs /data:mode=1777 --tmpfs /jobs:mode=1777,exec --tmpfs /tmp:mode=1777,exec,size=600m -e HOME=/jobs -e PYTHONPATH=/app \
    "${app[@]}" -v "$HERE/bench:/b:ro" "$IMAGE" python3 "/b/$file.py" "$@" > "$OUT/$name.txt" 2>&1
  code=$?; [ $code = 124 ] && { docker rm -f "$box" > /dev/null; echo "FAIL it was still running after ten minutes" >> "$OUT/$name.txt"; }
  good=$(grep -cE '^(ok |PASS )' "$OUT/$name.txt"); bad=$(grep -cE '^FAIL' "$OUT/$name.txt")
  [ $code = 0 ] || [ "$bad" != 0 ] || bad=1      # it broke off
  echo "$good $bad" >> "$OUT/sum"
  printf '%-42s %4d ok %3d failed %4ds\n' "$name" "$good" "$bad" $(($(date +%s) - start))
  [ "$bad" = 0 ] || { grep -E '^FAIL' "$OUT/$name.txt"; echo "    its last lines:"; tail -4 "$OUT/$name.txt"; } | cut -c1-600
}
export -f part

xargs -P "$at_once" -I{} bash -c 'part {}' <<'EOF'
test_vm settings use answers on keep run copy
test_vm trouble limits
test_creator go
test_vm clicks
test_vm commands
test_vm yours pages memory
test_vm screen
test_creator pages servers
test_creator files calls own agent js talk
test_progress
test_pace
test_engine
test_strata_setup
test_selfcheck
test_hardware
test_bridge
test_story
test_talk
test_registry
test_door
EOF
awk '{ good += $1; bad += $2 } END { printf "\n%d checks passed, %d failed\n", good, bad; exit bad > 0 }' "$OUT/sum"; code=$?
rm -rf "$OUT"; exit $code
