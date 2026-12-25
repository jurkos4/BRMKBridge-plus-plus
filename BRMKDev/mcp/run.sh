# run.sh <test>: starts the test, prints its result file as soon as it is written
cd "$(dirname "$0")"; f=_run/$1.json; rm -f $f; python call.py test_run "{\"name\":\"$1\"}" 200 > _run/$1.call 2>&1 & 
for i in $(seq 1 105); do [ -s $f ] && break; sleep 1; done; cut -c1-${2:-4500} $f 2>/dev/null || cat _run/$1.call; echo
