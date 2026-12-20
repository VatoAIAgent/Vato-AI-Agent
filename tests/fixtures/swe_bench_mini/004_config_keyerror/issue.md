# Bug: `get_timeout` raises KeyError on missing config key

The `get_timeout` function in `buggy.py` directly accesses `config["timeout"]`, which raises a `KeyError` when the key is absent. It should return a sensible default instead.

## Steps to Reproduce

```python
from buggy import get_timeout

# Missing key should not crash
get_timeout({})  # KeyError: 'timeout'
```

## Expected Behavior
- `get_timeout({"timeout": 30})` → `30`
- `get_timeout({})` → `10` (default)
- `get_timeout({"retries": 3})` → `10` (default)

## Environment
- Python 3.x
- File: `buggy.py`
