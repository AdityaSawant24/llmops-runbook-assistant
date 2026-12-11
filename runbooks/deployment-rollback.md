# Runbook: roll back a failed deployment

Owner: Platform team
Escalation: platform-oncall@example.com

## When to roll back
Roll back first and investigate later when an alert starts within 60 minutes of a deployment to the same service.

## Steps
1. Find the previous version: `opsctl deployments list SERVICE --last 5`
2. Roll back: `opsctl rollback SERVICE --to PREVIOUS_VERSION`
3. Watch the error rate and latency for 15 minutes.
4. Post in the #incidents channel with the service, both versions and the reason.

## Rules
- opsctl cannot roll back database migrations. If the release included a migration, escalate to the Database team before rolling back.
- Do not roll back during the payments freeze window (the last 3 days of each month) without approval from the Payments Platform lead.