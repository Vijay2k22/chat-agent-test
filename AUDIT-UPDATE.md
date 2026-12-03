# Automatic S3 deletion audit

Copy this update into the root of the existing repo, preserving the hidden
workflow directory. Run **01 - Provision AWS demo** on main, then run
**02 - Deploy AI dashboard**. The existing stack receives a dedicated
CloudTrail trail, private archive bucket, CloudWatch log group, and delivery role.

The selector records new object deletion API events across current and future
general-purpose S3 buckets in this account. No bucket variable is needed.
Workflow 02 takes the audit log group and Region from the stack. Remove older
AUDIT_LOG_GROUP or AUDIT_LOG_REGION variables to use those outputs.

After both workflows succeed, select a bucket from **List S3 buckets**, then ask
**List objects**. The table includes a readable size and exact bytes for each
listed object. The app displays up to 100 matches per query. For the audit test,
delete a disposable object, wait for delivery, and ask **Recently deleted objects**.
The seven-day search shows only captured events for the selected bucket.

The template logs only matching object deletion events. CloudTrail data events,
CloudWatch Logs, and archive storage can incur charges. The demo sets 14-day
retention for the audit log group and archive objects. For teardown, stop audit
activity and empty the CloudFormation output **AuditArchiveBucket** and the
deployment **ArtifactBucket** before deleting the demo stack.
