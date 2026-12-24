set positional-arguments := true

export CARGO_TERM_COLOR := "always"

# On Windows, ensure shebang recipes use Git Bash, not the WSL `bash` in System32 (see #109).
# Git Bash's dir is derived from wherever `git` resolves on PATH, not a hardcoded install path.
export PATH := if os() == "windows" { (parent_directory(parent_directory(require("git.exe"))) / "bin") + ";" + env_var("PATH") } else { env_var("PATH") }

# Default command is no subcommand given to list available commands
default:
    @just --list

# development install with dependencies (optionally specify extras, e.g. `just install daq`)
install *extras:
    #!/usr/bin/env bash
    if [ -z "{{ extras }}" ]; then
        uv sync
    elif [ "{{ extras }}" = "all" ]; then
        uv sync --all-extras
    else
        args=""
        for extra in {{ extras }}; do
            args="$args --extra $extra"
        done
        uv sync $args
    fi

# Enter into the python interpreter with all dependencies loaded
python *args:
    uv run python "$@"

# run python unit tests
test-python:
    uv run pytest

# open the example notebooks in JupyterLab; open one with Open With → Jupytext Notebook
notebook *args:
    uv run --with jupyterlab --with jupytext jupyter lab examples/notebooks "$@"

# run every example notebook from top to bottom, failing on the first cell that raises
test-notebooks:
    for nb in examples/notebooks/*.md; do echo "$nb"; uv run --with jupytext --with nbconvert --with ipykernel sh -c 'jupytext --from myst --to ipynb --output - "$1" | jupyter nbconvert --stdin --stdout --to notebook --execute --log-level=WARN > /dev/null' _ "$nb" || exit 1; done

# run Rust library, integration, and doc tests for the workspace
test-rust:
    cargo nextest run --workspace --all-features --all-targets
    cargo test --workspace --all-features --doc

# run OPC UA native tests and Python tests against the current extension
test-opcua:
    cargo nextest run --locked -p instro-opcua-py -p instro-opcua-test --all-targets
    uv run --reinstall-package instro-opcua pytest tests/opcua

# run all python and Rust tests plus EtherNet/IP packaging checks
test: test-rust test-python eip-test

# check static typing
check-types: check-stubs
    uv run mypy

# advisory static typing with ty (non-gating; mypy is the gate)
check-ty:
    uvx ty@1.4.0 check --python .venv

# TODO(cartercanedy): generalize this for ethernetip + remove the lethargic wheel smoke test for ethernetip
# check OPC UA public type contracts and native stub agreement
check-stubs:
    uv run mypy --warn-unused-ignores tests/opcua/typecheck
    uv run stubtest instro.opcua

# check static typing across all supported python versions
check-types-all: check-stubs
    uv run mypy --python-version 3.15
    uv run mypy --python-version 3.14
    uv run mypy --python-version 3.13
    uv run mypy --python-version 3.12
    uv run mypy --python-version 3.11

# check code formatting | fix with `just fix-format`
check-format:
    uv run ruff format --check

# check import ordering | fix with `just fix-imports`
check-imports:
    uv run ruff check

# run all python static analysis checks
check-python: check-format check-types check-imports

# check Rust formatting, lints, and lockfile | fix with `just fix-rust`
check-rust:
    cargo +nightly fmt --all --check
    cargo clippy --locked --all-features --all-targets --workspace -- -D warnings

# run all static analysis checks
check: check-python check-rust

# fixes out-of-order imports (note: mutates the code)
fix-imports:
    uv run ruff check --fix

# fixes code formatting (note: mutates the code)
fix-format:
    uv run ruff format

# fix python imports and formatting
fix-python: fix-format fix-imports

# fixes Rust lints and code formatting (note: mutates the code)
fix-rust:
    cargo clippy --fix --allow-dirty --allow-staged --all-targets --all-features --workspace
    cargo +nightly fmt --all

# fix imports and formatting
fix: fix-python fix-rust

# run all python tests and checks
verify-python: install test-python check-python

# run all Rust tests and checks
verify-rust: test-rust check-rust

# run all tests and checks
verify: install test check

# clean up uv environments
clean:
    uv cache clean

# build all packages as wheels
build:
    uv build --wheel --all-packages

# the docs group is empty below Python 3.12, so sphinx-build would fail with an opaque "not found"
_check-docs-python:
    uv run python -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else f'The docs toolchain needs Python >= 3.12 in the project environment (found {sys.version.split()[0]}). Recreate it with: uv sync --python 3.13 --group docs')"

# build the docs site (guides + API reference) into docs/_build/dirhtml, running the example notebooks; warnings fail the build
# OBJC_DISABLE_INITIALIZE_FORK_SAFETY: on macOS, -j forks Sphinx workers after notebook execution has started threads,
# and the Objective-C runtime aborts the child; the variable has no effect on other platforms
build-docs: _check-docs-python
    OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES uv run --group docs sphinx-build -E -W --keep-going -j auto -b dirhtml docs docs/_build/dirhtml

# refresh docs/_data/instrument_snapshot.json, which the docs read when instrument_db_refresh is "release"; commit it
update-instrument-db: _check-docs-python
    cd docs/_ext && uv run --group docs python -m instrument_db

# cut the background out of a product photo and save it as docs/instruments/images/<driver_type>/<id>.webp for the Instruments gallery (needs network on first run, for the model)
instrument-thumbnail photo driver_type id:
    cd docs/_ext && uv run --no-project --with 'rembg[cpu]' --with pillow --with pyyaml python -m instrument_db.thumbnail {{absolute_path(photo)}} --out ../instruments/images/{{driver_type}} --name {{id}}

# live-preview the docs on http://127.0.0.1:8000, rebuilding on page, example, or docstring changes
serve-docs: _check-docs-python
    OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES uv run --group docs --with sphinx-autobuild sphinx-autobuild -j auto -b dirhtml docs docs/_build/dirhtml --watch instro --watch packages --watch examples --ignore "*/docs/examples/*"

# run EtherNet/IP integration tests against the live PLC at 10.123.1.199:44818
eip-live-test:
    #!/usr/bin/env bash
    set -euo pipefail
    export INSTRO_EIP_PLC_ENDPOINT=10.123.1.199:44818
    export INSTRO_EIP_ROUTE_PATH_SLOTS=0
    export INSTRO_EIP_TARGET_L32E=1
    uv run --reinstall-package instro-ethernetip --with-editable . pytest -m hardware tests/ethernetip/test_ethernetip_bindings.py -q

# clean build of the EtherNet/IP Python bindings (sdist + wheel)
# uv selects the workspace package via --package, then uses that package's

# [build-system] backend; for instro-ethernetip that backend is maturin.
eip-build:
    uv build --package instro-ethernetip

# build the EtherNet/IP sdist and verify it contains source-build inputs
eip-sdist-smoke-test:
    #!/usr/bin/env bash
    set -euo pipefail
    dist_dir="$(mktemp -d)"
    trap 'rm -rf "$dist_dir"' EXIT
    uv build --sdist --package instro-ethernetip --out-dir "$dist_dir"
    sdists=("$dist_dir"/instro_ethernetip-*.tar.gz)
    uv run python tests/ethernetip/check_ethernetip_sdist.py sdist "${sdists[0]}"

# install the built wheel into an isolated environment and verify the private native module
eip-wheel-smoke-test:
    #!/usr/bin/env bash
    set -euo pipefail
    # Use an isolated wheel dir so stale dist/ artifacts cannot be selected.
    wheel_dir="$(mktemp -d)"
    trap 'rm -rf "$wheel_dir"' EXIT
    # Build the platform-specific native extension wheel. This wheel provides
    # instro.ethernetip._ethernetip, the private PyO3 module loaded at import time.
    uv build --wheel --package instro-ethernetip --out-dir "$wheel_dir"
    wheel="$(find "$wheel_dir" -maxdepth 1 -name 'instro_ethernetip-*.whl' -print -quit)"
    if [ -z "$wheel" ]; then
        echo "No instro-ethernetip wheel found in $wheel_dir" >&2
        exit 1
    fi
    uv_run_args=(
        --isolated # Ignore the workspace virtual environment.
        --no-dev # Avoid default dev dependencies that can shadow the wheel.
        --no-cache # Avoid stale same-version wheel contents.
        --with-editable . # Use this checkout's up-to-date instro dependency.
        --with "$wheel" # Install the freshly built native extension wheel.
        --with mypy # Provide the type checker used by the smoke script.
    )
    INSTRO_EIP_WHEEL="$wheel" uv run "${uv_run_args[@]}" python tests/ethernetip/ethernetip_wheel_smoke.py

# Full EIP test suite: wheel smoke test, Rust/Python bindings, and cpppo integration
eip-test: eip-sdist-smoke-test eip-wheel-smoke-test
    cargo nextest run --all-features --all-targets -p instro-ethernetip
    uv run --reinstall-package instro-ethernetip --with-editable . pytest tests/ethernetip/test_ethernetip_bindings.py -q
