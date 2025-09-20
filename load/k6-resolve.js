import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  stages: [
    { duration: '30s', target: 1000 },
    { duration: '2m', target: 5000 },
    { duration: '1m', target: 0 },
  ],
  thresholds: {
    http_req_duration: ['p(99)<100'],
    http_req_failed: ['rate<0.01'],
  },
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const SHORT_CODE = __ENV.SHORT_CODE || 'example';

export default function () {
  const resolveResponse = http.get(`${BASE_URL}/api/v1/urls/${SHORT_CODE}/resolve`);
  check(resolveResponse, {
    'resolve ok': (res) => res.status === 200,
  });

  const redirectResponse = http.get(`${BASE_URL}/${SHORT_CODE}`, { redirects: 0 });
  check(redirectResponse, {
    'redirect ok': (res) => res.status === 307 || res.status === 308,
  });

  sleep(0.1);
}
