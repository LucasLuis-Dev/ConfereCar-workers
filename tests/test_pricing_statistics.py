from decimal import Decimal
import pytest

from conferecar_workers.pricing.domain.statistics import (
    calculate_fipe_cash_range,
    calculate_median,
    classify_maintenance_tier,
    filter_trusted_brand,
    remove_outliers_iqr,
)


def test_filter_trusted_brand_matches_attribute_or_title() -> None:
    assert filter_trusted_brand("Amortecedor Dianteiro Sandero", "Cofap") == "Cofap"
    assert filter_trusted_brand("Kit embreagem Valeo original", None) == "Valeo"
    assert filter_trusted_brand("Peça genérica importada", "SemMarca") is None


def test_remove_outliers_iqr_filters_extreme_values() -> None:
    prices = [
        Decimal("10.00"),
        Decimal("140.00"),
        Decimal("150.00"),
        Decimal("155.00"),
        Decimal("160.00"),
        Decimal("165.00"),
        Decimal("950.00"),
    ]
    valid, outliers = remove_outliers_iqr(prices)
    assert Decimal("10.00") in outliers
    assert Decimal("950.00") in outliers
    assert valid == [
        Decimal("140.00"),
        Decimal("150.00"),
        Decimal("155.00"),
        Decimal("160.00"),
        Decimal("165.00"),
    ]
    assert calculate_median(valid) == Decimal("155.00")


def test_classify_maintenance_tier() -> None:
    assert classify_maintenance_tier(Decimal("2480.50")) == "LOW"
    assert classify_maintenance_tier(Decimal("3500.00")) == "MEDIUM"
    assert classify_maintenance_tier(Decimal("5400.00")) == "HIGH"


def test_calculate_fipe_cash_range_rounds_to_hundreds() -> None:
    cash_min, cash_max = calculate_fipe_cash_range(Decimal("28950.00"))
    assert cash_min == Decimal("25500.00")
    assert cash_max == Decimal("27800.00")

    with pytest.raises(ValueError):
        calculate_fipe_cash_range(Decimal("0"))
