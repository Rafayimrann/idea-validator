#!/usr/bin/env bash
# NetworkPolicy pass/fail test (Guide §9.3). Expected:
#   gateway pod -> internet : BLOCKED      tools pod (M5) -> internet : ALLOWED
#   gateway pod -> kb (same namespace)    : ALLOWED
set -uo pipefail
NS=idea-validator
URL="${URL:-https://hn.algolia.com/api/v1/search?query=test&hitsPerPage=1}"
probe() { # deploy url
  kubectl -n "$NS" exec "deploy/$1" -- python -c "
import sys, urllib.request
try:
    urllib.request.urlopen(sys.argv[1], timeout=5); print('ALLOWED')
except Exception as e:
    print('BLOCKED', type(e).__name__)" "$2" 2>&1 | tail -1
}
fail=0
r=$(probe gateway "$URL"); echo "gateway -> internet : $r"; [[ $r == BLOCKED* ]] || fail=1
r=$(probe tools "$URL");   echo "tools   -> internet : $r"; [[ $r == ALLOWED* ]] || fail=1
r=$(probe gateway "http://kb:8000/health"); echo "gateway -> kb       : $r"; [[ $r == ALLOWED* ]] || fail=1
[ $fail -eq 0 ] && echo "NetworkPolicy test PASSED" || { echo "NetworkPolicy test FAILED"; exit 1; }
