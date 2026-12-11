# Runbook: Kubernetes pod OOMKilled

Owner: the service's owning team, supported by the Platform team
Escalation: platform-oncall@example.com

## Symptoms
- Pod status shows OOMKilled and the restart count keeps rising
- Alert: pod restarts above 5 in 10 minutes

## Checks
1. Confirm the reason: `kubectl describe pod POD -n NAMESPACE` and look for "Reason: OOMKilled" under Last State.
2. Compare memory usage with the memory limit on the dashboard.
3. Check for a deployment in the last 60 minutes. A new version with a memory leak is the most common cause.

## Fix
- If a recent deployment caused it, roll back.
- Otherwise, raise the memory limit by 25% as a temporary fix and open a ticket for the owning team to find the leak.
- Do not remove the memory limit. A pod with no limit can take memory from other pods on the same node.