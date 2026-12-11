# Runbook: disk almost full on a Linux host

Owner: Infrastructure team
Escalation: infra-oncall@example.com

## Thresholds
- WARN at 80% used, CRIT at 90% used

## Checks
1. Find the largest folders: `du -xh / --max-depth=2 | sort -h | tail -20`
2. Check whether old application logs in /var/log/app are the cause. They are the most common cause.

## Fix
- Delete application logs older than 7 days: `find /var/log/app -name "*.log" -mtime +7 -delete`
- Never delete files in /var/lib/postgresql. Escalate to the Database team instead.
- If usage is still above 90% after cleanup, extend the volume by 20 GB in the cloud console and raise a change ticket.

## Prevention
Log rotation must keep 7 days of compressed logs.