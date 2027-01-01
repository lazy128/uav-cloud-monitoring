import http from 'k6/http';
import {check} from 'k6';
import {Rate} from 'k6/metrics';

const fresh = new Rate('fresh_fleet');
const target = 'http://127.0.0.1:8501';
export const options = {
  scenarios: {read: {executor: 'constant-arrival-rate', rate: 5, timeUnit: '1s',
                     duration: '60s', preAllocatedVUs: 5, maxVUs: 12}},
  thresholds: {http_req_failed: ['rate<0.01'], http_req_duration: ['p(95)<500'],
               checks: ['rate>0.99'], fresh_fleet: ['rate>0.99'], dropped_iterations: ['count==0']}
};

export default function () {
  const live = http.get(target + '/api/uavs', {timeout: '3s'});
  const hist = http.get(target + '/api/uavs/UAV-01/history?max_points=5', {timeout: '3s'});
  let fleet = [], count = 0;
  try { fleet = live.json('uavs') || []; count = hist.json('points_count'); } catch (_) {}
  fresh.add(fleet.length >= 5 && fleet.every(u => Math.abs(Date.now()/1000-u.timestamp) < 10));
  check(live, {'fleet OK': r => r.status === 200 && fleet.length >= 5});
  check(hist, {'history OK': r => r.status === 200 && count > 0 && count <= 5});
}
