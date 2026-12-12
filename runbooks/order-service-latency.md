# Runbook: order-service high latency

Owner: Orders team
Escalation: orders-oncall@example.com
Service tier: 2

## Symptoms
- Alert: p95 latency above 1500 ms for 10 minutes
- Normal p95 latency is under 400 ms

## Checks
1. Check database query time on the order-service dashboard. Slow queries cause most latency incidents.
2. Check whether the nightly reporting export is running. It starts at 02:00 UTC and loads the shared orders database.
3. Check CPU on the order-service pods. Above 80% means it needs to scale out.

## Fix
- Scale order-service to 6 replicas: `opsctl scale order-service --replicas 6`
- If the reporting export is the cause, pause it with `opsctl job pause reporting-export` and tell the Data Engineering team.