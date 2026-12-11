# Runbook: TLS certificate expiring

Owner: Security Engineering
Escalation: security-oncall@example.com

## Thresholds
- WARN at 30 days left, CRIT at 7 days left

## Checks
1. Confirm the expiry date: `openssl s_client -connect HOST:443 -servername HOST | openssl x509 -noout -enddate`
2. Check whether the certificate is managed by cert-manager in Kubernetes or was uploaded by hand.

## Fix
- cert-manager renews certificates automatically 30 days before expiry. If one has not renewed, check the cert-manager logs for ACME errors and delete the failed CertificateRequest so it retries.
- For hand-uploaded certificates, request a new one from Security Engineering at least 14 days before expiry. Renewal takes up to 3 business days.

## When to escalate
At CRIT (7 days or fewer), page the Security Engineering on-call.