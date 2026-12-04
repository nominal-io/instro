import importlib.util

# QCoDeS isn't installed on Python versions it doesn't support yet (see pyproject.toml).
collect_ignore_glob = [] if importlib.util.find_spec("qcodes") else ["test_*.py"]
