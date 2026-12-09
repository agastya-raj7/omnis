"""Send repeatable synthetic events; retry the same batch to exercise deduplication."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument('--url', default='http://127.0.0.1:8080')
parser.add_argument('--device', required=True)
parser.add_argument('--batch', default='pilot-001', help='Stable batch ID for repeatable retries')
parser.add_argument('--employees', type=int, default=10)
parser.add_argument('--punches', type=int, default=4)
parser.add_argument('--start', default='2026-10-27T08:00:00+05:30')
args = parser.parse_args()
if not 1 <= args.employees <= 100000 or not 1 <= args.punches <= 100:
    parser.error('Invalid employee or punch count')
token = os.environ.get('DEVICE_TOKEN')
if not token:
    parser.error('Set DEVICE_TOKEN in the environment')
start = datetime.fromisoformat(args.start)
if start.tzinfo is None:
    parser.error('--start must include a timezone offset')
events = []
for employee in range(args.employees):
    for punch in range(args.punches):
        events.append({'event_id': f'{args.batch}-{employee}-{punch}', 'employee_id': f'TEST-{employee+1:05}',
                       'occurred_at': (start + timedelta(hours=punch*2, seconds=employee)).isoformat(),
                       'direction': 'IN' if punch % 2 == 0 else 'OUT'})
accepted = duplicates = 0
for offset in range(0, len(events), 500):
    body = json.dumps({'events': events[offset:offset+500]}).encode()
    request = urllib.request.Request(f'{args.url}/api/simulator/{args.device}/events', body,
        headers={'Content-Type':'application/json', 'Authorization':f'Bearer {token}'})
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.load(response)
        accepted += result['accepted']; duplicates += result['duplicates']
print(json.dumps({'accepted':accepted, 'duplicates':duplicates}))
