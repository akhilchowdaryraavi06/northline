DEMO_PASSWORD = "Northline#2026"

CATEGORIES = ("ACCESS", "FINANCE", "HR", "IT")
PRIORITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
RISKS = ("LOW", "MEDIUM", "HIGH")
ROLES = (
    "REQUESTER",
    "AGENT",
    "MANAGER",
    "FINANCE_APPROVER",
    "SECURITY_APPROVER",
    "ADMIN",
)
STEP_ROLES = ("MANAGER", "FINANCE_APPROVER", "SECURITY_APPROVER")
ACTIVE_STATUSES = (
    "RETURNED",
    "IN_TRIAGE",
    "PENDING_APPROVAL",
    "IN_FULFILLMENT",
    "EXCEPTION",
)
TERMINAL_STATUSES = ("CLOSED", "REJECTED", "CANCELLED")

FALLBACK_SLA_HOURS = 24
FALLBACK_ROUTE = {
    "mode": "sequential",
    "steps": [{"role": "MANAGER", "label": "Department manager"}],
    "fulfillment": "agent",
}

DEFAULT_RULES = [
    {
        "name": "Critical finance dual control",
        "sort_order": 10,
        "sla_hours": 8,
        "description": "Critical finance requests at or above $5,000 keep dual control, on a shorter clock.",
        "conditions": {"category": "FINANCE", "priority": ["CRITICAL"], "min_amount": 5000},
        "route": {
            "mode": "parallel",
            "steps": [
                {"role": "MANAGER", "label": "Department manager"},
                {"role": "FINANCE_APPROVER", "label": "Finance controller"},
            ],
            "fulfillment": "agent",
        },
    },
    {
        "name": "Critical fast path",
        "sort_order": 20,
        "sla_hours": 4,
        "description": "Other critical requests go to the department manager after triage and stay on a 4 hour clock.",
        "conditions": {"priority": ["CRITICAL"]},
        "route": {
            "mode": "sequential",
            "steps": [{"role": "MANAGER", "label": "Department manager"}],
            "fulfillment": "agent",
        },
    },
    {
        "name": "High-value finance dual control",
        "sort_order": 30,
        "sla_hours": 48,
        "description": "Finance requests at or above $5,000 need the department manager and the controller, together.",
        "conditions": {"category": "FINANCE", "min_amount": 5000},
        "route": {
            "mode": "parallel",
            "steps": [
                {"role": "MANAGER", "label": "Department manager"},
                {"role": "FINANCE_APPROVER", "label": "Finance controller"},
            ],
            "fulfillment": "agent",
        },
    },
    {
        "name": "Standard finance with bot validation",
        "sort_order": 40,
        "sla_hours": 24,
        "description": "Smaller finance requests need one manager, then the bot checks coding before close.",
        "conditions": {"category": "FINANCE"},
        "route": {
            "mode": "sequential",
            "steps": [{"role": "MANAGER", "label": "Department manager"}],
            "fulfillment": "bot",
        },
    },
    {
        "name": "High-risk access review",
        "sort_order": 50,
        "sla_hours": 16,
        "description": "High-risk access is reviewed by security first, then the department manager. The bot provisions it.",
        "conditions": {"category": "ACCESS", "risk": ["HIGH"]},
        "route": {
            "mode": "sequential",
            "steps": [
                {"role": "SECURITY_APPROVER", "label": "Security review"},
                {"role": "MANAGER", "label": "Department manager"},
            ],
            "fulfillment": "bot",
        },
    },
    {
        "name": "Standard access provisioning",
        "sort_order": 60,
        "sla_hours": 24,
        "description": "Ordinary access requests need the department manager, then the bot provisions the account.",
        "conditions": {"category": "ACCESS"},
        "route": {
            "mode": "sequential",
            "steps": [{"role": "MANAGER", "label": "Department manager"}],
            "fulfillment": "bot",
        },
    },
    {
        "name": "HR data change",
        "sort_order": 70,
        "sla_hours": 48,
        "description": "Employee data changes route to the department manager and close with the service desk.",
        "conditions": {"category": "HR"},
        "route": {
            "mode": "sequential",
            "steps": [{"role": "MANAGER", "label": "Department manager"}],
            "fulfillment": "agent",
        },
    },
    {
        "name": "IT service request",
        "sort_order": 80,
        "sla_hours": 24,
        "description": "Workplace technology requests route to the department manager, then the service desk fulfills them.",
        "conditions": {"category": "IT"},
        "route": {
            "mode": "sequential",
            "steps": [{"role": "MANAGER", "label": "Department manager"}],
            "fulfillment": "agent",
        },
    },
    {
        "name": "Fallback manager review",
        "sort_order": 90,
        "sla_hours": FALLBACK_SLA_HOURS,
        "description": "Anything that matches no earlier rule still gets a manager and a 24 hour clock.",
        "conditions": {},
        "route": FALLBACK_ROUTE,
    },
]
