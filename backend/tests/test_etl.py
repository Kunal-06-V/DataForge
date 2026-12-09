import io

import pytest
from openpyxl import Workbook

from app.engines.expressions import Expression
from app.engines.tabular import DataError


def ingest(client, headers, url, content, name):
    response = client.post(url + "/datasets", headers=headers, files={"file": (name, content)})
    assert response.status_code == 202, response.text
    return response.json()


def test_validate_clean_restore_transform_pipeline_and_report(client, account):
    headers, workspace = account("data")
    other, other_workspace = account("other")
    url = f"/api/v1/workspaces/{workspace}"
    result = ingest(client, headers, url, b"id,email,quantity,price\n1,good@example.com,2,10\n2,oops,5,3\n2,oops,5,3\n", "orders.csv")
    dataset_id = result["dataset"]["id"]
    data = f"{url}/datasets/{dataset_id}"
    schema = client.get(data, headers=headers).json()
    assert schema["status"] == "ready" and schema["record_count"] == 3
    assert schema["profile"]["duplicate_count"] == 1
    assert client.get(data, headers=other).status_code == 404
    assert client.get(f"/api/v1/workspaces/{other_workspace}/datasets/{dataset_id}", headers=other).status_code == 404

    assert client.post(data + "/rules", headers=headers, json={
        "column": "email", "kind": "email", "severity": "error",
    }).status_code == 201
    job = client.post(data + "/validate", headers=headers).json()
    job = client.get(f"{url}/jobs/{job['id']}", headers=headers).json()
    assert job["status"] == "success", job
    report = client.get(f"{url}/quality/{job['result']['report_id']}", headers=headers).json()
    assert report["metrics"]["invalid_records"] == 2
    assert report["issues"][0]["affected_records"] == 2

    cleaning = {"name": "Clean orders", "mode": "cleaning", "operations": [{"type": "deduplicate"}]}
    response = client.post(data + "/process/preview", headers=headers, json=cleaning)
    assert response.status_code == 200 and len(response.json()["after"]) == 2, response.text
    job = client.post(data + "/process", headers=headers, json=cleaning).json()
    job = client.get(f"{url}/jobs/{job['id']}", headers=headers).json()
    assert job["status"] == "success", job
    cleaned_id = job["result"]["dataset_id"]
    clean_url = f"{url}/datasets/{cleaned_id}"
    assert client.get(clean_url, headers=headers).json()["record_count"] == 2
    assert len(client.get(clean_url + "/history", headers=headers).json()) == 2
    restored = client.post(data + "/restore", headers=headers).json()
    restored = client.get(f"{url}/jobs/{restored['id']}", headers=headers).json()
    assert restored["status"] == "success" and restored["records"] == 3, restored

    nodes = [
        {"id": "source", "type": "source", "config": {"dataset_id": cleaned_id}},
        {"id": "compute", "type": "transformation", "config": {"operations": [
            {"type": "calculate", "config": {"target": "revenue", "expression": "quantity * price"}}
        ]}},
        {"id": "output", "type": "destination", "config": {"name": "Computed revenue"}},
    ]
    edges = [{"source": "source", "target": "compute"}, {"source": "compute", "target": "output"}]
    bad = client.post(f"{url}/pipelines/validate", headers=headers, json={
        "nodes": nodes, "edges": [*edges, {"source": "output", "target": "source"}],
    })
    assert bad.status_code == 422
    response = client.post(f"{url}/pipelines", headers=headers, json={
        "name": "Revenue pipeline", "workflow": {"nodes": nodes, "edges": edges}, "schedule": "0 6 * * *",
    })
    assert response.status_code == 201, response.text
    run = client.post(f"{url}/pipelines/{response.json()['id']}/runs", headers=headers).json()
    run = client.get(f"{url}/runs/{run['id']}", headers=headers).json()
    assert run["status"] == "success", run
    assert [step["status"] for step in run["steps"]] == ["success"] * 3
    output = run["result"]["dataset_ids"][0]
    rows = client.get(f"{url}/datasets/{output}/preview", headers=headers).json()["rows"]
    assert [row["revenue"] for row in rows] == [20, 15]
    assert client.get(f"{url}/analytics", headers=headers).json()["successful_runs"] == 1

    job = client.post(f"{url}/reports", headers=headers, json={
        "name": "Run history", "kind": "performance", "format": "csv"
    }).json()
    result = client.get(f"{url}/jobs/{job['id']}", headers=headers).json()
    assert result["status"] == "success", result
    report_id = result["result"]["report_id"]
    assert "Revenue pipeline" in client.get(f"{url}/reports/{report_id}/download", headers=headers).text


def test_file_formats_and_bad_content(client, account):
    headers, workspace = account("formats")
    url = f"/api/v1/workspaces/{workspace}"
    workbook = Workbook()
    workbook.active.append(["id", "price"])
    workbook.active.append([1, 2.0])
    file = io.BytesIO()
    workbook.save(file)
    for name, content in [
        ("sample.xlsx", file.getvalue()), ("sample.json", b'[{"id":1,"price":2}]'),
        ("sample.csv", b"id,price\n1,2\n"),
    ]:
        result = ingest(client, headers, url, content, name)
        detail = client.get(f"{url}/datasets/{result['dataset']['id']}", headers=headers).json()
        assert (detail["status"], detail["column_count"], detail["record_count"]) == ("ready", 2, 1), detail
    bad = ingest(client, headers, url, b'{"id":1}', "wrong.json")
    job = client.get(f"{url}/jobs/{bad['job']['id']}", headers=headers).json()
    assert job["status"] == "failed" and "array" in job["error"]
    assert client.post(f"{url}/jobs/{job['id']}/retry", headers=headers).status_code == 202


@pytest.mark.parametrize("formula", ["__import__('os')", "x.__class__", "x ** 123", "other + 2", "[x]"])
def test_formula_rejects_unsupported_constructs(formula):
    with pytest.raises(DataError):
        Expression(formula, ["x"])
