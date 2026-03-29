from aisim.api import run, sensitivity, Result


def test_api_run_returns_result():
    result = run("scenarios/baseline.yaml", ticks=30)
    assert isinstance(result, Result)


def test_result_entity_gdp():
    result = run("scenarios/baseline.yaml", ticks=30)
    usa_gdp = result.entity("usa").field("economy.gdp")
    assert usa_gdp > 0


def test_result_nation_names():
    result = run("scenarios/sanctions_cascade.yaml", ticks=30)
    assert "usa" in result.nation_names
    assert "russia" in result.nation_names
    assert len(result.nation_names) == 30


def test_result_provenance():
    result = run("scenarios/sanctions_cascade.yaml", ticks=60)
    recent = result.provenance(field="gdp", n=5)
    assert len(recent) > 0


def test_api_sensitivity():
    report = sensitivity(
        "scenarios/baseline.yaml",
        parameter="usa.behavior.aggression",
        n_runs=3, ticks=30,
    )
    assert report.n_runs == 3
