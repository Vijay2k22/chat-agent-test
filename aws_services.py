import fnmatch
import json
import os
import re
import time

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

WEB_REGION = 'us-east-1'
SERVICE_NAMES = {'httpd', 'apache2', 'nginx'}
DOCUMENT = '6F-WebServiceControl'


def web_hosts():
    hosts = {}
    for number in (1, 2):
        instance_id = os.environ[f'WEB{number}_ID']
        service = os.environ[f'WEB{number}_SERVICE']
        if not re.fullmatch(r'i-(?:[0-9a-f]{8}|[0-9a-f]{17})', instance_id):
            raise ValueError(f'Invalid WEB{number}_ID.')
        if service not in SERVICE_NAMES:
            raise ValueError(f'Invalid WEB{number}_SERVICE.')
        hosts[f'web{number}'] = (instance_id, service)
    if hosts['web1'][0] == hosts['web2'][0]:
        raise ValueError('Configure two distinct N. Virginia instances.')
    return hosts


def client(service, region=WEB_REGION):
    return boto3.client(service, region_name=region,
                        config=Config(connect_timeout=5, read_timeout=35))


def pages(api, operation, result_key, **options):
    for page in api.get_paginator(operation).paginate(**options):
        yield from page.get(result_key, [])


def service_command(instance_id, service, action):
    if (instance_id, service) not in web_hosts().values():
        raise ValueError('The instance and service must match a configured web host.')
    if action not in {'status', 'start', 'stop'}:
        raise ValueError('Unsupported web service action.')
    ssm = client('ssm')
    command_id = ssm.send_command(
        InstanceIds=[instance_id], DocumentName=os.environ.get("WEB_SERVICE_DOCUMENT", DOCUMENT), DocumentVersion='1',
        Parameters={'Action': [action], 'Service': [service]},
        TimeoutSeconds=45,
    )['Command']['CommandId']
    deadline = time.monotonic() + 50
    while time.monotonic() < deadline:
        try:
            result = ssm.get_command_invocation(CommandId=command_id, InstanceId=instance_id)
        except ssm.exceptions.InvocationDoesNotExist:
            time.sleep(1)
            continue
        status = result['Status']
        if status == 'Success':
            return result['StandardOutputContent'].strip()
        if status not in {'Pending', 'InProgress', 'Delayed', 'Cancelling'}:
            raise ValueError(f'SSM command {command_id} ended with status {status}.')
        time.sleep(1)
    raise ValueError(f'SSM command {command_id} was submitted. Its result is pending. Check Run Command before retrying.')


def change_instance_state(instance_id, action):
    if instance_id not in {host[0] for host in web_hosts().values()}:
        raise ValueError('Only the two configured web instances can be changed.')
    ec2 = client('ec2')
    if action == 'start':
        result = ec2.start_instances(InstanceIds=[instance_id])['StartingInstances']
    elif action == 'stop':
        result = ec2.stop_instances(InstanceIds=[instance_id])['StoppingInstances']
    else:
        raise ValueError('Unsupported instance action.')
    return result[0]['CurrentState']['Name']


def web_instance_details(target=''):
    hosts = web_hosts()
    selected = {target: hosts[target]} if target else hosts
    reservations = client('ec2').describe_instances(
        InstanceIds=[instance_id for instance_id, _ in selected.values()]
    )['Reservations']
    return {item['InstanceId']: item for reservation in reservations
            for item in reservation['Instances']}


def instance_name(item):
    return next((tag['Value'] for tag in item.get('Tags', []) if tag['Key'] == 'Name'), '')


def ec2_status(target='', inspect_service=True):
    hosts = web_hosts()
    selected = {target: hosts[target]} if target else hosts
    instances = web_instance_details(target)
    health = client('elbv2').describe_target_health(
        TargetGroupArn=os.environ['TARGET_GROUP_ARN']
    )['TargetHealthDescriptions']
    rows = []
    for alias, (instance_id, service) in selected.items():
        item = instances.get(instance_id, {})
        state = item.get('State', {}).get('Name', 'unknown')
        web_state = 'unavailable'
        if state == 'running' and inspect_service:
            try:
                web_state = service_command(instance_id, service, 'status')
            except (ClientError, ValueError) as error:
                web_state = f'Status unavailable ({error})'
        target_states = [f"{item['Target']['Port']}: {item['TargetHealth']['State']}"
                         for item in health if item['Target']['Id'] == instance_id]
        rows.append({'Host': alias, 'Name': instance_name(item), 'Instance': instance_id, 'EC2': state,
                     'Service': service, 'Service state': web_state,
                     'ALB': ', '.join(target_states) or 'unregistered'})
    return rows


def buckets():
    return [{'Bucket': item['Name']} for item in pages(client('s3'), 'list_buckets', 'Buckets')]


def format_object_size(size_bytes):
    if size_bytes < 1024:
        return f'{size_bytes} B'
    size = size_bytes
    for unit in ('KiB', 'MiB', 'GiB', 'TiB', 'PiB'):
        size /= 1024
        if size < 1024 or unit == 'PiB':
            return f'{size:,.2f} {unit}'


def objects(bucket, prefix):
    s3 = client('s3')
    region = s3.head_bucket(Bucket=bucket)['ResponseMetadata']['HTTPHeaders']['x-amz-bucket-region']
    inventory = pages(client('s3', region), 'list_objects_v2', 'Contents',
                      Bucket=bucket, Prefix=prefix,
                      PaginationConfig={'MaxItems': 101, 'PageSize': 101})
    rows = [{'Key': item['Key'], 'Size': format_object_size(item['Size']),
             'Bytes': item['Size']} for item in inventory]
    return rows[:100], len(rows) > 100


def deletion_history(bucket, key, *, lookback_seconds=7 * 86400):
    log_group = os.environ.get('AUDIT_LOG_GROUP')
    if not log_group:
        raise ValueError('Set AUDIT_LOG_GROUP to the CloudWatch log group that receives CloudTrail S3 data events, then recreate the dashboard container.')
    audit = client('logs', os.environ['AUDIT_LOG_REGION'])
    names = ('DeleteObject', 'DeleteObjects', 'DeleteBucket')
    operations = ' || '.join(f'$.eventName = "{name}"' for name in names)
    rows = []
    for item in pages(audit, 'filter_log_events', 'events', logGroupName=log_group,
                      startTime=int((time.time() - lookback_seconds) * 1000),
                      filterPattern=f'{{ ($.eventSource = "s3.amazonaws.com") && ({operations}) }}'):
        event = json.loads(item['message'])
        if event.get('errorCode'):
            continue
        request = event.get('requestParameters') or {}
        if request.get('bucketName') != bucket or (key and request.get('key') != key):
            continue
        identity = event.get('userIdentity') or {}
        rows.append({
            'UTC': event.get('eventTime', ''),
            'Operation': event.get('eventName', ''),
            'Object key': request.get('key', ''),
            'Caller type': identity.get('type', ''),
            'Caller': (identity.get('userName') or identity.get('arn')
                       or identity.get('invokedBy') or identity.get('principalId')
                       or 'Unknown'),
        })
    return sorted(rows, key=lambda row: row['UTC'], reverse=True)


def policy_names(iam, identity, name):
    attached = pages(iam, f'list_attached_{identity}_policies', 'AttachedPolicies',
                     **{f'{identity.title()}Name': name})
    inline = pages(iam, f'list_{identity}_policies', 'PolicyNames',
                   **{f'{identity.title()}Name': name})
    return [policy['PolicyName'] for policy in attached] + list(inline)


def iam_users():
    iam = client('iam')
    group_policies = {}
    rows = []
    for user in pages(iam, 'list_users', 'Users'):
        name = user['UserName']
        groups = [group['GroupName'] for group in
                  pages(iam, 'list_groups_for_user', 'Groups', UserName=name)]
        for group in groups:
            if group not in group_policies:
                group_policies[group] = policy_names(iam, 'group', group)
        rows.append({
            'User': name,
            'Groups': ', '.join(groups),
            'User policies': ', '.join(policy_names(iam, 'user', name)),
            'Group policies': ', '.join(f'{group}: {policy}' for group in groups
                                        for policy in group_policies[group]),
        })
    return rows

def iam_user_roles(name):
    iam = client('iam')
    user_arn = iam.get_user(UserName=name)['User']['Arn']
    rows = []
    for role in pages(iam, 'list_roles', 'Roles'):
        statements = role['AssumeRolePolicyDocument'].get('Statement', [])
        if isinstance(statements, dict):
            statements = [statements]
        for statement in statements:
            principal = statement.get('Principal')
            if statement.get('Effect') != 'Allow' or not isinstance(principal, dict):
                continue
            users = principal.get('AWS', [])
            actions = statement.get('Action', [])
            if isinstance(users, str):
                users = [users]
            if isinstance(actions, str):
                actions = [actions]
            if user_arn in users and any(fnmatch.fnmatchcase('sts:assumerole', action.lower())
                                         for action in actions):
                rows.append({'Role': role['RoleName'], 'ARN': role['Arn'],
                             'Trust condition': json.dumps(statement.get('Condition', {}))})
                break
    return rows
