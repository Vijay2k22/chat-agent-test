import json
import os
import shlex
import subprocess
import tempfile
import time
from pathlib import Path


def aws(*args):
    result = subprocess.run(['aws', *args, '--output', 'json'],
                            capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout) if result.stdout.strip() else None


def main():
    password = os.environ.pop('DASHBOARD_PASSWORD', '')
    if len(password) < 12 or any(char in password for char in '\r\n\x00'):
        raise ValueError('Set DASHBOARD_PASSWORD to at least 12 characters on one line.')
    stack = os.environ['STACK']
    stack_info = aws('cloudformation', 'describe-stacks', '--stack-name', stack)['Stacks'][0]
    values = {item['OutputKey']: item['OutputValue'] for item in stack_info['Outputs']}
    instance = values['AgentId']
    for _ in range(60):
        info = aws('ssm', 'describe-instance-information',
                   '--filters', f'Key=InstanceIds,Values={instance}')['InstanceInformationList']
        if info and info[0]['PingStatus'] == 'Online':
            break
        time.sleep(5)
    else:
        raise RuntimeError(f'SSM did not report {instance} Online.')

    run_id = os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT']
    parameter = f'/{stack}/deploy/{run_id}/password'
    bundle = f"s3://{values['ArtifactBucket']}/deploy/{run_id}.tar.gz"
    with tempfile.TemporaryDirectory() as scratch:
        archive = str(Path(scratch) / 'app.tar.gz')
        subprocess.run(['tar', '-czf', archive, 'Dockerfile', 'requirements.txt',
                        'app.py', 'aws_services.py', '.dockerignore', 'scripts/install-agent.sh'],
                       check=True)
        aws('s3', 'cp', archive, bundle, '--only-show-errors')
        secret_input = Path(scratch) / 'secret.json'
        secret_input.write_text(json.dumps({'Name': parameter, 'Type': 'SecureString',
                                            'Value': password, 'Overwrite': True}))
        secret_input.chmod(0o600)
        aws('ssm', 'put-parameter', '--cli-input-json', f'file://{secret_input}')
    try:
        args = [values['Web1Id'], values['Web2Id'], values['TargetGroupArn'],
                values['ServiceDocument'], parameter,
                os.environ.get('AUDIT_LOG_REGION') or values.get('AuditLogRegion', 'us-east-1'),
                os.environ.get('AUDIT_LOG_GROUP') or values.get('AuditLogGroup', '')]
        commands = [
            'set -eu',
            'command -v aws >/dev/null || dnf install -y awscli-2',
            'work=$(mktemp -d)',
            "trap 'rm -rf -- \"$work\"' EXIT",
            f'aws s3 cp {shlex.quote(bundle)} "$work/app.tar.gz" --only-show-errors',
            'cd "$work"',
            'tar -xzf app.tar.gz',
            shlex.join(['bash', 'scripts/install-agent.sh', *args]),
        ]
        command = aws('ssm', 'send-command', '--instance-ids', instance,
                      '--document-name', 'AWS-RunShellScript', '--timeout-seconds', '1200',
                      '--parameters', json.dumps({'commands': commands,
                                                  'executionTimeout': ['1200']}))
        command_id = command['Command']['CommandId']
        print(f'SSM command: {command_id}', flush=True)
        for _ in range(240):
            try:
                invocation = aws('ssm', 'get-command-invocation', '--instance-id', instance,
                                 '--command-id', command_id)
            except RuntimeError as error:
                if 'InvocationDoesNotExist' not in str(error):
                    raise
            else:
                status = invocation['Status']
                if status == 'Success':
                    break
                if status not in {'Pending', 'InProgress', 'Delayed', 'Cancelling'}:
                    raise RuntimeError(f'SSM {status}. {invocation.get("StandardErrorContent", "")}')
            time.sleep(5)
        else:
            raise RuntimeError(f'Timed out waiting for SSM command {command_id}.')
        live = aws('ec2', 'describe-instances', '--instance-ids', instance)
        public_ip = live['Reservations'][0]['Instances'][0]['PublicIpAddress']
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
            summary.write(f'### Dashboard\n\nhttp://{public_ip}:8501\n\nLogin: `6fadmin`\n')
    finally:
        aws('ssm', 'delete-parameter', '--name', parameter)


if __name__ == '__main__':
    main()
