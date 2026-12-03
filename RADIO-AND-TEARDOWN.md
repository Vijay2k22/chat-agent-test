# Radio selector and demo teardown

Copy the package files into your existing repo, keeping the paths.

To update the dashboard, run **02 - Deploy AI dashboard**. Choose a radio
option under **Supporting Services** before entering a prompt:

- EC2: `EC2 list`, select a web instance, then `shutdown` or `start`.
- Apache / Nginx: select the web instance, then `stop` or `start`.
- S3: `list buckets`, select a bucket, then `list objects`.
- S3 - Delete Status: select a bucket, then `recently deleted objects`.
- IAM User Status: `list IAM users`, then select a user to view role trust.

Switching service clears a pending approval. Object sizes and exact byte
counts remain in the table. The Copy object names panel has been removed.

To **permanently delete the demo**, go to **Actions → 03 - Delete AWS demo →
Run workflow** on main. Type `ai-agent-support-demo` to confirm. The workflow
stops its CloudTrail, empties the stack's artifact and audit archive buckets,
then deletes the stack in us-east-1. This deletes the two web EC2s, agent EC2,
ALB, and the audit history that the stack created. It targets only the demo
stack. It leaves pre-existing data buckets and the GitHub OIDC provider and
deployment role in place. If CloudFormation reports DELETE_FAILED, check the
stack's Events tab before retrying.
