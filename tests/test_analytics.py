"""EDA / forecast / anomaly / export tests."""

from __future__ import annotations

from retailmind.analytics.anomaly import detect_sales_anomalies
from retailmind.analytics.eda import data_quality_report, profile_dataset
from retailmind.analytics.forecast import forecast_sales
from retailmind.analytics.viz import chart_for_result
from retailmind.eval.benchmark import run_benchmark
from retailmind.reports.export import export_html_report


def test_eda_profile(conn):
    profile = profile_dataset(conn)
    assert profile["row_count"] == 541909
    assert profile["countries"] >= 30
    quality = data_quality_report(conn)
    assert "issues" in quality


def test_forecast_and_anomaly(conn):
    fc = forecast_sales(conn, horizon=3)
    assert len(fc["series"]) > 3
    assert any(p["forecast"] is not None for p in fc["series"])
    an = detect_sales_anomalies(conn)
    assert an["anomaly_count"] >= 1
    assert an["points"]


def test_chart_selection():
    plan = {"intent": "top_countries"}
    rows = [{"Country": "United Kingdom", "metric_value": 100.0}]
    fig = chart_for_result(plan, rows)
    assert fig is not None
    assert "data" in fig


def test_html_export(tmp_path, monkeypatch, conn):
    from retailmind.agents.graph import run_sequential
    import retailmind.reports.export as export_mod

    monkeypatch.setattr(export_mod, "EXPORT_DIR", tmp_path)
    analysis = run_sequential(conn, "Monthly sales trend", prefer_llm=False)
    path = export_html_report(analysis, name="test-report")
    assert path.exists()
    text = path.read_text()
    assert "RetailMind" in text


def test_benchmark_suite_size_and_accuracy():
    result = run_benchmark()
    assert result["total"] >= 50
    assert result["accuracy"] >= 0.7
