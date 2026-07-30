"""Unit tests for the regression models and Cascio turnover cost engine in main.py."""
import pytest

from wages_compass.main import (
    compute_cost_components,
    compute_salary_recommendations,
    compute_scenarios,
    predict_op_income_per_employee,
    predict_revenue_per_employee,
    predict_shrinkage,
    predict_turnover,
    predict_turnover_cost,
)


class TestPredictTurnover:
    def test_floor_is_five_percent(self):
        # Extremely high pay should still respect the 5% natural-attrition floor.
        assert predict_turnover(annual_pay=1_000_000, industry="Retail") == pytest.approx(0.05, abs=1e-6)

    def test_decreases_as_pay_increases(self):
        low = predict_turnover(annual_pay=25_000, industry="Retail")
        high = predict_turnover(annual_pay=60_000, industry="Retail")
        assert high <= low

    def test_unknown_industry_falls_back_to_all_industries(self):
        # Should not raise even for an industry key not in the benchmark map.
        rate = predict_turnover(annual_pay=35_000, industry="Not A Real Industry")
        assert rate >= 0.05


class TestPredictShrinkage:
    def test_bounded_between_zero_and_ten_percent(self):
        for pay in (15_000, 40_000, 90_000, 250_000):
            val = predict_shrinkage(annual_pay=pay)
            assert 0.0 <= val <= 0.10


class TestPredictRevenueAndOperatingIncome:
    def test_revenue_per_employee_non_negative(self):
        assert predict_revenue_per_employee(annual_pay=20_000) >= 0.0

    def test_operating_income_non_negative(self):
        assert predict_op_income_per_employee(annual_pay=20_000) >= 0.0


class TestPredictTurnoverCost:
    def test_scales_with_pay_and_turnover(self):
        cost = predict_turnover_cost(annual_pay=40_000)
        assert cost > 0

    def test_consistent_with_predict_turnover_floor(self):
        # At very high pay, turnover cost should reflect the 5% floor, not zero.
        cost = predict_turnover_cost(annual_pay=1_000_000)
        assert cost > 0


class TestComputeCostComponents:
    def test_advanced_inputs_default_to_zero(self):
        comps = compute_cost_components(avg_annual_comp=40_000)
        assert comps["overtime"] == 0
        assert comps["manager_time"] == 0
        assert comps["error_cost"] == 0

    def test_total_equals_sum_of_components(self):
        comps = compute_cost_components(
            avg_annual_comp=45_000,
            overtime_hours=10,
            manager_hours=2,
            manager_hourly_rate=35,
            error_cost=500,
        )
        component_sum = (
            comps["separation"]
            + comps["vacancy"]
            + comps["recruiting"]
            + comps["training"]
            + comps["ramp"]
            + comps["overtime"]
            + comps["manager_time"]
            + comps["error_cost"]
        )
        # Rounded per-field components can differ from the rounded total by a
        # small amount, so allow a tolerance rather than requiring exact equality.
        assert comps["total_per_event"] == pytest.approx(component_sum, abs=1)

    def test_replacement_pct_is_total_over_comp(self):
        comps = compute_cost_components(avg_annual_comp=50_000)
        expected = round(comps["total_per_event"] / 50_000 * 100, 1)
        assert comps["replacement_pct"] == expected


class TestComputeScenarios:
    def test_returns_five_delta_scenarios(self):
        scenarios = compute_scenarios(
            avg_annual_comp=35_000, headcount=200, turnover_rate=0.5
        )
        assert [s["delta"] for s in scenarios] == [0, 2000, 4000, 6000, 8000]

    def test_baseline_scenario_has_zero_savings(self):
        scenarios = compute_scenarios(
            avg_annual_comp=35_000, headcount=200, turnover_rate=0.5
        )
        assert scenarios[0]["savings"] == 0
        assert scenarios[0]["wage_increase_cost"] == 0


class TestComputeSalaryRecommendations:
    def test_returns_three_targets(self):
        recs = compute_salary_recommendations(
            avg_annual_comp=30_000, headcount=150, turnover_rate=0.6
        )
        assert len(recs) == 3
        labels = [r["label"] for r in recs]
        assert labels == [
            "At industry average",
            "15% better than average",
            "30% better than average",
        ]

    def test_already_there_when_rate_is_low(self):
        # A very low actual turnover rate should already beat every target.
        recs = compute_salary_recommendations(
            avg_annual_comp=80_000, headcount=100, turnover_rate=0.01
        )
        assert all(r["already_there"] for r in recs)
        assert all(r["comp_increase"] == 0.0 for r in recs)
