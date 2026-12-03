# Automatic S3 deletion audit

Copy this update into the root of the existing repo, preserving the hidden
workflow directory. Run **01 - Provision AWS demo** on main, then run
**02 - Deploy AI dashboard**. The existing stack receives a dedicated
CloudTrail trail, private archive bucket, CloudWatch log group, and delivery role.

The selector records object deletion events for demo-bucket-oct-10. To audit a
different existing bucket, set the optional GitHub Actions repository variable
AUDIT_BUCKET_NAME before Workflow 01. Workflow 02 reads the audit log group and
Region from the stack. If old AUDIT_LOG_GROUP or AUDIT_LOG_REGION repository
variables exist, remove them to use the new stack outputs.

After both workflows succeed, upload and delete a disposable test object in the
audited bucket. Wait for CloudTrail delivery, list and select the bucket in the
dashboard, then ask **Recently deleted objects**. The app searches the past seven
days for captured events. This feature starts recording once the trail is live.

The template logs only matching object deletion events. CloudTrail data events,
CloudWatch Logs, and archive storage can incur charges. The demo sets 14-day
retention for the audit log group and archive objects. For teardown, stop audit
activity and empty the CloudFormation output **AuditArchiveBucket** and the
deployment **ArtifactBucket** before deleting the demo stack.
