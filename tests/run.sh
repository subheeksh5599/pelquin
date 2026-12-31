#!/bin/sh
# Everything that can be tested without virtax. Needs Docker, and leaves nothing behind but the image pelquin-shop:dev.
set -e
cd "$(dirname "$0")/.."
image=${PELQUIN_IMAGE:-pelquin-shop:dev}
docker build -q -t "$image" . > /dev/null
one() {
  name=pelquin-test-$1-$$
  docker run -d --rm --name "$name" --memory 1g --network none -v "$PWD/tests:/srv/tests:ro" -e PYTHONDONTWRITEBYTECODE=1 "$image" > /dev/null
  trap 'docker stop -t 1 "$name" > /dev/null' EXIT
  docker exec "$name" python -c '
import time, urllib.request
for _ in range(100):
    try: urllib.request.urlopen("http://127.0.0.1:8000/", timeout=1); break
    except OSError: time.sleep(0.1)
else: raise SystemExit("the shop did not open")'
  docker exec "$name" python "/srv/tests/$1.py" 2>&1
}
log=$(mktemp)
(one load) > "$log" & load=$!
(one test_breakpoint) && tests=0 || tests=$?
wait $load && result=0 || result=$?
cat "$log"; rm -f "$log"
[ $tests = 0 ] && [ $result = 0 ] && echo PASS || { echo FAIL; exit 1; }
