from aisim.analysis.sensitivity import sensitivity_analysis, SensitivityReport


def test_sensitivity_analysis_runs():
    report = sensitivity_analysis(
        scenario_path="scenarios/baseline.yaml",
        parameter="usa.behavior.aggression",
        n_runs=3, perturbation=0.2, ticks=30,
    )
    assert isinstance(report, SensitivityReport)
    assert report.n_runs == 3
    assert len(report.outcomes) == 3


def test_sensitivity_reports_variance():
    report = sensitivity_analysis(
        scenario_path="scenarios/baseline.yaml",
        parameter="usa.behavior.aggression",
        n_runs=5, perturbation=0.3, ticks=30,
    )
    assert report.variance >= 0
    assert report.outcome_range[0] <= report.outcome_range[1]


def test_sensitivity_report_summary():
    report = sensitivity_analysis(
        scenario_path="scenarios/baseline.yaml",
        parameter="russia.behavior.aggression",
        n_runs=3, perturbation=0.2, ticks=30,
    )
    summary = report.summary()
    assert "russia.behavior.aggression" in summary
