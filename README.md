# 6F AWS AI Support demo

Two GitHub Actions workflows deploy the entire demo in **us-east-1**.

| Resource | Configuration |
|---|---|
| Web A and Web B | Two Amazon Linux 2023 `t3.micro` instances, Apache (`httpd`) |
| Application Load Balancer | HTTP port 80, instance targets split across two Availability Zones |
| Dashboard | Amazon Linux 2023 `t3.medium`, 30 GiB encrypted gp3, Docker + Ollama |
| Access | HTTP port 8501 for the dashboard and port 80 for the ALB, both restricted to the public IPv4 `/32` set by the bootstrap script |

No SSH key or inbound SSH rule is used. CloudFormation creates the EC2 instance profiles and an SSM command document. The agent instance role has `AdministratorAccess` for this dedicated demo account. Keep the repository private or protect its `main` branch and use a unique dashboard password for this HTTP demo.

## One-time terminal bootstrap

Push all files, including `.github/workflows`, to `main` in your private GitHub repo.
From the local checkout, use Python 3, AWS CLI v2, and GitHub CLI. Sign in to GitHub
with `gh auth login` and use an existing AWS CLI session in your dedicated demo
account. If you use AWS SSO, sign in with `aws sso login --profile YOUR_PROFILE`
and select that profile with `AWS_PROFILE` before running the script. The AWS
session must have IAM permissions to create the OIDC provider and deployment role.

```bash
python scripts/bootstrap.py --repo YOUR_GITHUB_OWNER/ai-agent-support-aws-services --demo-ip YOUR_PUBLIC_IPV4
```

The script prompts for a separate dashboard password and stores it as a GitHub
Actions secret. It creates or reuses the GitHub OIDC provider, sets up a
repository-scoped deployment role that trusts only `main`, and creates the
GitHub Actions variables. The role receives `AdministratorAccess` for this
dedicated demo account. Protect the repo's `main` branch accordingly.

The deployment workflow generates `.env` on the agent instance. It derives
the web instance IDs and target group ARN from CloudFormation outputs.

[GitHub OIDC configuration for AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)

## Run the demo

1. Go to **Actions → 01 - Provision AWS demo → Run workflow** on `main`. Wait for the workflow to succeed and verify its summary contains the two web instance IDs, agent instance ID, ALB DNS, and target group ARN.
2. Go to **Actions → 02 - Deploy AI dashboard → Run workflow** on `main`. It reads the CloudFormation stack outputs, uploads the code to a private artifact bucket, installs Docker through SSM, pulls the Ollama model, writes `.env`, and starts the dashboard.
3. Open the dashboard URL printed in the second workflow summary and sign in as **`6fadmin`** using the Actions secret value. The ALB DNS link serves the Apache pages separately.

| Prompt | Expected action |
|---|---|
| `Check us-east-1 web service status` | Show both EC2 states, Apache status, and ALB target health. |
| `Stop httpd on web2` / `Start httpd on web2` | Review the named host and action, then approve. |
| `Stop EC2 instance web2` / `Start EC2 instance web2` | Review the named instance and action, then approve. An EC2 transition can take time. Leave web1 running during the demo. |
| `List S3 buckets` | List the current account's buckets. |
| `List objects in my-bucket` | Show object keys and allow copying their names. Use a bucket you can access. |
| `List IAM users` | Show users, groups, and policy names. Select a username and click **Show role trust**, or ask `Show IAM roles for user Alice` with the exact username. |

The role view reports roles whose trust policies explicitly name the IAM user's ARN, including any trust conditions. It does not evaluate effective authorization, indirect or account-level trust, or IAM Identity Center assignments. The stack does not provision CloudTrail data events or a CloudWatch audit log group.

## Rollback and cleanup

If deployment fails, review the SSM command ID in the workflow log under **AWS Systems Manager → Run Command → Command history** in us-east-1. Rerun workflow 02 after fixing the error. If the laptop IP changes, set the GitHub variable with `gh variable set DEMO_CIDR --body YOUR_NEW_PUBLIC_IPV4/32` and rerun workflow 01; rerun workflow 02 if the agent instance was replaced.

When finished, empty the stack's artifact S3 bucket and delete **CloudFormation → ai-agent-support-demo**. The demo's EC2 instances, disks, ALB and artifact bucket incur AWS charges while provisioned.
