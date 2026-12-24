# Northline

Northline is a runnable enterprise workflow platform for service, finance, and access requests. It is built around the same operating pattern used in Appian delivery: one record per case, a process with human tasks, decision rules that pick the route, integrations that leave a log, and an SLA clock that stays visible until the case closes.

This is a portfolio system. It runs locally. It is not an Appian deployment.

## What it does

- Requesters file one record. Category changes the form, the way a SAIL interface shows different fields.
- The service desk triages every submitted case, or returns it with a reason.
- Decision rules choose sequential or parallel approval, the SLA, and whether UiPath or the service desk fulfills the work.
- Finance requests at or above $5,000 need the department manager and the controller together.
- High-risk access is reviewed by security, then the department manager, then the bot.
- A budget check that fails is stored on the record as an exception flag. The case can still move.
- A bot failure opens an exception. The desk can retry the bot or close the case by hand.
- The command center shows open work, breaches, on-time close rate, and cycle time.

## Run it

Python 3.11 or newer is enough. From this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

Or run `.\run.ps1`.

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

API docs are at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

To reset the sample data, stop the server and delete `data/northline.db`.

## Sample people

Every persona uses the password `Northline#2026`. The sign-in page can enter as any of them in one click.

| Person | Role | What to look at |
| --- | --- | --- |
| Maya Chen | Finance requester | File a finance request and watch the route preview |
| Jordan Hale | IT requester | Access and technology requests |
| Nina Patel | HR requester | Employee data changes |
| Luis Ortega | Service desk | Triage, fulfillment, escalation, bot runs |
| Priya Shah | Finance manager | Dual-control approvals |
| Elena Voss | IT manager | Access and technology approvals |
| Grace Okonkwo | HR manager | HR approvals |
| Owen Blake | Finance controller | Second approval on high-value finance |
| Hannah Kim | Security | First step on high-risk access |
| Samir Adeyemi | CoE admin | Rules, audit, and the full queue |

## Five-minute walkthrough

1. Sign in as Maya Chen.
2. Open **New request**. Choose Finance, amount `8200`, and a PO reference. The preview should name **High-value finance dual control**.
3. Submit. The record opens in triage, with the HRMS and budget calls on the case.
4. Sign out and enter as Luis Ortega. Open the new case and accept triage.
5. Enter as Priya Shah and approve. The case stays pending because Owen Blake still has the controller task.
6. Enter as Owen Blake and approve. Fulfillment moves to Luis.
7. Enter as Luis and complete fulfillment. The case closes and Finance committed spend increases.
8. Open **Decision rules**, simulate a high-risk access request, and confirm security runs before the manager.
9. Enter as Samir Adeyemi and open **Audit** to see the sign-ins, submissions, and closes.

There is already live work in the tenant: a breached VPN case, a dual-control case waiting on both approvers, a security review, a queued bot, and a bot exception.

## How this maps to Appian work

| Northline | Appian equivalent |
| --- | --- |
| Request dossier | Record type and record view |
| Process rail and tasks | Process model and user-input tasks |
| Decision rules | Decision objects and expression rules |
| Dynamic request form | SAIL interface |
| HRMS, budget, and UiPath calls | Connected systems and integrations |
| Bot callback | Web API consumed by RPA |
| Timeline and audit | Process history |
| SLA states | Timer events and SLA tracking |
| Role queues | Groups and task assignment |

## Tests

```powershell
.\.venv\Scripts\python -m pytest
```

The suite covers dual control, sequential security review, reject cancelling a sibling task, budget exceptions, return and resubmit, rule publishing, attachments, and bot recovery.

## Docker

```powershell
docker compose up --build
```

The container listens on port 8000 and keeps the database in a volume.

## Stack

Python, FastAPI, SQLAlchemy, SQLite, and a static JavaScript interface. Indexes are on request status, category, requester, SLA due date, task status, and integration success so the queues and the command center stay queryable as the history grows.
