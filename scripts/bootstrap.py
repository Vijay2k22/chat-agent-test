"""Create repository-scoped AWS OIDC access without using the AWS console."""
import argparse
import getpass
import hashlib
import ipaddress
import json
import re
import subprocess
from pathlib import Path

PROVIDER = 'token.actions.githubusercontent.com'
AUDIENCE = 'sts.amazonaws.com'


def command(args, *, stdin=None, missing_ok=False):
    result = subprocess.run(args, input=stdin, text=True, capture_output=True)
    if result.returncode:
        if missing_ok and 'NoSuchEntity' in result.stderr:
            return None
        raise SystemExit(result.stderr.strip())
    return result.stdout


def aws(*args, missing_ok=False):
    result = command(['aws', *args, '--output', 'json'], missing_ok=missing_ok)
    return json.loads(result) if result and result.strip() else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True, help='GitHub owner/repo')
    parser.add_argument('--demo-ip', required=True, help='Browser public IPv4, with or without /32')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+', args.repo):
        parser.error('--repo must be a GitHub owner/repo')
    try:
        cidr = ipaddress.IPv4Network(args.demo_ip)
    except ValueError as error:
        parser.error(str(error))
    if cidr.prefixlen != 32:
        parser.error('--demo-ip must be one public IPv4 address (/32)')

    repository = command(['gh', 'repo', 'view', args.repo, '--json', 'nameWithOwner'])
    repo = json.loads(repository)['nameWithOwner']
    identity = aws('sts', 'get-caller-identity')
    account = identity['Account']
    if not identity['Arn'].startswith('arn:aws:'):
        raise SystemExit('This demo targets the commercial AWS partition.')
    print(f'Configuring AWS account {account} for {repo} (main branch).')
    password = getpass.getpass('Dashboard password (12+ characters): ')
    if len(password) < 12 or any(char in password for char in '\r\n\x00'):
        raise SystemExit('Use at least 12 characters on one line.')

    provider_arn = f'arn:aws:iam::{account}:oidc-provider/{PROVIDER}'
    provider = aws('iam', 'get-open-id-connect-provider',
                   '--open-id-connect-provider-arn', provider_arn, missing_ok=True)
    if provider is None:
        aws('iam', 'create-open-id-connect-provider', '--url', f'https://{PROVIDER}',
            '--client-id-list', AUDIENCE)
    elif AUDIENCE not in provider['ClientIDList']:
        aws('iam', 'add-client-id-to-open-id-connect-provider',
            '--open-id-connect-provider-arn', provider_arn, '--client-id', AUDIENCE)

    template_path = Path(__file__).resolve().parents[1] / 'infra/github-oidc-trust.json'
    trust = json.loads(template_path.read_text())
    statement = trust['Statement'][0]
    statement['Principal']['Federated'] = provider_arn
    statement['Condition']['StringEquals'][f'{PROVIDER}:sub'] = f'repo:{repo}:ref:refs/heads/main'
    trust_json = json.dumps(trust)
    suffix = hashlib.sha256(repo.lower().encode()).hexdigest()[:12]
    role_name = f'GitHubAiDemoDeploy-{suffix}'
    existing = aws('iam', 'get-role', '--role-name', role_name, missing_ok=True)
    if existing is None:
        role = aws('iam', 'create-role', '--role-name', role_name,
                   '--assume-role-policy-document', trust_json)['Role']
    else:
        role = existing['Role']
        aws('iam', 'update-assume-role-policy', '--role-name', role_name,
            '--policy-document', trust_json)
    aws('iam', 'attach-role-policy', '--role-name', role_name,
        '--policy-arn', 'arn:aws:iam::aws:policy/AdministratorAccess')

    command(['gh', 'variable', 'set', 'AWS_DEPLOY_ROLE_ARN', '--repo', repo,
             '--body', role['Arn']])
    command(['gh', 'variable', 'set', 'DEMO_CIDR', '--repo', repo, '--body', str(cidr)])
    command(['gh', 'secret', 'set', 'DASHBOARD_PASSWORD', '--repo', repo], stdin=password)
    print('Bootstrap complete. Run workflow 01, then workflow 02 on main.')


if __name__ == '__main__':
    main()
