import copy
from datetime import timedelta

from app.catalog import DEFAULT_RULES, DEMO_PASSWORD
from app.clock import utcnow
from app.models import DecisionRule, Department, IntegrationLog, ProcessEvent, Request, Task, User
from app.security import hash_password
from app.workflow import add_audit

DEPARTMENTS = [
    ("finance", "Finance", "CC-410", 250000, 0),
    ("it", "Information Technology", "CC-220", 120000, 54000),
    ("hr", "Human Resources", "CC-150", 40000, 12000),
    ("security", "Information Security", "CC-225", 30000, 8000),
    ("coe", "Process Automation", "CC-010", 20000, 2000),
]

PEOPLE = [
    ("maya", "Maya Chen", "maya.chen@northline.example", "REQUESTER", "Finance analyst", "finance"),
    ("jordan", "Jordan Hale", "jordan.hale@northline.example", "REQUESTER", "Infrastructure engineer", "it"),
    ("nina", "Nina Patel", "nina.patel@northline.example", "REQUESTER", "HR coordinator", "hr"),
    ("luis", "Luis Ortega", "luis.ortega@northline.example", "AGENT", "Service desk lead", "it"),
    ("priya", "Priya Shah", "priya.shah@northline.example", "MANAGER", "Finance manager", "finance"),
    ("elena", "Elena Voss", "elena.voss@northline.example", "MANAGER", "IT manager", "it"),
    ("grace", "Grace Okonkwo", "grace.okonkwo@northline.example", "MANAGER", "HR manager", "hr"),
    ("owen", "Owen Blake", "owen.blake@northline.example", "FINANCE_APPROVER", "Controller", "finance"),
    ("hannah", "Hannah Kim", "hannah.kim@northline.example", "SECURITY_APPROVER", "Security lead", "security"),
    ("samir", "Samir Adeyemi", "samir.adeyemi@northline.example", "ADMIN", "Automation CoE lead", "coe"),
]

MANAGERS = {
    "finance": "priya",
    "it": "elena",
    "hr": "grace",
    "security": "hannah",
    "coe": "samir",
}


def seed(db):
    if db.query(User).first():
        return
    departments = {}
    for key, name, cost_center, budget, committed in DEPARTMENTS:
        department = Department(
            name=name,
            cost_center=cost_center,
            quarterly_budget=budget,
            committed_spend=committed,
        )
        db.add(department)
        db.flush()
        departments[key] = department

    password = hash_password(DEMO_PASSWORD)
    users = {}
    for key, name, email, role, title, dept_key in PEOPLE:
        user = User(
            name=name,
            email=email,
            password_hash=password,
            role=role,
            title=title,
            department_id=departments[dept_key].id,
        )
        db.add(user)
        db.flush()
        users[key] = user

    for dept_key, manager_key in MANAGERS.items():
        departments[dept_key].manager_user_id = users[manager_key].id

    rules = {}
    for spec in DEFAULT_RULES:
        rule = DecisionRule(
            name=spec["name"],
            description=spec["description"],
            sort_order=spec["sort_order"],
            sla_hours=spec["sla_hours"],
            conditions=spec["conditions"],
            route=spec["route"],
            active=True,
        )
        db.add(rule)
        db.flush()
        rules[rule.name] = rule
    add_audit(db, users["samir"], "DecisionRule", None, "PUBLISH", "Published the Northline decision pack")

    year = utcnow().year
    number = 2401
    for spec in scenarios():
        reference = f"NL-{year}-{number:04d}"
        number += 1
        build_case(db, spec, reference, users, departments, rules)

    closed_finance = (
        db.query(Request)
        .filter(Request.category == "FINANCE", Request.status == "CLOSED")
        .all()
    )
    departments["finance"].committed_spend = round(sum(item.amount for item in closed_finance), 2)
    db.flush()


def scenarios():
    return [
        {
            "title": "Payment hold for Apex Supplies",
            "description": "Vendor invoice is on hold. Release it only if the cost center and the controller both sign.",
            "category": "FINANCE",
            "priority": "MEDIUM",
            "amount": 8200,
            "external_ref": "PO-18422",
            "requester": "maya",
            "department": "finance",
            "rule": "High-value finance dual control",
            "stage": "approval",
            "submitted_hours_ago": 6,
        },
        {
            "title": "Capital software renewal",
            "description": "Annual renewal for the planning suite. Manager has signed. Controller review is still open.",
            "category": "FINANCE",
            "priority": "HIGH",
            "amount": 15000,
            "external_ref": "PO-19004",
            "requester": "maya",
            "department": "finance",
            "rule": "High-value finance dual control",
            "stage": "approval_partial",
            "submitted_hours_ago": 20,
        },
        {
            "title": "Privileged access to payroll warehouse",
            "description": "Read access for the quarterly control review. The role can export employee pay data.",
            "category": "ACCESS",
            "priority": "HIGH",
            "risk": "HIGH",
            "external_ref": "PAYROLL-WH",
            "requester": "jordan",
            "department": "it",
            "rule": "High-risk access review",
            "stage": "approval",
            "submitted_hours_ago": 8,
        },
        {
            "title": "Contractor VPN account",
            "description": "Named VPN account for a 30-day contractor. Risk is low, so it waits on the IT manager.",
            "category": "ACCESS",
            "priority": "LOW",
            "risk": "LOW",
            "external_ref": "VPN-CONTRACT",
            "requester": "jordan",
            "department": "it",
            "rule": "Standard access provisioning",
            "stage": "approval",
            "submitted_hours_ago": 5,
        },
        {
            "title": "Warehouse badge for weekend crew",
            "description": "Temporary badge profile for two contractors covering the weekend shift.",
            "category": "ACCESS",
            "priority": "MEDIUM",
            "risk": "LOW",
            "external_ref": "BADGE-WEEKEND",
            "requester": "jordan",
            "department": "it",
            "rule": "Standard access provisioning",
            "stage": "fulfillment",
            "submitted_hours_ago": 10,
        },
        {
            "title": "Invoice coding correction",
            "description": "A freight invoice posted to the wrong account. The bot failed before the coding check finished.",
            "category": "FINANCE",
            "priority": "LOW",
            "amount": 400,
            "external_ref": "INV-4419",
            "requester": "maya",
            "department": "finance",
            "rule": "Standard finance with bot validation",
            "stage": "exception",
            "submitted_hours_ago": 15,
        },
        {
            "title": "Laptop build for audit week",
            "description": "Hardened laptop for the visiting audit team. Manager has approved. The desk still has to image it.",
            "category": "IT",
            "priority": "MEDIUM",
            "external_ref": "ASSET-441",
            "requester": "maya",
            "department": "finance",
            "rule": "IT service request",
            "stage": "fulfillment",
            "submitted_hours_ago": 9,
        },
        {
            "title": "VPN concentrator saturation at Harbor campus",
            "description": "Remote staff are dropping off the concentrator. Needs a capacity change from the network vendor.",
            "category": "IT",
            "priority": "MEDIUM",
            "external_ref": "NET-7781",
            "requester": "jordan",
            "department": "it",
            "rule": "IT service request",
            "stage": "triage",
            "submitted_hours_ago": 30,
        },
        {
            "title": "Badge printer outage at Redwood campus",
            "description": "The only badge printer at Redwood is down and new hires arrive this afternoon.",
            "category": "IT",
            "priority": "CRITICAL",
            "external_ref": "ASSET-902",
            "requester": "jordan",
            "department": "it",
            "rule": "Critical fast path",
            "stage": "triage",
            "submitted_hours_ago": 3.4,
        },
        {
            "title": "Contractor cost center correction",
            "description": "Three contractors were hired into the old cost center. Move them before payroll locks.",
            "category": "HR",
            "priority": "MEDIUM",
            "external_ref": "EMP-3320",
            "requester": "nina",
            "department": "hr",
            "rule": "HR data change",
            "stage": "triage",
            "submitted_hours_ago": 3,
        },
        {
            "title": "Docking station request missing asset tag",
            "description": "Request for a dual docking station. The desk sent it back because the current asset tag was blank.",
            "category": "IT",
            "priority": "LOW",
            "external_ref": "ASSET-TBD",
            "requester": "jordan",
            "department": "it",
            "rule": "IT service request",
            "stage": "returned",
            "submitted_hours_ago": 12,
        },
        {
            "title": "Possible duplicate freight invoice",
            "description": "Might already be in the last batch. Holding it as a draft until the statement is checked.",
            "category": "FINANCE",
            "priority": "LOW",
            "amount": 640,
            "external_ref": "INV-4402",
            "requester": "maya",
            "department": "finance",
            "rule": "Standard finance with bot validation",
            "stage": "draft",
            "submitted_hours_ago": 2,
        },
        {
            "title": "Unbudgeted offsite for sales kickoff",
            "description": "Venue deposit sits outside the quarterly plan. Submitted for an exception and rejected.",
            "category": "FINANCE",
            "priority": "HIGH",
            "amount": 22000,
            "external_ref": "EVT-19",
            "requester": "maya",
            "department": "finance",
            "rule": "High-value finance dual control",
            "stage": "rejected",
            "submitted_hours_ago": 80,
            "duration_hours": 10,
        },
        closed("Payment release for Northwind Paper", "FINANCE", "LOW", 900, "", "INV-2201", "maya", "finance", "Standard finance with bot validation", 90, 6),
        closed("Regional workshop deposit", "FINANCE", "HIGH", 6400, "", "PO-17770", "maya", "finance", "High-value finance dual control", 200, 60),
        closed("Analyst access to the planning cube", "ACCESS", "MEDIUM", 0, "LOW", "CUBE-PLAN", "jordan", "it", "Standard access provisioning", 70, 5),
        closed("Monitor replacement for Harbor reception", "IT", "MEDIUM", 0, "", "ASSET-118", "jordan", "it", "IT service request", 60, 8),
        closed("Preferred name correction", "HR", "LOW", 0, "", "EMP-2281", "nina", "hr", "HR data change", 120, 20),
        closed("Freight accrual true-up", "FINANCE", "MEDIUM", 1500, "", "INV-2290", "maya", "finance", "Standard finance with bot validation", 140, 30, True),
        closed("Production database console access", "ACCESS", "HIGH", 0, "HIGH", "DB-PROD", "jordan", "it", "High-risk access review", 80, 10),
        closed("Packet loss on the Redwood uplink", "IT", "CRITICAL", 0, "", "NET-7004", "jordan", "it", "Critical fast path", 40, 3),
        closed("Petty cash top-up for the front desk", "FINANCE", "LOW", 2200, "", "PC-19", "maya", "finance", "Standard finance with bot validation", 30, 12),
        closed("Loaner laptops for orientation", "IT", "LOW", 0, "", "ASSET-550", "jordan", "it", "IT service request", 250, 18),
    ]


def closed(title, category, priority, amount, risk, external_ref, requester, department, rule, submitted_hours_ago, duration_hours, flaky=False):
    return {
        "title": title,
        "description": f"{title}. Closed in the sample history so the command center has a cycle time and an SLA result.",
        "category": category,
        "priority": priority,
        "amount": amount,
        "risk": risk,
        "external_ref": external_ref,
        "requester": requester,
        "department": department,
        "rule": rule,
        "stage": "closed",
        "submitted_hours_ago": submitted_hours_ago,
        "duration_hours": duration_hours,
        "flaky": flaky,
    }


def build_case(db, spec, reference, users, departments, rules):
    now = utcnow()
    stage = spec["stage"]
    start = now - timedelta(hours=float(spec["submitted_hours_ago"]))
    if stage == "closed" or stage == "rejected":
        end = start + timedelta(hours=float(spec["duration_hours"]))
    else:
        end = now
    rule = rules[spec["rule"]]
    department = departments[spec["department"]]
    requester = users[spec["requester"]]
    status = {
        "draft": "DRAFT",
        "triage": "IN_TRIAGE",
        "returned": "RETURNED",
        "approval": "PENDING_APPROVAL",
        "approval_partial": "PENDING_APPROVAL",
        "fulfillment": "IN_FULFILLMENT",
        "exception": "EXCEPTION",
        "closed": "CLOSED",
        "rejected": "REJECTED",
    }[stage]
    request = Request(
        reference=reference,
        title=spec["title"],
        description=spec["description"],
        category=spec["category"],
        priority=spec["priority"],
        amount=float(spec.get("amount") or 0),
        risk_level=spec.get("risk") or "",
        external_ref=spec.get("external_ref") or "",
        department_id=department.id,
        requester_id=requester.id,
        status=status,
        created_at=start,
        updated_at=end if stage in ("closed", "rejected") else now,
        submitted_at=None if stage == "draft" else start,
        closed_at=end if stage in ("closed", "rejected") else None,
        matched_rule_id=None if stage == "draft" else rule.id,
        matched_rule_name="" if stage == "draft" else rule.name,
        route_snapshot=None if stage == "draft" else copy.deepcopy(rule.route),
        sla_due_at=None if stage == "draft" else start + timedelta(hours=rule.sla_hours),
        route_cursor=0,
    )
    db.add(request)
    db.flush()
    if stage == "draft":
        log_event(db, request, "CREATED", requester, start, detail="Draft opened")
        return
    log_event(db, request, "SUBMITTED", requester, start, "DRAFT", "IN_TRIAGE", detail=rule.name)
    directory_log(db, request, requester, department, start)
    if request.category == "FINANCE":
        budget_log(db, request, department, start, spec.get("flaky", False))
    lay_down(db, request, users, department, stage, start, end)


def lay_down(db, request, users, department, stage, start, end):
    luis = users["luis"]
    route = request.route_snapshot or {}
    steps = route.get("steps") or []
    if stage == "triage":
        make_task(db, request, "TRIAGE", "AGENT", None, 0, "OPEN", None, start, None, None, "")
        return

    triaged_at = point(start, end, 0.22)
    if stage == "returned":
        make_task(
            db, request, "TRIAGE", "AGENT", None, 0, "DONE", "RETURN", start, triaged_at, luis,
            "Asset tag is missing, so the desk cannot build this yet.",
        )
        log_event(db, request, "RETURNED", luis, triaged_at, "IN_TRIAGE", "RETURNED", "Asset tag is missing, so the desk cannot build this yet.")
        return

    make_task(db, request, "TRIAGE", "AGENT", None, 0, "DONE", "ACCEPT", start, triaged_at, luis, "In scope for the desk.")
    log_event(db, request, "TRIAGED", luis, triaged_at, "IN_TRIAGE", "PENDING_APPROVAL", "In scope for the desk.", "Accepted into the route")

    if route.get("mode") == "parallel":
        if stage == "approval":
            for index, step in enumerate(steps):
                make_task(db, request, "APPROVAL", step["role"], actor_id(users, department, step["role"]), index, "OPEN", None, triaged_at, None, None, "")
            return
        if stage == "approval_partial":
            for index, step in enumerate(steps):
                if index == 0:
                    who = actor(users, department, step["role"])
                    done_at = point(start, end, 0.62)
                    make_task(db, request, "APPROVAL", step["role"], who.id, index, "DONE", "APPROVE", triaged_at, done_at, who, "Cost center confirmed.")
                    log_event(db, request, "APPROVED", who, done_at, "PENDING_APPROVAL", "PENDING_APPROVAL", "Cost center confirmed.", step["label"])
                else:
                    make_task(db, request, "APPROVAL", step["role"], actor_id(users, department, step["role"]), index, "OPEN", None, triaged_at, None, None, "")
            return
        if stage == "rejected":
            for index, step in enumerate(steps):
                who = actor(users, department, step["role"])
                if index == 0:
                    done_at = point(start, end, 0.7)
                    make_task(db, request, "APPROVAL", step["role"], who.id, index, "DONE", "REJECT", triaged_at, done_at, who, "Not in the quarterly plan.")
                    log_event(db, request, "REJECTED", who, done_at, "PENDING_APPROVAL", "REJECTED", "Not in the quarterly plan.", step["label"])
                else:
                    make_task(db, request, "APPROVAL", step["role"], who.id, index, "CANCELLED", None, triaged_at, end, None, "")
            return
        for index, step in enumerate(steps):
            who = actor(users, department, step["role"])
            done_at = point(start, end, 0.45 + index * 0.15)
            make_task(db, request, "APPROVAL", step["role"], who.id, index, "DONE", "APPROVE", triaged_at, done_at, who, "Approved.")
            log_event(db, request, "APPROVED", who, done_at, "PENDING_APPROVAL", "PENDING_APPROVAL", "Approved.", step["label"])
    else:
        if stage == "approval":
            step = steps[0]
            make_task(db, request, "APPROVAL", step["role"], actor_id(users, department, step["role"]), 0, "OPEN", None, triaged_at, None, None, "")
            return
        if stage == "rejected":
            step = steps[0]
            who = actor(users, department, step["role"])
            done_at = point(start, end, 0.7)
            make_task(db, request, "APPROVAL", step["role"], who.id, 0, "DONE", "REJECT", triaged_at, done_at, who, "Not in the quarterly plan.")
            log_event(db, request, "REJECTED", who, done_at, "PENDING_APPROVAL", "REJECTED", "Not in the quarterly plan.", step["label"])
            return
        for index, step in enumerate(steps):
            who = actor(users, department, step["role"])
            done_at = point(start, end, 0.4 + index * 0.18)
            make_task(db, request, "APPROVAL", step["role"], who.id, index, "DONE", "APPROVE", triaged_at, done_at, who, "Approved.")
            log_event(db, request, "APPROVED", who, done_at, "PENDING_APPROVAL", "PENDING_APPROVAL", "Approved.", step["label"])

    if stage == "fulfillment":
        open_fulfillment(db, request, route, end)
        return
    if stage == "exception":
        failed_at = point(start, end, 0.8)
        make_task(db, request, "BOT", "RPA", None, 100, "DONE", "FAIL", point(start, end, 0.62), failed_at, None, "Vendor portal timed out before the coding check finished.")
        bot_log(db, request, point(start, end, 0.62), queued=True)
        bot_log(db, request, failed_at, queued=False, success=False, detail="Vendor portal timed out before the coding check finished.")
        log_event(db, request, "BOT_FAILED", None, failed_at, "IN_FULFILLMENT", "EXCEPTION", "Vendor portal timed out before the coding check finished.", "UiPath")
        return
    if stage == "closed":
        if route.get("fulfillment") == "bot":
            make_task(db, request, "BOT", "RPA", None, 100, "DONE", "COMPLETE", point(start, end, 0.72), end, None, "Bot completed the fulfillment checks.")
            bot_log(db, request, point(start, end, 0.72), queued=True)
            bot_log(db, request, end, queued=False, success=True, detail="Completed")
            log_event(db, request, "BOT_COMPLETED", None, end, "IN_FULFILLMENT", "CLOSED", "Bot completed the fulfillment checks.", "UiPath")
        else:
            make_task(db, request, "FULFILLMENT", "AGENT", None, 100, "DONE", "COMPLETE", point(start, end, 0.72), end, luis, "Fulfilled and confirmed with the requester.")
            log_event(db, request, "CLOSED", luis, end, "IN_FULFILLMENT", "CLOSED", "Fulfilled and confirmed with the requester.", "Service desk")


def open_fulfillment(db, request, route, end):
    opened = point(request.submitted_at, end, 0.7)
    if route.get("fulfillment") == "bot":
        make_task(db, request, "BOT", "RPA", None, 100, "OPEN", None, opened, None, None, "")
        bot_log(db, request, opened, queued=True)
        log_event(db, request, "BOT_QUEUED", None, opened, "PENDING_APPROVAL", "IN_FULFILLMENT", detail="UiPath queue")
    else:
        make_task(db, request, "FULFILLMENT", "AGENT", None, 100, "OPEN", None, opened, None, None, "")
        log_event(db, request, "FULFILLMENT_STARTED", None, opened, "PENDING_APPROVAL", "IN_FULFILLMENT", detail="Service desk queue")


def actor(users, department, role):
    if role == "MANAGER":
        for user in users.values():
            if user.id == department.manager_user_id:
                return user
    if role == "FINANCE_APPROVER":
        return users["owen"]
    if role == "SECURITY_APPROVER":
        return users["hannah"]
    return users["luis"]


def actor_id(users, department, role):
    if role == "MANAGER":
        return department.manager_user_id
    return None


def point(start, end, frac):
    return start + (end - start) * frac


def make_task(db, request, task_type, role, assignee_id, step_index, status, decision, opened, completed, completed_by, comment):
    db.add(
        Task(
            request_id=request.id,
            step_index=step_index,
            task_type=task_type,
            assignee_role=role,
            assignee_id=assignee_id,
            status=status,
            decision=decision,
            comment=comment,
            opened_at=opened,
            due_at=request.sla_due_at,
            completed_at=completed,
            completed_by_id=None if completed_by is None else completed_by.id,
        )
    )


def log_event(db, request, action, actor, when, from_status="", to_status="", comment="", detail=""):
    db.add(
        ProcessEvent(
            request_id=request.id,
            action=action,
            from_status=from_status,
            to_status=to_status,
            actor_id=None if actor is None else actor.id,
            comment=comment,
            detail=detail,
            created_at=when,
        )
    )


def directory_log(db, request, requester, department, when):
    db.add(
        IntegrationLog(
            request_id=request.id,
            system="HRMS",
            direction="OUTBOUND",
            endpoint=f"/employees/{requester.id}",
            status_code=200,
            success=True,
            request_body={"employee_id": requester.id},
            response_body={
                "employee": requester.name,
                "email": requester.email,
                "title": requester.title,
                "department": department.name,
                "cost_center": department.cost_center,
                "active": True,
            },
            created_at=when,
        )
    )


def budget_log(db, request, department, when, flaky):
    if flaky:
        db.add(
            IntegrationLog(
                request_id=request.id,
                system="FINANCE",
                direction="OUTBOUND",
                endpoint=f"/cost-centers/{department.cost_center}/check",
                status_code=504,
                success=False,
                request_body={"amount": request.amount, "cost_center": department.cost_center},
                response_body={"result": "TIMEOUT"},
                created_at=when,
            )
        )
        when = when + timedelta(minutes=2)
    remaining = round(department.quarterly_budget - department.committed_spend, 2)
    db.add(
        IntegrationLog(
            request_id=request.id,
            system="FINANCE",
            direction="OUTBOUND",
            endpoint=f"/cost-centers/{department.cost_center}/check",
            status_code=200,
            success=True,
            request_body={"amount": request.amount, "cost_center": department.cost_center},
            response_body={
                "amount": request.amount,
                "remaining": remaining,
                "committed": department.committed_spend,
                "budget": department.quarterly_budget,
                "result": "PASS",
            },
            created_at=when,
        )
    )


def bot_log(db, request, when, queued, success=True, detail=""):
    if queued:
        db.add(
            IntegrationLog(
                request_id=request.id,
                system="UIPATH",
                direction="OUTBOUND",
                endpoint="/bots/northline-fulfillment/jobs",
                status_code=202,
                success=True,
                request_body={"reference": request.reference, "category": request.category},
                response_body={"state": "QUEUED"},
                created_at=when,
            )
        )
        return
    db.add(
        IntegrationLog(
            request_id=request.id,
            system="UIPATH",
            direction="INBOUND",
            endpoint="/integrations/uipath/callback",
            status_code=200 if success else 422,
            success=success,
            request_body={"reference": request.reference, "outcome": "success" if success else "failed"},
            response_body={"reference": request.reference, "state": "COMPLETED" if success else "FAILED", "detail": detail},
            created_at=when,
        )
    )
