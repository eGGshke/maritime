#!/bin/bash
set -eu
cd -P "$(dirname "$0")/../../.."

mode="${1:---docker}"
case "$mode" in
    --docker|--native-simulator|--native) ;;
    *) echo "Использование: bash tests/fixtures/p008/run.sh [--docker|--native-simulator|--native]" >&2; exit 2 ;;
esac

fixture="$PWD/tests/fixtures/p008"
mkdir -p "$fixture/generated"
output="$(mktemp -d "$fixture/generated/p008_run_XXXXXX")"
relative="generated/${output##*/}"
ros_output="/opt/p008/$relative"
sim_output="/opt/maritime/tests/fixtures/p008/$relative"

# Независимые проверки выполняются даже при недоступности одного из стендов.
step() {
    local name="$1" code=0
    shift
    printf 'P008 · %s\n' "$name"
    "$@" >"$output/$name.log" 2>&1 || code=$?
    printf '%s\n' "$code" >"$output/$name.status"
    printf '  код завершения: %s\n' "$code"
}

passed() { [[ -f "$output/$1.status" && "$(cat "$output/$1.status")" == 0 ]]; }

ros_docker() {
    docker compose run --rm --no-deps -T --user "$(id -u):$(id -g)" \
        --volume "$fixture:/opt/p008" ros2 "$@"
}

native_simulator() {
    source env.sh || return
    .venv/bin/python -m tests.p008_buoyancy --output "$output" --model "$output/pnp_true/model.sdf"
}

step rudder python3 -m unittest tests.test_p008_rudder

if [[ "$mode" == --native ]]; then
    step generation bash "$fixture/generate.sh" "$output"
else
    step build_ros2 docker compose build ros2
    if passed build_ros2; then
        step generation ros_docker bash /opt/p008/generate.sh "$ros_output"
    fi
fi

if passed generation; then
    step models python3 "$fixture/check_models.py" "$output"
    if [[ "$mode" == --native ]]; then
        step ros python3 "$fixture/ros_checks.py" "$output"
    else
        step ros ros_docker python3 /opt/p008/ros_checks.py "$ros_output"
    fi
    if [[ "$mode" == --docker ]]; then
        step build_simulator docker compose build simulator
        if passed build_simulator; then
            step simulation docker compose run --rm --no-deps -T --user "$(id -u):$(id -g)" \
                --volume "$fixture:/opt/maritime/tests/fixtures/p008" simulator \
                bash -c 'source env.sh && .venv/bin/python -m tests.p008_buoyancy --output "$1" --model "$2"' \
                bash "$sim_output" "$sim_output/pnp_true/model.sdf"
        fi
    else
        step simulation native_simulator
    fi
fi

python3 "$fixture/summarize.py" "$output"
