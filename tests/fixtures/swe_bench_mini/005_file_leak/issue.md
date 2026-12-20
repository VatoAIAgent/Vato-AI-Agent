# Bug: `safe_divide` crashes on zero denominator

The `safe_divide` function in `buggy.py` directly performs `a / b` without checking if `b` is zero, causing a `ZeroDivisionError`.

## Steps to Reproduce

```python
from buggy import safe_divide

safe_divide(10, 0)  # ZeroDivisionError: division by zero
```

## Expected Behavior
- `safe_divide(10, 2)` → `5.0`
- `safe_divide(10, 0)` → `None`
- `safe_divide(0, 5)` → `0.0`

## Environment
- Python 3.x
- File: `buggy.py`
