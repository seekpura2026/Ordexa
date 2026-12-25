set -e
test "$("$1/bin/supplies" --version)" = 'supplies 0.2.0'
test "$(HOME="$1/smoke" "$1/bin/supplies" list)" = ''
