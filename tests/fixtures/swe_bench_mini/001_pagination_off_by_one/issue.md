# Bug: Pagination is missing the last page for exact multiples

The `calculate_total_pages()` function in `buggy.py` fails when `total_items` is an exact multiple of `items_per_page`. It returns one page fewer than expected because integer division drops the remainder without accounting for exact multiples.

## Steps to Reproduce

```python
from buggy import calculate_total_pages

# Should return 4 (10 items need 4 pages of 3 each)
assert calculate_total_pages(10, 3) == 4  # FAILS: returns 3

# Should return 3 (9 items need 3 pages of 3 each)  
assert calculate_total_pages(9, 3) == 3   # FAILS: returns 2
```

## Expected Behavior
- `calculate_total_pages(10, 3)` → `4`
- `calculate_total_pages(9, 3)` → `3`
- `calculate_total_pages(5, 10)` → `1`

## Environment
- Python 3.x
- File: `buggy.py`
