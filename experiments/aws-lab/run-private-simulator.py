"""Start or stop the workloads on the temporary EC2 broker."""

import os
import argparse
import json
import subprocess
import time


def aws(*arguments):
    command = [
        'wsl.exe', '-d', 'Ubuntu', '-e', 'aws', *arguments,
        '--profile', 'uav-experiment', '--region', 'ap-southeast-2',
        '--output', 'json', '--no-cli-pager',
    ]
    result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', timeout=45)
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('instance')
    parser.add_argument('workload', choices=['baseline', 'stress', 'stop'])
    args = parser.parse_args()
    if aws('sts', 'get-caller-identity')['Account'] != os.environ.get("UAV_AWS_ACCOUNT_ID"):
        raise RuntimeError('AWS session points to a different account')
    reservations = aws('ec2', 'describe-instances', '--instance-ids', args.instance)['Reservations']
    instances = [instance for reservation in reservations for instance in reservation['Instances']]
    tags = {tag['Key']: tag['Value'] for tag in instances[0].get('Tags', [])} if len(instances) == 1 else {}
    if tags.get('Project') != 'uav-lab-example' or tags.get('Name') != 'uav-lab-example-emqx':
        raise RuntimeError('The target is not the temporary experiment broker')

    if args.workload == 'stop':
        remote = 'docker rm -f uav-aws-simulator >/dev/null 2>&1 || true'
    else:
        settings = '--mode fleet --num-uavs 5 --interval 1.0' if args.workload == 'baseline' else '--mode stress --num-uavs 50 --interval 0.1'
        remote = '''set -euo pipefail
for attempt in $(seq 1 36); do
  if test -f /opt/emqx/simulator.env && test "$(docker inspect -f '{{.State.Running}}' uav-emqx 2>/dev/null || true)" = true; then break; fi
  sleep 5
done
test -f /opt/emqx/simulator.env
test "$(docker inspect -f '{{.State.Running}}' uav-emqx)" = true
source /opt/emqx/simulator.env
registry="${SIM_IMAGE_URI%/*}"
aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$registry" >/dev/null
docker pull -q "$SIM_IMAGE_URI" >/dev/null
docker logout "$registry" >/dev/null
docker rm -f uav-aws-simulator >/dev/null 2>&1 || true
docker run -d --name uav-aws-simulator --network host "$SIM_IMAGE_URI" \
  python3 main.py --host 127.0.0.1 --port 8883 --tls --password "$MQTT_UAV_PASSWORD" ''' + settings + ''' >/dev/null
sleep 4
test "$(docker inspect -f '{{.State.Running}}' uav-aws-simulator)" = true
docker logs --tail 6 uav-aws-simulator 2>&1'''

    deadline = time.monotonic() + 360
    while True:
        status = aws('ssm', 'describe-instance-information', '--filters', f'Key=InstanceIds,Values={args.instance}')
        if any(info['PingStatus'] == 'Online' for info in status['InstanceInformationList']):
            break
        if time.monotonic() >= deadline:
            raise RuntimeError('EC2 did not connect to Systems Manager before the deadline')
        time.sleep(5)

    command = aws('ssm', 'send-command', '--instance-ids', args.instance,
                  '--document-name', 'AWS-RunShellScript', '--comment', f'UAV experiment: {args.workload}',
                  '--parameters', json.dumps({'commands': [remote], 'executionTimeout': ['240']}))
    command_id = command['Command']['CommandId']
    deadline = time.monotonic() + 285
    time.sleep(3)
    while True:
        try:
            result = aws('ssm', 'get-command-invocation', '--command-id', command_id, '--instance-id', args.instance)
        except RuntimeError as error:
            if 'InvocationDoesNotExist' not in str(error) or time.monotonic() >= deadline:
                raise
            time.sleep(2)
            continue
        if result['Status'] == 'Success':
            print(result['StandardOutputContent'])
            return
        if result['Status'] not in ('Pending', 'InProgress', 'Delayed') or time.monotonic() >= deadline:
            raise RuntimeError(f"SSM simulator command ended with {result['Status']}: {result['StandardErrorContent'][-1000:]}")
        time.sleep(4)


if __name__ == '__main__':
    main()
