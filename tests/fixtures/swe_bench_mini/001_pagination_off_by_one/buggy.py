"""Pagination utility — known off-by-one bug."""


def calculate_total_pages(total_items: int, items_per_page: int) -> int:
    """Return the number of pages needed to display all items.

    Bug: exact multiples drop the last page.
    """
    return total_items // items_per_page
