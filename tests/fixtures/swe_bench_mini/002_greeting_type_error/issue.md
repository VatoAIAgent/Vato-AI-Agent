# Bug: `greet` crashes when called with a non-string argument

The `greet` function in `buggy.py` concatenates a string literal with the `name` parameter using `+`. If `name` is an `int` or `None`, this raises a `TypeError`.

## Steps to Reproduce

```python
from buggy import greet

# Should gracefully handle integers
greet(42)  # TypeError: can only concatenate str (not "int") to str

# Should handle None gracefully
greet(None)  # TypeError
```

## Expected Behavior
- `greet(42)` → `"Hello 42"`
- `greet(None)` → `"Hello None"`
- `greet("Alice")` → `"Hello Alice"`

## Environment
- Python 3.x
- File: `buggy.py`
