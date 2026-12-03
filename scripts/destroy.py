"""Permanently empty only the demo stack's own buckets and delete the stack."""
import json
import os

from deploy import aws

STACK = 'ai-agent-support-demo'
BUCKET_IDS = {'ArtifactBucket', 'AuditArchive'}


def empty_bucket(bucket, account):
    options = ('--bucket', bucket, '--expected-bucket-owner', account)
    versioning = aws('s3api', 'get-bucket-versioning', *options) or {}
    versioned = versioning.get('Status') in {'Enabled', 'Suspended'}
    while True:
        if versioned:
            page = aws('s3api', 'list-object-versions', *options, '--max-keys', '1000',
                       '--no-paginate')
            objects = [{'Key': entry['Key'], 'VersionId': entry['VersionId']}
                       for field in ('Versions', 'DeleteMarkers')
                       for entry in page.get(field, [])]
        else:
            page = aws('s3api', 'list-objects-v2', *options, '--max-keys', '1000',
                       '--no-paginate')
            objects = [{'Key': entry['Key']} for entry in page.get('Contents', [])]
        if not objects:
            break
        result = aws('s3api', 'delete-objects', *options,
                     '--delete', json.dumps({'Objects': objects, 'Quiet': True})) or {}
        if result.get('Errors'):
            raise RuntimeError(f'Could not empty {bucket}: {result["Errors"][0]}')
    print(f'Emptied stack bucket: {bucket}', flush=True)


def main():
    if os.environ.get('STACK') != STACK or os.environ.get('AWS_REGION') != 'us-east-1':
        raise ValueError('This workflow only deletes the ai-agent-support-demo stack in us-east-1.')
    account = aws('sts', 'get-caller-identity')['Account']
    stack = aws('cloudformation', 'describe-stacks', '--stack-name', STACK)['Stacks'][0]
    stack_id = stack['StackId']
    resources = aws('cloudformation', 'list-stack-resources',
                    '--stack-name', stack_id)['StackResourceSummaries']
    live = {r['LogicalResourceId']: r for r in resources
            if r.get('PhysicalResourceId') and r['ResourceStatus'] != 'DELETE_COMPLETE'}
    trail = live.get('AuditTrail', {})
    if trail.get('ResourceType') == 'AWS::CloudTrail::Trail':
        aws('cloudtrail', 'stop-logging', '--name', trail['PhysicalResourceId'])
    for logical_id in sorted(BUCKET_IDS):
        resource = live.get(logical_id, {})
        if resource.get('ResourceType') == 'AWS::S3::Bucket':
            empty_bucket(resource['PhysicalResourceId'], account)

    aws('cloudformation', 'delete-stack', '--stack-name', stack_id)
    aws('cloudformation', 'wait', 'stack-delete-complete', '--stack-name', stack_id)
    print(f'Deleted stack: {STACK}', flush=True)


if __name__ == '__main__':
    main()
