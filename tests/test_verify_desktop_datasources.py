from datetime import date, datetime
from decimal import Decimal

import pytest

from scripts.verify_desktop_datasources import canonical, join_query


def test_compare_normalizes_driver_types_but_preserves_amounts_duplicates_and_null():
    assert canonical([[Decimal('12.30'), date(2026, 7, 1)]], numeric=(0,), months=(1,)) == canonical(
        [['12.3', datetime(2026, 7, 1, 0, 0)]], numeric=(0,), months=(1,))
    assert canonical([[12.31]], numeric=(0,)) != canonical([[12.30]], numeric=(0,))
    assert canonical([[None]]) != canonical([['None']])
    assert canonical([['华东'], ['华东']]) != canonical([['华东']])


def test_join_requires_observed_columns_and_supports_oracle_case():
    assert 's.customer_id = c.id' in join_query({'SALES': {'CUSTOMER_ID'}, 'CUSTOMERS': {'ID'}})
    assert 's.region = c.region' in join_query({'sales': {'region'}, 'customers': {'region'}})
    with pytest.raises(ValueError, match='E_ACCEPTANCE_JOIN_SCHEMA'):
        join_query({'sales': {'region'}, 'customers': {'id'}})
