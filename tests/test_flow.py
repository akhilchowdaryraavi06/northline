from tests.conftest import login

MAYA = "maya.chen@northline.example"
JORDAN = "jordan.hale@northline.example"
LUIS = "luis.ortega@northline.example"
PRIYA = "priya.shah@northline.example"
ELENA = "elena.voss@northline.example"
OWEN = "owen.blake@northline.example"
HANNAH = "hannah.kim@northline.example"
SAMIR = "samir.adeyemi@northline.example"


def file_request(client, headers, **overrides):
    payload = {
        "title": "Payment hold for a new vendor",
        "description": "Vendor invoice is waiting on the published finance route.",
        "category": "FINANCE",
        "priority": "MEDIUM",
        "amount": 8200,
        "external_ref": "PO-20001",
        "submit": True,
    }
    payload.update(overrides)
    response = client.post("/api/requests", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def open_task(dossier, task_type, role=None):
    for task in dossier["tasks"]:
        if task["status"] == "OPEN" and task["task_type"] == task_type and (role is None or task["assignee_role"] == role):
            return task
    raise AssertionError(dossier["tasks"])


def complete(client, headers, task_id, decision, comment=""):
    response = client.post(
        f"/api/tasks/{task_id}/complete",
        json={"decision": decision, "comment": comment},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def finance_department(client, headers):
    directory = client.get("/api/directory", headers=headers).json()
    return next(item for item in directory["departments"] if item["name"] == "Finance")


def test_health_and_home(client):
    assert client.get("/api/health").json()["status"] == "ok"
    home = client.get("/")
    assert home.status_code == 200
    assert "Northline" in home.text


def test_seed_dashboard_and_queues(client):
    luis = login(client, LUIS)
    dashboard = client.get("/api/dashboard", headers=luis).json()
    assert dashboard["breached_count"] >= 1
    assert dashboard["on_time_rate"] is not None
    assert 0 <= dashboard["on_time_rate"] <= 100
    rows = client.get("/api/requests", headers=luis).json()["requests"]
    hero = next(item for item in rows if item["title"] == "Payment hold for Apex Supplies")
    dossier = client.get(f"/api/requests/{hero['id']}", headers=luis).json()
    roles = sorted(task["assignee_role"] for task in dossier["tasks"] if task["status"] == "OPEN")
    assert roles == ["FINANCE_APPROVER", "MANAGER"]
    tasks = client.get("/api/tasks", headers=luis).json()["tasks"]
    assert any(task["task_type"] == "BOT" for task in tasks)
    hannah = login(client, HANNAH)
    security = client.get("/api/tasks", headers=hannah).json()["tasks"]
    assert any(task["assignee_role"] == "SECURITY_APPROVER" for task in security)


def test_requester_cannot_open_someone_elses_case(client):
    maya = login(client, MAYA)
    jordan = login(client, JORDAN)
    rows = client.get("/api/requests", headers=maya).json()["requests"]
    target = rows[0]["id"]
    denied = client.get(f"/api/requests/{target}", headers=jordan)
    assert denied.status_code == 403


def test_high_value_finance_dual_control_closes_and_commits_spend(client):
    maya = login(client, MAYA)
    luis = login(client, LUIS)
    priya = login(client, PRIYA)
    owen = login(client, OWEN)
    before = finance_department(client, luis)["committed_spend"]
    dossier = file_request(client, maya)
    assert dossier["request"]["matched_rule_name"] == "High-value finance dual control"
    assert dossier["request"]["status"] == "IN_TRIAGE"
    assert dossier["request"]["integration_warning"] in (None, "")
    triage = open_task(dossier, "TRIAGE")
    blocked = client.post(
        f"/api/tasks/{triage['id']}/complete",
        json={"decision": "ACCEPT", "comment": "no"},
        headers=maya,
    )
    assert blocked.status_code == 403
    dossier = complete(client, luis, triage["id"], "ACCEPT", "In scope")
    assert dossier["request"]["status"] == "PENDING_APPROVAL"
    roles = {task["assignee_role"] for task in dossier["tasks"] if task["status"] == "OPEN"}
    assert roles == {"MANAGER", "FINANCE_APPROVER"}
    manager = open_task(dossier, "APPROVAL", "MANAGER")
    dossier = complete(client, priya, manager["id"], "APPROVE", "Cost center confirmed")
    assert dossier["request"]["status"] == "PENDING_APPROVAL"
    finance = open_task(dossier, "APPROVAL", "FINANCE_APPROVER")
    dossier = complete(client, owen, finance["id"], "APPROVE", "Within policy")
    assert dossier["request"]["status"] == "IN_FULFILLMENT"
    fulfill = open_task(dossier, "FULFILLMENT")
    dossier = complete(client, luis, fulfill["id"], "COMPLETE", "Released to accounts payable")
    assert dossier["request"]["status"] == "CLOSED"
    after = finance_department(client, luis)["committed_spend"]
    assert after == before + 8200


def test_parallel_reject_cancels_the_other_approval(client):
    maya = login(client, MAYA)
    luis = login(client, LUIS)
    priya = login(client, PRIYA)
    dossier = file_request(client, maya, amount=9000, external_ref="PO-20002")
    triage = open_task(dossier, "TRIAGE")
    dossier = complete(client, luis, triage["id"], "ACCEPT", "In scope")
    manager = open_task(dossier, "APPROVAL", "MANAGER")
    response = client.post(
        f"/api/tasks/{manager['id']}/complete",
        json={"decision": "REJECT", "comment": ""},
        headers=priya,
    )
    assert response.status_code == 400
    dossier = complete(client, priya, manager["id"], "REJECT", "Not in the quarterly plan")
    assert dossier["request"]["status"] == "REJECTED"
    finance = next(task for task in dossier["tasks"] if task["assignee_role"] == "FINANCE_APPROVER")
    assert finance["status"] == "CANCELLED"


def test_high_risk_access_is_sequential_then_bot(client):
    jordan = login(client, JORDAN)
    luis = login(client, LUIS)
    hannah = login(client, HANNAH)
    elena = login(client, ELENA)
    dossier = file_request(
        client,
        jordan,
        title="Privileged access for the control review",
        description="Read access is needed for the quarterly control review.",
        category="ACCESS",
        priority="HIGH",
        amount=0,
        risk_level="HIGH",
        external_ref="PAYROLL-NEW",
    )
    assert dossier["request"]["matched_rule_name"] == "High-risk access review"
    triage = open_task(dossier, "TRIAGE")
    dossier = complete(client, luis, triage["id"], "ACCEPT", "In scope")
    open_roles = [task["assignee_role"] for task in dossier["tasks"] if task["status"] == "OPEN"]
    assert open_roles == ["SECURITY_APPROVER"]
    security = open_task(dossier, "APPROVAL", "SECURITY_APPROVER")
    dossier = complete(client, hannah, security["id"], "APPROVE", "Role is acceptable")
    manager = open_task(dossier, "APPROVAL", "MANAGER")
    dossier = complete(client, elena, manager["id"], "APPROVE", "Access is justified")
    assert dossier["request"]["status"] == "IN_FULFILLMENT"
    bot = open_task(dossier, "BOT")
    denied = client.post(
        "/api/integrations/uipath/callback",
        json={"task_id": bot["id"], "outcome": "success", "detail": "Provisioned"},
    )
    assert denied.status_code == 401
    done = client.post(
        "/api/integrations/uipath/callback",
        json={"task_id": bot["id"], "outcome": "success", "detail": "Provisioned"},
        headers={"X-Integration-Key": "demo-uipath-key"},
    )
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "CLOSED"


def test_budget_exception_still_routes(client):
    maya = login(client, MAYA)
    luis = login(client, LUIS)
    remaining = finance_department(client, luis)["remaining"]
    dossier = file_request(client, maya, amount=remaining + 1000, external_ref="PO-OVER")
    assert dossier["request"]["status"] == "IN_TRIAGE"
    assert "exceeds" in (dossier["request"]["integration_warning"] or "")
    finance_calls = [item for item in dossier["integrations"] if item["system"] == "FINANCE"]
    assert finance_calls and finance_calls[0]["success"] is False


def test_return_edit_and_resubmit(client):
    jordan = login(client, JORDAN)
    luis = login(client, LUIS)
    dossier = file_request(
        client,
        jordan,
        title="Docking station for a new desk",
        description="Need a dual docking station for the new desk setup.",
        category="IT",
        priority="LOW",
        amount=0,
        external_ref="",
        submit=False,
    )
    assert dossier["request"]["status"] == "DRAFT"
    blocked = client.post(f"/api/requests/{dossier['request']['id']}/submit", headers=jordan)
    assert blocked.status_code == 400
    dossier = client.patch(
        f"/api/requests/{dossier['request']['id']}",
        json={
            "title": "Docking station for a new desk",
            "description": "Need a dual docking station for the new desk setup.",
            "category": "IT",
            "priority": "LOW",
            "external_ref": "ASSET-771",
            "submit": True,
        },
        headers=jordan,
    ).json()
    triage = open_task(dossier, "TRIAGE")
    dossier = complete(client, luis, triage["id"], "RETURN", "Asset tag is missing")
    assert dossier["request"]["status"] == "RETURNED"
    dossier = client.patch(
        f"/api/requests/{dossier['request']['id']}",
        json={
            "title": "Docking station for a new desk",
            "description": "Need a dual docking station for the new desk setup.",
            "category": "IT",
            "priority": "LOW",
            "external_ref": "ASSET-771",
            "submit": True,
        },
        headers=jordan,
    ).json()
    assert dossier["request"]["status"] == "IN_TRIAGE"
    assert sum(1 for task in dossier["tasks"] if task["task_type"] == "TRIAGE") == 2


def test_rules_admin_only_and_simulate(client):
    maya = login(client, MAYA)
    samir = login(client, SAMIR)
    denied = client.post(
        "/api/rules",
        json={
            "name": "Should not save",
            "description": "Requester cannot publish rules.",
            "sort_order": 5,
            "sla_hours": 12,
            "active": True,
            "conditions": {"category": "IT"},
            "route": {"mode": "sequential", "steps": [{"role": "MANAGER", "label": "Department manager"}], "fulfillment": "agent"},
        },
        headers=maya,
    )
    assert denied.status_code == 403
    created = client.post(
        "/api/rules",
        json={
            "name": "Weekend IT watch",
            "description": "Weekend technology requests keep a short clock.",
            "sort_order": 5,
            "sla_hours": 6,
            "active": True,
            "conditions": {"category": "IT", "priority": ["HIGH"]},
            "route": {"mode": "sequential", "steps": [{"role": "MANAGER", "label": "Department manager"}], "fulfillment": "agent"},
        },
        headers=samir,
    )
    assert created.status_code == 200, created.text
    simulated = client.post(
        "/api/rules/simulate",
        json={"category": "ACCESS", "priority": "LOW", "amount": 0, "risk_level": "HIGH", "department_id": 1},
        headers=maya,
    )
    assert simulated.status_code == 200, simulated.text
    assert simulated.json()["rule_name"] == "High-risk access review"


def test_attachment_round_trip(client):
    maya = login(client, MAYA)
    dossier = file_request(client, maya, submit=False, external_ref="PO-FILE")
    uploaded = client.post(
        f"/api/requests/{dossier['request']['id']}/attachments",
        files={"file": ("note.txt", b"invoice copy", "text/plain")},
        headers=maya,
    )
    assert uploaded.status_code == 200, uploaded.text
    attachment = uploaded.json()["attachments"][0]
    downloaded = client.get(f"/api/attachments/{attachment['id']}", headers=maya)
    assert downloaded.status_code == 200
    assert downloaded.content == b"invoice copy"


def test_small_finance_uses_bot_and_agent_can_fail_it(client):
    maya = login(client, MAYA)
    luis = login(client, LUIS)
    priya = login(client, PRIYA)
    dossier = file_request(client, maya, amount=400, external_ref="INV-NEW", priority="LOW")
    assert dossier["request"]["matched_rule_name"] == "Standard finance with bot validation"
    dossier = complete(client, luis, open_task(dossier, "TRIAGE")["id"], "ACCEPT", "In scope")
    dossier = complete(client, priya, open_task(dossier, "APPROVAL", "MANAGER")["id"], "APPROVE", "Approved")
    bot = open_task(dossier, "BOT")
    failed = client.post(
        "/api/integrations/uipath/callback",
        json={"task_id": bot["id"], "outcome": "failed", "detail": "Vendor portal timed out"},
        headers=luis,
    )
    assert failed.status_code == 200, failed.text
    assert failed.json()["request"]["status"] == "EXCEPTION"
    recovered = client.post(
        f"/api/requests/{failed.json()['request']['id']}/recover",
        json={"mode": "retry", "comment": "Portal is back"},
        headers=luis,
    )
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["request"]["status"] == "IN_FULFILLMENT"
    bot = open_task(recovered.json(), "BOT")
    closed = client.post(
        "/api/integrations/uipath/callback",
        json={"task_id": bot["id"], "outcome": "success", "detail": "Coding check passed"},
        headers=luis,
    )
    assert closed.json()["request"]["status"] == "CLOSED"
