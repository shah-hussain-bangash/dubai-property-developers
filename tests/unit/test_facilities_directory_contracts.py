"""The directory cannot accept unbounded pages or malformed cursor identifiers."""

from uuid import UUID, uuid4

import pytest

from database.repositories.facilities_directory import page_arguments


@pytest.mark.parametrize("limit", [0, 51, True, "2", 1.5, -1])
def test_invalid_page_sizes(limit):
    with pytest.raises(ValueError):
        page_arguments(limit, None)


@pytest.mark.parametrize("cursor", [UUID(int=0), "not-a-uuid"])
def test_invalid_cursors(cursor):
    with pytest.raises(ValueError):
        page_arguments(25, cursor)


def test_bounded_pages_accept_valid_cursor():
    page_arguments(1, None)
    page_arguments(50, uuid4())
