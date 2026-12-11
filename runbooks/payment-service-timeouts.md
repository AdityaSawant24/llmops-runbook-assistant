# Runbook: payment-service timeouts to bank-api

Owner: Payments Platform team
Escalation: payments-oncall@example.com
Service tier: 1

## Symptoms
- Errors like "Timeout calling bank-api after 3000 ms" in payment-service logs
- An error rate above 5% for 5 minutes triggers a P1 alert

## Checks
1. Check for a payment-service deployment in the last 60 minutes. If there was one, roll it back first (see the rollback runbook).
2. Check the bank-api status page. If bank-api reports an outage, do not restart payment-service, because restarts will not help.
3. Check connection pool usage on the payment-service dashboard. Above 90% means the pool is exhausted.

## Fix
- If the pool is exhausted, scale payment-service from 4 to 8 replicas: `opsctl scale payment-service --replicas 8`
- If bank-api is down, switch to the backup payment processor: `opsctl feature enable payments.backup-processor`

## When to escalate
Escalate to the Payments Platform on-call if the error rate stays above 5% for 15 minutes after the fix.