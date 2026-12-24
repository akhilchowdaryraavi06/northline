from datetime import timedelta

from app.catalog import ACTIVE_STATUSES, CATEGORIES
from app.clock import utcnow
from app.models import Attachment, Department, IntegrationLog, ProcessEvent, Request, Task, User
from app.workflow import can_complete, explain_conditions

ROLE_LABEL = {
    "REQUESTER": "Requester",
    "AGENT": "Service desk",
    "MANAGER": "Manager",
    "FINANCE_APPROVER": "Finance controller",
    "SECURITY_APPROVER": "Security",
    "ADMIN": "CoE admin",
    "RPA": "UiPath",
}

ACTION_VERB = {
    "CREATED": "opened a draft",
    "SUBMITTED": "submitted the request",
    "UPDATED": "updated the request",
    "TRIAGED": "accepted triage",
    "RETURNED": "returned the request",
    "APPROVED": "approved a step",
    "REJECTED": "rejected the request",
    "FULFILLMENT_STARTED": "sent the request to the service desk",
    "BOT_QUEUED": "queued the UiPath bot",
    "BOT_COMPLETED": "completed bot fulfillment",
    "BOT_FAILED": "reported a bot failure",
    "CLOSED": "closed the request",
    "CANCELLED": "cancelled the request",
    "ESCALATED": "escalated the request",
    "RETRIED": "retried bot fulfillment",
    "MANUAL_CLOSE": "closed the request by hand after an exception",
    "COMMENTED": "commented",
}


def iso(value):
    if value is None:
        return None
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def user_brief(user):
    if user is None:
        return None
    return {"id": user.id, "name": user.name, "role": user.role, "title": user.title, "email": user.email}


def sla_state(request, now=None):
    now = now or utcnow()
    if request.status == "DRAFT" or request.sla_due_at is None:
        return "NONE"
    if request.status == "RETURNED":
        return "PAUSED"
    if request.status in ("CANCELLED", "REJECTED"):
        return "STOPPED"
    if request.status == "CLOSED":
        if request.closed_at and request.closed_at <= request.sla_due_at:
            return "MET"
        return "BREACHED"
    if now > request.sla_due_at:
        return "BREACHED"
    anchor = request.submitted_at or request.created_at
    window = timedelta(hours=1 if request.sla_due_at - anchor <= timedelta(hours=6) else 4)
    if request.sla_due_at - now <= window:
        return "AT_RISK"
    return "ON_TRACK"


def users_by_id(db, ids):
    clean = [item for item in ids if item]
    if not clean:
        return {}
    return {user.id: user for user in db.query(User).filter(User.id.in_(set(clean))).all()}


def task_label(request, task):
    if task.task_type == "TRIAGE":
        return "Service desk triage"
    if task.task_type == "FULFILLMENT":
        return "Service desk fulfillment"
    if task.task_type == "BOT":
        return "UiPath bot"
    steps = (request.route_snapshot or {}).get("steps") or []
    if 0 <= task.step_index < len(steps):
        return steps[task.step_index].get("label") or task.assignee_role
    return ROLE_LABEL.get(task.assignee_role, task.assignee_role)


def serialize_task(request, task, people):
    return {
        "id": task.id,
        "task_type": task.task_type,
        "label": task_label(request, task),
        "assignee_role": task.assignee_role,
        "assignee": user_brief(people.get(task.assignee_id)),
        "status": task.status,
        "decision": task.decision,
        "comment": task.comment,
        "step_index": task.step_index,
        "opened_at": iso(task.opened_at),
        "due_at": iso(task.due_at),
        "completed_at": iso(task.completed_at),
        "completed_by": user_brief(people.get(task.completed_by_id)),
    }


def event_summary(event, actor_name):
    who = actor_name or "Northline"
    if event.action == "APPROVED" and event.detail:
        return f"{who} approved {event.detail}"
    if event.action == "SUBMITTED" and event.detail:
        return f"{who} submitted the request on {event.detail}"
    verb = ACTION_VERB.get(event.action, event.action.lower().replace("_", " "))
    return f"{who} {verb}"


def build_rail(request, tasks):
    stages = [
        ("SUBMITTED", "Submitted"),
        ("TRIAGE", "Triage"),
        ("APPROVAL", "Approval"),
        ("FULFILLMENT", "Fulfillment"),
        ("CLOSED", "Closed"),
    ]
    if request.status == "DRAFT":
        return [{"key": key, "label": label, "state": "upcoming"} for key, label in stages]
    if request.status == "CANCELLED":
        rail = []
        for key, label in stages:
            state = "done" if key == "SUBMITTED" and request.submitted_at else "skipped"
            if key == "SUBMITTED" and not request.submitted_at:
                state = "skipped"
            rail.append({"key": key, "label": label, "state": state})
        return rail
    if request.status == "REJECTED":
        failed = "APPROVAL"
        for task in tasks:
            if task.decision == "REJECT":
                failed = "FULFILLMENT" if task.task_type in ("FULFILLMENT", "BOT") else task.task_type
                if failed == "TRIAGE":
                    failed = "TRIAGE"
                if task.task_type == "APPROVAL":
                    failed = "APPROVAL"
        order = [key for key, _ in stages]
        index = order.index(failed) if failed in order else 2
        rail = []
        for position, (key, label) in enumerate(stages):
            if position < index:
                state = "done"
            elif position == index:
                state = "failed"
            else:
                state = "skipped"
            rail.append({"key": key, "label": label, "state": state})
        return rail
    if request.status == "RETURNED":
        return [
            {"key": "SUBMITTED", "label": "Submitted", "state": "current"},
            {"key": "TRIAGE", "label": "Triage", "state": "done"},
            {"key": "APPROVAL", "label": "Approval", "state": "upcoming"},
            {"key": "FULFILLMENT", "label": "Fulfillment", "state": "upcoming"},
            {"key": "CLOSED", "label": "Closed", "state": "upcoming"},
        ]
    current = {
        "IN_TRIAGE": "TRIAGE",
        "PENDING_APPROVAL": "APPROVAL",
        "IN_FULFILLMENT": "FULFILLMENT",
        "EXCEPTION": "FULFILLMENT",
        "CLOSED": "CLOSED",
    }.get(request.status, "SUBMITTED")
    current_index = [key for key, _ in stages].index(current)
    rail = []
    for position, (key, label) in enumerate(stages):
        if request.status == "CLOSED" or position < current_index:
            state = "done"
        elif position == current_index:
            state = "current"
        else:
            state = "upcoming"
        rail.append({"key": key, "label": label, "state": state})
    return rail


def waiting_on(tasks, people):
    labels = []
    for task in tasks:
        if task.status != "OPEN":
            continue
        if task.assignee_id and task.assignee_id in people:
            labels.append(people[task.assignee_id].name)
        else:
            labels.append(ROLE_LABEL.get(task.assignee_role, task.assignee_role))
    if not labels:
        return None
    return "Waiting on " + " and ".join(labels)


def request_core(request, requester, department, tasks=None, people=None):
    payload = {
        "id": request.id,
        "reference": request.reference,
        "title": request.title,
        "description": request.description,
        "category": request.category,
        "priority": request.priority,
        "amount": request.amount,
        "risk_level": request.risk_level,
        "external_ref": request.external_ref,
        "status": request.status,
        "sla_state": sla_state(request),
        "sla_due_at": iso(request.sla_due_at),
        "submitted_at": iso(request.submitted_at),
        "closed_at": iso(request.closed_at),
        "created_at": iso(request.created_at),
        "updated_at": iso(request.updated_at),
        "matched_rule_id": request.matched_rule_id,
        "matched_rule_name": request.matched_rule_name,
        "route": request.route_snapshot,
        "integration_warning": request.integration_warning,
        "requester": user_brief(requester),
        "department": None
        if department is None
        else {
            "id": department.id,
            "name": department.name,
            "cost_center": department.cost_center,
        },
    }
    if tasks is not None:
        payload["waiting_on"] = waiting_on(tasks, people or {})
    return payload


def build_dossier(db, request, viewer):
    tasks = (
        db.query(Task)
        .filter(Task.request_id == request.id)
        .order_by(Task.opened_at.asc(), Task.id.asc())
        .all()
    )
    events = (
        db.query(ProcessEvent)
        .filter(ProcessEvent.request_id == request.id)
        .order_by(ProcessEvent.created_at.asc(), ProcessEvent.id.asc())
        .all()
    )
    attachments = (
        db.query(Attachment)
        .filter(Attachment.request_id == request.id)
        .order_by(Attachment.created_at.asc())
        .all()
    )
    integrations = (
        db.query(IntegrationLog)
        .filter(IntegrationLog.request_id == request.id)
        .order_by(IntegrationLog.created_at.desc(), IntegrationLog.id.desc())
        .all()
    )
    ids = [request.requester_id]
    for task in tasks:
        ids.extend([task.assignee_id, task.completed_by_id])
    for event in events:
        ids.append(event.actor_id)
    for attachment in attachments:
        ids.append(attachment.uploaded_by_id)
    people = users_by_id(db, ids)
    department = db.get(Department, request.department_id)
    return {
        "request": request_core(request, people.get(request.requester_id), department, tasks, people),
        "tasks": [serialize_task(request, task, people) for task in tasks],
        "events": [
            {
                "id": event.id,
                "action": event.action,
                "summary": event_summary(event, people[event.actor_id].name if event.actor_id in people else None),
                "comment": event.comment,
                "detail": event.detail,
                "from_status": event.from_status,
                "to_status": event.to_status,
                "created_at": iso(event.created_at),
                "actor": user_brief(people.get(event.actor_id)),
            }
            for event in events
        ],
        "attachments": [
            {
                "id": item.id,
                "filename": item.filename,
                "size": item.size,
                "content_type": item.content_type,
                "created_at": iso(item.created_at),
                "uploaded_by": user_brief(people.get(item.uploaded_by_id)),
            }
            for item in attachments
        ],
        "integrations": [
            {
                "id": item.id,
                "system": item.system,
                "direction": item.direction,
                "endpoint": item.endpoint,
                "status_code": item.status_code,
                "success": item.success,
                "request_body": item.request_body,
                "response_body": item.response_body,
                "created_at": iso(item.created_at),
            }
            for item in integrations
        ],
        "rail": build_rail(request, tasks),
        "actions": {
            "can_comment": True,
            "can_edit": request.status in ("DRAFT", "RETURNED") and (viewer.role == "ADMIN" or viewer.id == request.requester_id),
            "can_submit": request.status in ("DRAFT", "RETURNED") and (viewer.role == "ADMIN" or viewer.id == request.requester_id),
            "can_cancel": (
                request.status in ("DRAFT", "RETURNED", "IN_TRIAGE", "PENDING_APPROVAL")
                and (viewer.role == "ADMIN" or viewer.id == request.requester_id)
            )
            or (viewer.role == "ADMIN" and request.status in ("IN_FULFILLMENT", "EXCEPTION")),
            "can_escalate": viewer.role in ("AGENT", "ADMIN")
            and request.status in ("IN_TRIAGE", "PENDING_APPROVAL", "IN_FULFILLMENT", "EXCEPTION"),
            "can_recover": viewer.role in ("AGENT", "ADMIN") and request.status == "EXCEPTION",
            "my_tasks": [
                serialize_task(request, task, people) for task in tasks if can_complete(viewer, task, request)
            ],
        },
        "rule_explanation": explain_conditions_for_request(db, request),
    }


def explain_conditions_for_request(db, request):
    if not request.matched_rule_id:
        return explain_conditions(None) if request.status != "DRAFT" else ""
    from app.models import DecisionRule

    rule = db.get(DecisionRule, request.matched_rule_id)
    return explain_conditions(rule)


def list_requests(db, viewer, status=None, category=None, q=None):
    query = db.query(Request)
    if viewer.role == "REQUESTER":
        query = query.filter(Request.requester_id == viewer.id)
    if status:
        query = query.filter(Request.status == status.upper())
    if category:
        query = query.filter(Request.category == category.upper())
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.filter(
            (Request.title.ilike(like))
            | (Request.reference.ilike(like))
            | (Request.external_ref.ilike(like))
            | (Request.description.ilike(like))
        )
    items = query.order_by(Request.updated_at.desc(), Request.id.desc()).limit(200).all()
    people = users_by_id(db, [item.requester_id for item in items])
    dept_ids = {item.department_id for item in items}
    departments = {}
    if dept_ids:
        departments = {item.id: item for item in db.query(Department).filter(Department.id.in_(dept_ids)).all()}
    return [
        request_core(item, people.get(item.requester_id), departments.get(item.department_id))
        for item in items
    ]


def build_dashboard(db, viewer):
    query = db.query(Request)
    if viewer.role == "REQUESTER":
        query = query.filter(Request.requester_id == viewer.id)
    items = query.order_by(Request.updated_at.desc()).all()
    now = utcnow()
    by_status = {}
    by_category = {category: 0 for category in CATEGORIES}
    open_count = breached = at_risk = draft_count = 0
    cycle_hours = []
    met = closed = 0
    oldest = None
    for item in items:
        by_status[item.status] = by_status.get(item.status, 0) + 1
        if item.category in by_category:
            by_category[item.category] += 1
        state = sla_state(item, now)
        if item.status == "DRAFT":
            draft_count += 1
        if item.status in ACTIVE_STATUSES:
            open_count += 1
            if state == "BREACHED":
                breached += 1
                over = (now - item.sla_due_at).total_seconds() / 3600
                if oldest is None or over > oldest["hours_over"]:
                    oldest = {
                        "id": item.id,
                        "reference": item.reference,
                        "title": item.title,
                        "hours_over": round(over, 1),
                    }
            elif state == "AT_RISK":
                at_risk += 1
        if item.status == "CLOSED" and item.submitted_at and item.closed_at:
            closed += 1
            cycle_hours.append((item.closed_at - item.submitted_at).total_seconds() / 3600)
            if state == "MET":
                met += 1
    today = now.date()
    opened = {}
    finished = {}
    for item in items:
        if item.submitted_at:
            opened[item.submitted_at.date()] = opened.get(item.submitted_at.date(), 0) + 1
        if item.status == "CLOSED" and item.closed_at:
            finished[item.closed_at.date()] = finished.get(item.closed_at.date(), 0) + 1
    series = []
    for offset in range(13, -1, -1):
        day = today - timedelta(days=offset)
        series.append({"date": day.isoformat(), "opened": opened.get(day, 0), "closed": finished.get(day, 0)})
    my_tasks = queue_for(db, viewer)
    people = users_by_id(db, [item.requester_id for item in items[:6]])
    dept_ids = {item.department_id for item in items[:6]}
    departments = {}
    if dept_ids:
        departments = {item.id: item for item in db.query(Department).filter(Department.id.in_(dept_ids)).all()}
    return {
        "open_count": open_count,
        "draft_count": draft_count,
        "breached_count": breached,
        "at_risk_count": at_risk,
        "my_task_count": len(my_tasks),
        "on_time_rate": None if closed == 0 else round(100 * met / closed, 1),
        "avg_cycle_hours": None if not cycle_hours else round(sum(cycle_hours) / len(cycle_hours), 1),
        "by_status": by_status,
        "by_category": by_category,
        "series": series,
        "oldest_breach": oldest,
        "recent": [
            request_core(item, people.get(item.requester_id), departments.get(item.department_id)) for item in items[:6]
        ],
        "my_tasks": my_tasks[:5],
    }


def queue_for(db, viewer):
    tasks = db.query(Task).filter(Task.status == "OPEN").order_by(Task.opened_at.asc()).all()
    request_ids = {task.request_id for task in tasks}
    requests = {}
    if request_ids:
        requests = {item.id: item for item in db.query(Request).filter(Request.id.in_(request_ids)).all()}
    people = users_by_id(db, [task.assignee_id for task in tasks] + [item.requester_id for item in requests.values()])
    visible = []
    for task in tasks:
        request = requests.get(task.request_id)
        if request is None or not can_complete(viewer, task, request):
            continue
        payload = serialize_task(request, task, people)
        payload["request"] = {
            "id": request.id,
            "reference": request.reference,
            "title": request.title,
            "category": request.category,
            "priority": request.priority,
            "status": request.status,
            "sla_state": sla_state(request),
            "sla_due_at": iso(request.sla_due_at),
            "requester": user_brief(people.get(request.requester_id)),
        }
        visible.append(payload)
    return visible


def public_user(db, user):
    department = db.get(Department, user.department_id)
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "title": user.title,
        "department": None
        if department is None
        else {"id": department.id, "name": department.name, "cost_center": department.cost_center},
    }


def build_directory(db):
    departments = db.query(Department).order_by(Department.name.asc()).all()
    users = db.query(User).order_by(User.name.asc()).all()
    by_dept = {}
    for user in users:
        by_dept.setdefault(user.department_id, []).append(user)
    people = {user.id: user for user in users}
    payload = []
    for department in departments:
        remaining = round(department.quarterly_budget - department.committed_spend, 2)
        payload.append(
            {
                "id": department.id,
                "name": department.name,
                "cost_center": department.cost_center,
                "quarterly_budget": department.quarterly_budget,
                "committed_spend": department.committed_spend,
                "remaining": remaining,
                "manager": user_brief(people.get(department.manager_user_id)),
                "people": [user_brief(user) for user in by_dept.get(department.id, [])],
            }
        )
    return payload


def serialize_rule(rule):
    return {
        "id": rule.id,
        "name": rule.name,
        "description": rule.description,
        "sort_order": rule.sort_order,
        "active": rule.active,
        "sla_hours": rule.sla_hours,
        "conditions": rule.conditions,
        "route": rule.route,
        "explanation": explain_conditions(rule),
    }
