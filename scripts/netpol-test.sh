#!/usr/bin/env bash
# NetworkPolicy pass/fail test (Guide §9.3), both directions. Expected:
#   egress   gateway -> internet         BLOCKED     tools (M5) -> internet       ALLOWED
#   ingress  gateway -> orchestrator     ALLOWED     gateway -> kb                BLOCKED (not a caller)
#            validators -> postgres      BLOCKED     orchestrator -> verdict      ALLOWED
#            critic -> trace             ALLOWED     (every pod ships traces)
#            validators -> scorer        ALLOWED     gateway -> scorer            BLOCKED
#            scorer -> internet          BLOCKED     (the fine-tuned model never leaves the cluster)
set -uo pipefail
NS=idea-validator
URL="${URL:-https://hn.algolia.com/api/v1/search?query=test&hitsPerPage=1}"
http() { # deploy url
  kubectl -n "$NS" exec "deploy/$1" -- python -c "
import sys, urllib.request
try:
    urllib.request.urlopen(sys.argv[1], timeout=5); print('ALLOWED')
except Exception as e:
    print('BLOCKED', type(e).__name__)" "$2" 2>&1 | tail -1
}
tcp() { # deploy host port
  kubectl -n "$NS" exec "deploy/$1" -- python -c "
import socket, sys
try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=5).close(); print('ALLOWED')
except Exception as e:
    print('BLOCKED', type(e).__name__)" "$2" "$3" 2>&1 | tail -1
}
fail=0
check() { # label result expected
  printf '%-32s %s\n' "$1" "$2"; [[ $2 == $3* ]] || { echo "   expected $3"; fail=1; }
}
check "gateway -> internet"        "$(http gateway "$URL")"                         BLOCKED
check "tools -> internet"          "$(http tools "$URL")"                           ALLOWED
check "gateway -> orchestrator"    "$(http gateway http://orchestrator:8000/health)" ALLOWED
check "gateway -> kb"              "$(http gateway http://kb:8000/health)"           BLOCKED
check "orchestrator -> verdict"    "$(http orchestrator http://verdict:8000/health)" ALLOWED
check "validators -> postgres"     "$(tcp validators postgres 5432)"                BLOCKED
check "critic -> trace"            "$(http critic http://trace:8000/health)"         ALLOWED
check "validators -> scorer"       "$(http validators http://scorer:8000/health)"    ALLOWED
check "gateway -> scorer"          "$(http gateway http://scorer:8000/health)"       BLOCKED
check "scorer -> internet"         "$(http scorer "$URL")"                          BLOCKED
[ $fail -eq 0 ] && echo "NetworkPolicy test PASSED" || { echo "NetworkPolicy test FAILED"; exit 1; }
