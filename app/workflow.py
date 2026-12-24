"""Case lifecycle: rule match, triage, approval, fulfillment, and bot callback."""

from app.catalog import (
    CATEGORIES,
    FALLBACK_ROUTE,
    FALLBACK_SLA_HOURS,
    PRIORITIES,
    RISKS,
    STEP_ROLES,
)
from app.clock import utcnow
from app.models import (
    AuditLog,
    DecisionRule,
    Department,
    IntegrationLog,
    ProcessEvent,
    Request,
    Task,
    User,
)


class WorkflowError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def add_audit(db, actor, entity, entity_id, action, detail=""):
    db.add(
        AuditLog(
            entity=entity,
            entity_id=entity_id,
            action=action,
            actor_id=None if actor is None else actor.id,
            detail=detail[:2000],
            created_at=utcnow(),
        )
    )


def add_event(db, request, actor, action, from_status, to_status, comment="", detail=""):
    db.add(
        ProcessEvent(
            request_id=request.id,
            action=action,
            from_status=from_status or "",
            to_status=to_status or "",
            actor_id=None if actor is None else actor.id,
            comment=(comment or "")[:2000],
            detail=(detail or "")[:500],
            created_at=utcnow(),
        )
    )


def add_integration(db, request_id, system, direction, endpoint, status_code, success, request_body, response_body):
    db.add(
        IntegrationLog(
            request_id=request_id,
            system=system,
            direction=direction,
            endpoint=endpoint,
            status_code=status_code,
            success=success,
            request_body=request_body,
            response_body=response_body,
            created_at=utcnow(),
        )
    )


def clip(value, limit):
    text = "" if value is None else str(value).strip()
    return text[:limit]


def as_amount(value):
    if value in (None, ""):
        return 0.0
    try:
        amount = round(float(value), 2)
    except (TypeError, ValueError) as exc:
        raise WorkflowError("Amount needs to be a number") from exc
    if amount < 0 or amount > 100_000_000:
        raise WorkflowError("Amount is out of range")
    return amount


def context_from_request(request):
    return {
        "category": request.category,
        "priority": request.priority,
        "amount": request.amount or 0,
        "risk": request.risk_level or "",
    }


def normalize_context(payload):
    category = clip(payload.get("category"), 24).upper()
    priority = clip(payload.get("priority") or "MEDIUM", 24).upper()
    risk = clip(payload.get("risk_level") or payload.get("risk") or "", 16).upper()
    if category not in CATEGORIES:
        raise WorkflowError("Choose a category: access, finance, HR, or IT")
    if priority not in PRIORITIES:
        raise WorkflowError("Choose a priority")
    if category != "ACCESS":
        risk = ""
    elif risk and risk not in RISKS:
        raise WorkflowError("Risk needs to be low, medium, or high")
    amount = as_amount(payload.get("amount"))
    if category != "FINANCE":
        amount = 0.0
    return {"category": category, "priority": priority, "amount": amount, "risk": risk}


def rule_matches(rule, ctx):
    conditions = rule.conditions or {}
    if "category" in conditions and ctx["category"] != conditions["category"]:
        return False
    if "priority" in conditions and ctx["priority"] not in conditions["priority"]:
        return False
    if "risk" in conditions and ctx["risk"] not in conditions["risk"]:
        return False
    if "min_amount" in conditions and float(ctx["amount"]) < float(conditions["min_amount"]):
        return False
    if "max_amount" in conditions and float(ctx["amount"]) > float(conditions["max_amount"]):
        return False
    return True


def match_rule(db, ctx):
    rules = (
        db.query(DecisionRule)
        .filter(DecisionRule.active.is_(True))
        .order_by(DecisionRule.sort_order.asc(), DecisionRule.id.asc())
        .all()
    )
    for rule in rules:
        if rule_matches(rule, ctx):
            return rule
    return None


def explain_conditions(rule):
    if rule is None:
        return "No active rule matched, so the fallback route is used."
    conditions = rule.conditions or {}
    if not conditions:
        return "This rule matches every request that reaches it."
    bits = []
    if "category" in conditions:
        bits.append(f"category is {conditions['category']}")
    if "priority" in conditions:
        bits.append("priority is " + " or ".join(conditions["priority"]))
    if "risk" in conditions:
        bits.append("risk is " + " or ".join(conditions["risk"]))
    if "min_amount" in conditions:
        bits.append(f"amount is at least ${float(conditions['min_amount']):,.0f}")
    if "max_amount" in conditions:
        bits.append(f"amount is at most ${float(conditions['max_amount']):,.0f}")
    return "Matches when " + ", and ".join(bits) + "."


def route_summary(route, sla_hours):
    steps = route.get("steps") or []
    labels = [step.get("label") or step.get("role") for step in steps]
    if route.get("mode") == "parallel":
        path = " and ".join(labels)
        mode = "in parallel"
    else:
        path = ", then ".join(labels)
        mode = "in order"
    fulfillment = "a UiPath bot" if route.get("fulfillment") == "bot" else "the service desk"
    return f"After triage, approval runs {mode}: {path}. Fulfillment goes to {fulfillment}. SLA is {sla_hours} hours."


def simulate(db, payload):
    ctx = normalize_context(payload)
    rule = match_rule(db, ctx)
    route = rule.route if rule else FALLBACK_ROUTE
    sla_hours = rule.sla_hours if rule else FALLBACK_SLA_HOURS
    department = None
    if payload.get("department_id"):
        department = db.get(Department, int(payload["department_id"]))
    assignees = []
    for step in route.get("steps") or []:
        who = "Queue"
        if step["role"] == "MANAGER":
            who = "Department manager"
            if department and department.manager_user_id:
                manager = db.get(User, department.manager_user_id)
                if manager:
                    who = manager.name
        elif step["role"] == "FINANCE_APPROVER":
            who = "Finance controller queue"
        elif step["role"] == "SECURITY_APPROVER":
            who = "Security queue"
        assignees.append({"role": step["role"], "label": step.get("label") or step["role"], "who": who})
    fulfillment = route.get("fulfillment", "agent")
    return {
        "rule_name": rule.name if rule else "Unmatched fallback",
        "description": rule.description if rule else "No active rule matched.",
        "explanation": explain_conditions(rule),
        "sla_hours": sla_hours,
        "route": route,
        "fulfillment": fulfillment,
        "assignees": assignees,
        "summary": route_summary(route, sla_hours),
    }


def can_view(user, request):
    if user.role != "REQUESTER":
        return True
    return request.requester_id == user.id


def get_request(db, user, request_id):
    item = db.get(Request, request_id)
    if item is None:
        raise WorkflowError("Request not found", 404)
    if not can_view(user, item):
        raise WorkflowError("You do not have access to this request", 403)
    return item


def can_complete(user, task, request):
    if task is None or task.status != "OPEN":
        return False
    if user.role == "ADMIN":
        return True
    if task.task_type == "BOT":
        return user.role == "AGENT"
    if task.task_type in ("TRIAGE", "FULFILLMENT"):
        return user.role == "AGENT"
    if task.task_type == "APPROVAL":
        if task.assignee_id:
            return task.assignee_id == user.id
        return task.assignee_role == user.role
    return False


def next_reference(db):
    year = utcnow().year
    highest = 2400
    for (reference,) in db.query(Request.reference).all():
        try:
            highest = max(highest, int(str(reference).rsplit("-", 1)[-1]))
        except ValueError:
            continue
    return f"NL-{year}-{highest + 1:04d}"


def resolve_department(db, actor, payload):
    if actor.role == "ADMIN" and payload.get("department_id"):
        department = db.get(Department, int(payload["department_id"]))
        if department is None:
            raise WorkflowError("Department not found", 404)
        return department
    department = db.get(Department, actor.department_id)
    if department is None:
        raise WorkflowError("Your department is not set up", 400)
    return department


def apply_fields(request, payload, department):
    ctx = normalize_context({**payload, "category": payload.get("category") or request.category})
    title = clip(payload.get("title", request.title), 160)
    if len(title) < 4:
        raise WorkflowError("Title needs at least 4 characters")
    request.title = title
    request.description = clip(payload.get("description", request.description), 5000)
    request.category = ctx["category"]
    request.priority = ctx["priority"]
    request.amount = ctx["amount"]
    request.risk_level = ctx["risk"]
    if "external_ref" in payload:
        request.external_ref = clip(payload.get("external_ref"), 80)
    request.department_id = department.id
    request.updated_at = utcnow()


def editable(user, request):
    if request.status not in ("DRAFT", "RETURNED"):
        return False
    return user.role == "ADMIN" or user.id == request.requester_id


def create_request(db, actor, payload):
    department = resolve_department(db, actor, payload)
    now = utcnow()
    request = Request(
        reference=next_reference(db),
        title="",
        description="",
        category="IT",
        priority="MEDIUM",
        amount=0,
        risk_level="",
        external_ref="",
        department_id=department.id,
        requester_id=actor.id,
        status="DRAFT",
        created_at=now,
        updated_at=now,
    )
    db.add(request)
    db.flush()
    apply_fields(request, payload, department)
    add_event(db, request, actor, "CREATED", "", "DRAFT", detail="Draft opened")
    add_audit(db, actor, "Request", request.id, "CREATE", request.reference)
    return request


def update_request(db, request, actor, payload):
    if not editable(actor, request):
        raise WorkflowError("This request can only be edited while it is a draft or returned", 403)
    department = resolve_department(db, actor, payload)
    apply_fields(request, payload, department)
    add_event(db, request, actor, "UPDATED", request.status, request.status)


def ensure_submittable(request):
    if request.status not in ("DRAFT", "RETURNED"):
        raise WorkflowError("This request has already been submitted")
    if len((request.description or "").strip()) < 10:
        raise WorkflowError("Description needs at least 10 characters")
    if not (request.external_ref or "").strip():
        raise WorkflowError("Add the reference for this category before submitting")
    if request.category == "ACCESS" and request.risk_level not in RISKS:
        raise WorkflowError("Access requests need a risk level")
    if request.category == "FINANCE" and request.amount <= 0:
        raise WorkflowError("Finance requests need an amount")


def money(amount):
    return f"${amount:,.2f}"


def call_directory(db, request, requester, department):
    add_integration(
        db,
        request.id,
        "HRMS",
        "OUTBOUND",
        f"/employees/{requester.id}",
        200,
        True,
        {"employee_id": requester.id},
        {
            "employee": requester.name,
            "email": requester.email,
            "title": requester.title,
            "department": department.name,
            "cost_center": department.cost_center,
            "active": True,
        },
    )


def call_budget(db, request, department):
    remaining = round(department.quarterly_budget - department.committed_spend, 2)
    over = request.amount > remaining + 0.001
    add_integration(
        db,
        request.id,
        "FINANCE",
        "OUTBOUND",
        f"/cost-centers/{department.cost_center}/check",
        409 if over else 200,
        not over,
        {"amount": request.amount, "cost_center": department.cost_center},
        {
            "amount": request.amount,
            "remaining": remaining,
            "committed": department.committed_spend,
            "budget": department.quarterly_budget,
            "result": "EXCEPTION" if over else "PASS",
        },
    )
    if over:
        request.integration_warning = (
            f"Amount {money(request.amount)} exceeds the remaining quarterly budget "
            f"({money(remaining)}). The request can still move, with an exception flag on the record."
        )
    else:
        request.integration_warning = None


def open_task(db, request, task_type, role, assignee_id, step_index):
    db.add(
        Task(
            request_id=request.id,
            step_index=step_index,
            task_type=task_type,
            assignee_role=role,
            assignee_id=assignee_id,
            status="OPEN",
            opened_at=utcnow(),
            due_at=request.sla_due_at,
        )
    )


def manager_id(db, request):
    department = db.get(Department, request.department_id)
    if department is None or not department.manager_user_id:
        raise WorkflowError("This department has no manager configured")
    if department.manager_user_id == request.requester_id:
        raise WorkflowError("The requester cannot be the approver. Assign a different department manager.")
    return department.manager_user_id


def assignee_for(db, request, role):
    if role == "MANAGER":
        return manager_id(db, request)
    if role not in STEP_ROLES:
        raise WorkflowError("That approval role is not supported")
    return None


def open_step(db, request, step, index):
    open_task(db, request, "APPROVAL", step["role"], assignee_for(db, request, step["role"]), index)


def start_approvals(db, request, actor, comment=""):
    route = request.route_snapshot or FALLBACK_ROUTE
    steps = route.get("steps") or []
    if not steps:
        raise WorkflowError("This request has no approval route")
    previous = request.status
    request.status = "PENDING_APPROVAL"
    if route.get("mode") == "parallel":
        request.route_cursor = len(steps)
        for index, step in enumerate(steps):
            open_step(db, request, step, index)
    else:
        request.route_cursor = 0
        open_step(db, request, steps[0], 0)
    request.updated_at = utcnow()
    add_event(db, request, actor, "TRIAGED", previous, request.status, comment, "Accepted into the route")


def start_fulfillment(db, request, actor):
    route = request.route_snapshot or FALLBACK_ROUTE
    previous = request.status
    request.status = "IN_FULFILLMENT"
    request.updated_at = utcnow()
    if route.get("fulfillment") == "bot":
        open_task(db, request, "BOT", "RPA", None, 100)
        add_integration(
            db,
            request.id,
            "UIPATH",
            "OUTBOUND",
            "/bots/northline-fulfillment/jobs",
            202,
            True,
            {"reference": request.reference, "category": request.category},
            {"state": "QUEUED"},
        )
        add_event(db, request, actor, "BOT_QUEUED", previous, request.status, detail="UiPath queue")
    else:
        open_task(db, request, "FULFILLMENT", "AGENT", None, 100)
        add_event(db, request, actor, "FULFILLMENT_STARTED", previous, request.status, detail="Service desk queue")


def cancel_open(db, request_id):
    now = utcnow()
    rows = db.query(Task).filter(Task.request_id == request_id, Task.status == "OPEN").all()
    for task in rows:
        task.status = "CANCELLED"
        task.completed_at = now


def finish_task(task, actor, decision, comment):
    task.status = "DONE"
    task.decision = decision
    task.comment = comment or ""
    task.completed_at = utcnow()
    task.completed_by_id = None if actor is None else actor.id


def close_request(db, request, actor, action, comment, detail=""):
    previous = request.status
    request.status = "CLOSED"
    request.closed_at = utcnow()
    request.updated_at = request.closed_at
    if request.category == "FINANCE" and request.amount:
        department = db.get(Department, request.department_id)
        if department is not None:
            department.committed_spend = round(department.committed_spend + request.amount, 2)
    add_event(db, request, actor, action, previous, "CLOSED", comment, detail)
    add_audit(db, actor, "Request", request.id, "CLOSE", request.reference)


def submit_request(db, request, actor):
    if actor.role != "ADMIN" and actor.id != request.requester_id:
        raise WorkflowError("Only the requester can submit this request", 403)
    ensure_submittable(request)
    requester = db.get(User, request.requester_id)
    department = db.get(Department, request.department_id)
    call_directory(db, request, requester, department)
    if request.category == "FINANCE":
        call_budget(db, request, department)
    ctx = context_from_request(request)
    rule = match_rule(db, ctx)
    previous = request.status
    now = utcnow()
    request.submitted_at = now
    request.matched_rule_id = None if rule is None else rule.id
    request.matched_rule_name = rule.name if rule else "Unmatched fallback"
    request.route_snapshot = rule.route if rule else FALLBACK_ROUTE
    request.sla_due_at = now_plus_hours(rule.sla_hours if rule else FALLBACK_SLA_HOURS)
    request.status = "IN_TRIAGE"
    request.route_cursor = 0
    request.updated_at = now
    open_task(db, request, "TRIAGE", "AGENT", None, 0)
    add_event(
        db,
        request,
        actor,
        "SUBMITTED",
        previous,
        "IN_TRIAGE",
        detail=request.matched_rule_name,
    )
    add_audit(db, actor, "Request", request.id, "SUBMIT", request.matched_rule_name)


def now_plus_hours(hours):
    from datetime import timedelta

    return utcnow() + timedelta(hours=int(hours))


def approval_followup(db, request, task, actor):
    route = request.route_snapshot or FALLBACK_ROUTE
    steps = route.get("steps") or []
    label = step_label(route, task)
    if route.get("mode") == "parallel":
        still_open = (
            db.query(Task)
            .filter(Task.request_id == request.id, Task.task_type == "APPROVAL", Task.status == "OPEN")
            .count()
        )
        if still_open:
            add_event(db, request, actor, "APPROVED", request.status, request.status, task.comment, label)
            request.updated_at = utcnow()
            return
        add_event(db, request, actor, "APPROVED", request.status, request.status, task.comment, label)
        start_fulfillment(db, request, actor)
        return
    add_event(db, request, actor, "APPROVED", request.status, request.status, task.comment, label)
    next_index = task.step_index + 1
    if next_index < len(steps):
        request.route_cursor = next_index
        open_step(db, request, steps[next_index], next_index)
        request.updated_at = utcnow()
        return
    start_fulfillment(db, request, actor)


def step_label(route, task):
    steps = (route or {}).get("steps") or []
    if 0 <= task.step_index < len(steps):
        return steps[task.step_index].get("label") or ""
    return ""


def complete_task(db, actor, task_id, decision, comment):
    task = db.get(Task, task_id)
    if task is None:
        raise WorkflowError("Task not found", 404)
    request = get_request(db, actor, task.request_id)
    if not can_complete(actor, task, request):
        raise WorkflowError("This task is not assigned to you", 403)
    decision = (decision or "").upper()
    comment = clip(comment, 2000)
    expected = {
        "TRIAGE": {"ACCEPT", "RETURN"},
        "APPROVAL": {"APPROVE", "REJECT"},
        "FULFILLMENT": {"COMPLETE"},
        "BOT": {"COMPLETE", "FAIL"},
    }
    if decision not in expected.get(task.task_type, set()):
        raise WorkflowError("That decision does not fit this task")
    if decision in {"RETURN", "REJECT", "FAIL"} and len(comment) < 3:
        raise WorkflowError("Add a short comment so the requester knows why")

    if task.task_type == "TRIAGE" and decision == "ACCEPT":
        finish_task(task, actor, decision, comment)
        start_approvals(db, request, actor, comment)
        return request
    if task.task_type == "TRIAGE" and decision == "RETURN":
        finish_task(task, actor, decision, comment)
        previous = request.status
        request.status = "RETURNED"
        request.updated_at = utcnow()
        add_event(db, request, actor, "RETURNED", previous, "RETURNED", comment)
        return request
    if task.task_type == "APPROVAL" and decision == "APPROVE":
        finish_task(task, actor, decision, comment)
        approval_followup(db, request, task, actor)
        return request
    if decision == "REJECT":
        finish_task(task, actor, decision, comment)
        cancel_open(db, request.id)
        previous = request.status
        request.status = "REJECTED"
        request.closed_at = utcnow()
        request.updated_at = request.closed_at
        add_event(db, request, actor, "REJECTED", previous, "REJECTED", comment, step_label(request.route_snapshot, task))
        add_audit(db, actor, "Request", request.id, "REJECT", request.reference)
        return request
    if task.task_type == "FULFILLMENT" and decision == "COMPLETE":
        finish_task(task, actor, decision, comment)
        close_request(db, request, actor, "CLOSED", comment, "Service desk")
        return request
    if task.task_type == "BOT":
        return finish_bot(db, request, task, actor, "success" if decision == "COMPLETE" else "failed", comment or "Bot run")
    raise WorkflowError("That decision does not fit this task")


def finish_bot(db, request, task, actor, outcome, detail):
    detail = clip(detail, 2000)
    if outcome == "success":
        finish_task(task, actor, "COMPLETE", detail)
        add_integration(
            db,
            request.id,
            "UIPATH",
            "INBOUND",
            "/integrations/uipath/callback",
            200,
            True,
            {"task_id": task.id, "outcome": "success"},
            {"reference": request.reference, "state": "COMPLETED"},
        )
        close_request(db, request, actor, "BOT_COMPLETED", detail, "UiPath")
        return request
    if outcome == "failed":
        if len(detail) < 3:
            raise WorkflowError("Add a short note about the bot failure")
        finish_task(task, actor, "FAIL", detail)
        previous = request.status
        request.status = "EXCEPTION"
        request.updated_at = utcnow()
        add_integration(
            db,
            request.id,
            "UIPATH",
            "INBOUND",
            "/integrations/uipath/callback",
            422,
            False,
            {"task_id": task.id, "outcome": "failed"},
            {"reference": request.reference, "state": "FAILED", "detail": detail},
        )
        add_event(db, request, actor, "BOT_FAILED", previous, "EXCEPTION", detail, "UiPath")
        add_audit(db, actor, "Request", request.id, "BOT_FAILED", detail)
        return request
    raise WorkflowError("Outcome must be success or failed")


def run_bot(db, actor, task_id, outcome, detail):
    task = db.get(Task, task_id)
    if task is None or task.task_type != "BOT":
        raise WorkflowError("Bot task not found", 404)
    request = db.get(Request, task.request_id)
    if request is None:
        raise WorkflowError("Request not found", 404)
    if actor is not None:
        if actor.role not in ("AGENT", "ADMIN"):
            raise WorkflowError("Only the service desk or CoE admin can run a bot", 403)
        if not can_view(actor, request):
            raise WorkflowError("You do not have access to this request", 403)
    if task.status != "OPEN":
        raise WorkflowError("This bot task is already complete")
    return finish_bot(db, request, task, actor, outcome, detail)


def comment(db, request, actor, text):
    text = clip(text, 2000)
    if len(text) < 2:
        raise WorkflowError("Comment is too short")
    add_event(db, request, actor, "COMMENTED", request.status, request.status, text)
    request.updated_at = utcnow()


def cancel(db, request, actor, text):
    allowed = {"DRAFT", "RETURNED", "IN_TRIAGE", "PENDING_APPROVAL"}
    if actor.role == "ADMIN":
        allowed = allowed | {"IN_FULFILLMENT", "EXCEPTION"}
    if request.status not in allowed:
        raise WorkflowError("This request can no longer be cancelled")
    if actor.role != "ADMIN" and actor.id != request.requester_id:
        raise WorkflowError("Only the requester can cancel this request", 403)
    text = clip(text, 2000)
    cancel_open(db, request.id)
    previous = request.status
    request.status = "CANCELLED"
    request.closed_at = utcnow()
    request.updated_at = request.closed_at
    add_event(db, request, actor, "CANCELLED", previous, "CANCELLED", text)
    add_audit(db, actor, "Request", request.id, "CANCEL", request.reference)


def escalate(db, request, actor, text):
    if actor.role not in ("AGENT", "ADMIN"):
        raise WorkflowError("Only the service desk or CoE admin can escalate", 403)
    if request.status not in ("IN_TRIAGE", "PENDING_APPROVAL", "IN_FULFILLMENT", "EXCEPTION"):
        raise WorkflowError("This request is not in a state that can be escalated")
    ladder = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    index = ladder.index(request.priority) if request.priority in ladder else 1
    if index < len(ladder) - 1:
        request.priority = ladder[index + 1]
    now = utcnow()
    if request.sla_due_at and request.sla_due_at < now:
        from datetime import timedelta

        request.sla_due_at = now + timedelta(hours=8)
        detail = "Priority raised and the breached clock was reset by 8 hours"
    else:
        detail = "Priority raised"
    request.updated_at = now
    add_event(db, request, actor, "ESCALATED", request.status, request.status, clip(text, 2000), detail)
    add_audit(db, actor, "Request", request.id, "ESCALATE", detail)


def recover(db, request, actor, mode, text):
    if actor.role not in ("AGENT", "ADMIN"):
        raise WorkflowError("Only the service desk or CoE admin can recover an exception", 403)
    if request.status != "EXCEPTION":
        raise WorkflowError("Only an exception can be recovered this way")
    mode = (mode or "").lower()
    if mode == "retry":
        previous = request.status
        request.status = "IN_FULFILLMENT"
        request.updated_at = utcnow()
        open_task(db, request, "BOT", "RPA", None, 100)
        add_integration(
            db,
            request.id,
            "UIPATH",
            "OUTBOUND",
            "/bots/northline-fulfillment/jobs",
            202,
            True,
            {"reference": request.reference, "retry": True},
            {"state": "QUEUED"},
        )
        add_event(db, request, actor, "RETRIED", previous, request.status, clip(text, 2000), "UiPath")
        return
    if mode == "manual":
        if len(clip(text, 2000)) < 3:
            raise WorkflowError("Add a short note for the manual close")
        close_request(db, request, actor, "MANUAL_CLOSE", clip(text, 2000), "Exception recovered by hand")
        return
    raise WorkflowError("Recovery must retry the bot or close the case by hand")


def validate_rule_payload(payload):
    name = clip(payload.get("name"), 160)
    if len(name) < 4:
        raise WorkflowError("Rule name needs at least 4 characters")
    description = clip(payload.get("description"), 1000)
    try:
        sort_order = int(payload.get("sort_order"))
        sla_hours = int(payload.get("sla_hours"))
    except (TypeError, ValueError) as exc:
        raise WorkflowError("Sort order and SLA hours need to be whole numbers") from exc
    if not 1 <= sla_hours <= 240:
        raise WorkflowError("SLA hours need to be between 1 and 240")
    conditions = payload.get("conditions") or {}
    if not isinstance(conditions, dict):
        raise WorkflowError("Conditions need to be an object")
    allowed = {"category", "priority", "risk", "min_amount", "max_amount"}
    unknown = set(conditions) - allowed
    if unknown:
        raise WorkflowError("Unsupported condition: " + ", ".join(sorted(unknown)))
    cleaned = {}
    if "category" in conditions and conditions["category"]:
        category = str(conditions["category"]).upper()
        if category not in CATEGORIES:
            raise WorkflowError("Condition category is not recognized")
        cleaned["category"] = category
    if "priority" in conditions and conditions["priority"]:
        values = [str(item).upper() for item in conditions["priority"]]
        if any(item not in PRIORITIES for item in values):
            raise WorkflowError("Condition priority is not recognized")
        cleaned["priority"] = values
    if "risk" in conditions and conditions["risk"]:
        values = [str(item).upper() for item in conditions["risk"]]
        if any(item not in RISKS for item in values):
            raise WorkflowError("Condition risk is not recognized")
        cleaned["risk"] = values
    if "min_amount" in conditions and conditions["min_amount"] not in (None, ""):
        cleaned["min_amount"] = as_amount(conditions["min_amount"])
    if "max_amount" in conditions and conditions["max_amount"] not in (None, ""):
        cleaned["max_amount"] = as_amount(conditions["max_amount"])
    if "min_amount" in cleaned and "max_amount" in cleaned and cleaned["min_amount"] > cleaned["max_amount"]:
        raise WorkflowError("Minimum amount cannot exceed the maximum")
    route = payload.get("route") or {}
    mode = route.get("mode")
    if mode not in ("sequential", "parallel"):
        raise WorkflowError("Route mode must be sequential or parallel")
    steps = route.get("steps") or []
    if not isinstance(steps, list) or not 1 <= len(steps) <= 3:
        raise WorkflowError("A route needs 1 to 3 approval steps")
    if mode == "parallel" and len(steps) < 2:
        raise WorkflowError("A parallel route needs two steps")
    clean_steps = []
    for step in steps:
        role = str(step.get("role") or "").upper()
        label = clip(step.get("label"), 80)
        if role not in STEP_ROLES:
            raise WorkflowError("Approval steps must use manager, finance, or security")
        if len(label) < 3:
            raise WorkflowError("Each approval step needs a label")
        clean_steps.append({"role": role, "label": label})
    fulfillment = route.get("fulfillment")
    if fulfillment not in ("agent", "bot"):
        raise WorkflowError("Fulfillment must be the service desk or a bot")
    active = bool(payload.get("active", True))
    return {
        "name": name,
        "description": description,
        "sort_order": sort_order,
        "sla_hours": sla_hours,
        "conditions": cleaned,
        "route": {"mode": mode, "steps": clean_steps, "fulfillment": fulfillment},
        "active": active,
    }


def save_rule(db, actor, payload, rule=None):
    if actor.role != "ADMIN":
        raise WorkflowError("Only the CoE admin can change decision rules", 403)
    cleaned = validate_rule_payload(payload)
    existing = db.query(DecisionRule).filter(DecisionRule.name == cleaned["name"]).first()
    if existing is not None and (rule is None or existing.id != rule.id):
        raise WorkflowError("A rule with that name already exists")
    if rule is None:
        rule = DecisionRule()
        db.add(rule)
        action = "CREATE_RULE"
    else:
        action = "UPDATE_RULE"
    rule.name = cleaned["name"]
    rule.description = cleaned["description"]
    rule.sort_order = cleaned["sort_order"]
    rule.sla_hours = cleaned["sla_hours"]
    rule.conditions = cleaned["conditions"]
    rule.route = cleaned["route"]
    rule.active = cleaned["active"]
    db.flush()
    add_audit(db, actor, "DecisionRule", rule.id, action, rule.name)
    return rule
