#!/bin/sh
# Everything that can be tested without virtax. Needs Docker, and leaves nothing behind but the image pelquin-shop:dev.
set -e
cd "$(dirname "$0")/.."
image=${PELQUIN_IMAGE:-pelquin-shop:dev}
docker build -q -t "$image" . > /dev/null
one() {
  name=${PELQUIN_NAME:-pelquin-test}-$1-$$
  docker run -d --rm --name "$name" --memory 1g --cap-add SYS_PTRACE --network none -v "$PWD/tests:/srv/tests:ro" -e PYTHONDONTWRITEBYTECODE=1 "$image" > /dev/null
  trap 'docker stop -t 1 "$name" > /dev/null' EXIT
  docker exec "$name" python -c '
import time, urllib.request
for _ in range(100):
    try: urllib.request.urlopen("http://127.0.0.1:8000/", timeout=1); break
    except OSError: time.sleep(0.1)
else: raise SystemExit("the shop did not open")'
  docker exec "$name" python "/srv/tests/$1.py" 2>&1
}
logs=$(mktemp -d)
(one load) > "$logs/load" & load=$!
PELQUIN_IMAGE="$image" python3 tests/test_dap.py > "$logs/editor" 2>&1 & editor=$!
PELQUIN_IMAGE="$image" python3 tests/test_terminal.py > "$logs/terminal" 2>&1 & terminal=$!
(one test_errors) > "$logs/errors" & errors=$!
(one test_servers) > "$logs/servers" & servers=$!
failed=0
(one test_breakpoint) || failed=1
wait $errors || failed=1
wait $servers || failed=1
wait $terminal || failed=1
wait $editor || failed=1
wait $load || failed=1
cat "$logs/errors" "$logs/servers" "$logs/editor" "$logs/terminal" "$logs/load"; rm -r "$logs"
[ $failed = 0 ] && echo PASS || { echo FAIL; exit 1; }
