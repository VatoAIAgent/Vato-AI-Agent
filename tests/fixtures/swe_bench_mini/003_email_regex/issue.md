# Bug: `extract_email` fails on valid email addresses

The `extract_email` function in `buggy.py` uses an overly restrictive regex that only matches `.com` domains and lowercase ASCII letters before the `@` sign.

## Steps to Reproduce

```python
from buggy import extract_email

# Should match .net TLD
extract_email("Contact: john@example.net")  # Returns None

# Should match mixed-case local part
extract_email("Hello Jane.Doe@company.org")  # Returns None

# Should match numeric characters
extract_email("User user123@domain.com")  # Returns None
```

## Expected Behavior
- `"john@example.net"` → matched
- `"Jane.Doe@company.org"` → matched
- `"user123@domain.com"` → matched

## Environment
- Python 3.x
- File: `buggy.py`
