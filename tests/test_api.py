from fastapi.testclient import TestClient

from ascend.api import app

client = TestClient(app)


def test_api_health() -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "capabilities" in data
    assert "adapters" in data


def test_api_today() -> None:
    response = client.get("/api/v1/today")
    assert response.status_code == 200
    data = response.json()
    assert "date" in data
    assert "openTaskCount" in data
    assert "recentNotes" in data
    assert "studyMinutes" in data


def test_api_tasks_crud() -> None:
    create_res = client.post(
        "/api/v1/tasks",
        json={"title": "API Task Title", "priority": "high", "due_date": "2026-08-10"},
    )
    assert create_res.status_code == 200
    task_data = create_res.json()
    assert task_data["title"] == "API Task Title"
    assert task_data["status"] == "todo"

    list_res = client.get("/api/v1/tasks")
    assert list_res.status_code == 200
    tasks = list_res.json()
    assert any(t["id"] == task_data["id"] for t in tasks)

    done_res = client.post(f"/api/v1/tasks/{task_data['id']}/done")
    assert done_res.status_code == 200
    assert done_res.json()["status"] == "done"


def test_api_notes_graph_and_search() -> None:
    create_res = client.post(
        "/api/v1/notes",
        json={
            "title": "API Note Title",
            "content": "FastAPI integration test. Links to [[Target Note]].",
            "tags": ["api"],
        },
    )
    assert create_res.status_code == 200
    note_data = create_res.json()

    graph_res = client.get("/api/v1/notes/graph")
    assert graph_res.status_code == 200
    graph = graph_res.json()
    assert "nodes" in graph
    assert "edges" in graph

    backlinks_res = client.get(f"/api/v1/notes/{note_data['id']}/backlinks")
    assert backlinks_res.status_code == 200


def test_api_sync_endpoints() -> None:
    status_res = client.get("/api/v1/sync/status")
    assert status_res.status_code == 200
    assert "adapters" in status_res.json()

    reconcile_res = client.post("/api/v1/sync/reconcile?dry_run=true")
    assert reconcile_res.status_code == 409
    assert "Google account is not connected" in reconcile_res.json()["detail"]

    conflicts_res = client.get("/api/v1/sync/conflicts")
    assert conflicts_res.status_code == 200


def test_api_ingestion_endpoints() -> None:
    create_res = client.post(
        "/api/v1/ingestion/jobs",
        json={"source_path": "ascend_architecture_directives.md", "job_type": "docling_document"},
    )
    assert create_res.status_code == 200
    job = create_res.json()
    assert job["status"] == "pending"

    list_res = client.get("/api/v1/ingestion/jobs")
    assert list_res.status_code == 200
    jobs = list_res.json()
    assert any(j["id"] == job["id"] for j in jobs)

    run_res = client.post(f"/api/v1/ingestion/jobs/{job['id']}/run")
    assert run_res.status_code == 200
    assert run_res.json()["status"] in ["completed", "failed"]
