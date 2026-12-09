// k6 load test: the pages people open most, against the demo workspace (which has a full
// year of invented data, so queries do real work). Read-only; safe on a local stack.
//
//   docker run --rm -i -e BASE_URL=http://host.docker.internal:8000 \
//     -e ORIGIN=http://localhost:5173 grafana/k6 run - < loadtest/read-paths.js
//
// Each virtual user signs in as its own user through the local development sign-in, so the
// script works only where AUTH_PROVIDER=dev (local and test), never against production.
import http from "k6/http";
import { check, fail, group, sleep } from "k6";

const BASE = __ENV.BASE_URL || "http://localhost:8000";
const ORIGIN = __ENV.ORIGIN || "http://localhost:5173";

export const options = {
  noCookiesReset: true, // keep each virtual user signed in across iterations
  scenarios: {
    browse: {
      executor: "ramping-vus",
      startVUs: 1,
      stages: [
        { duration: "30s", target: Number(__ENV.VUS || 20) },
        { duration: __ENV.HOLD || "1m", target: Number(__ENV.VUS || 20) },
        { duration: "15s", target: 0 },
      ],
      gracefulRampDown: "10s",
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.01"],
    "http_req_duration{kind:read}": ["p(95)<800", "p(99)<2000"],
    "http_req_duration{kind:export}": ["p(95)<2000"],
    checks: ["rate>0.99"],
  },
};

const json = { "Content-Type": "application/json", Origin: ORIGIN };

function today(offsetDays) {
  const d = new Date(Date.now() - offsetDays * 86400000);
  return d.toISOString().slice(0, 10);
}

/** Sign in once per virtual user and open the demo workspace. */
function session() {
  if (__ITER === 0 || !globalThis.orgId) {
    const email = `k6-${__VU}-${Date.now()}@load.example`;
    const login = http.post(`${BASE}/api/v1/auth/dev-login`, JSON.stringify({ email }), {
      headers: json,
      tags: { kind: "auth" },
    });
    if (login.status !== 204) fail(`sign-in failed: ${login.status}`);
    const demo = http.post(`${BASE}/api/v1/orgs/demo`, null, { headers: json, tags: { kind: "auth" } });
    if (![200, 201].includes(demo.status)) fail(`demo workspace failed: ${demo.status}`);
    globalThis.orgId = demo.json("id");
  }
  return { "X-Org-Id": globalThis.orgId };
}

export default function () {
  const headers = session();
  const range = `start=${today(29)}&end=${today(0)}`;
  const read = (name, path) => {
    const r = http.get(`${BASE}${path}`, { headers, tags: { kind: "read", name } });
    check(r, { [`${name} 200`]: (res) => res.status === 200 });
  };
  group("overview", () => {
    read("overview", `/api/v1/overview?${range}`);
    read("inventory", `/api/v1/inventory?${range}`);
  });
  group("cost", () => {
    read("summary", `/api/v1/spend/summary?${range}`);
    read("breakdown", `/api/v1/spend/breakdown?${range}&group_by=provider`);
    read("timeseries", `/api/v1/spend/timeseries?${range}`);
    read("forecast", "/api/v1/spend/forecast");
  });
  group("adoption and optimization", () => {
    read("adoption", `/api/v1/adoption?${range}`);
    read("recommendations", "/api/v1/recommendations");
  });
  if (__ITER % 10 === 0) {
    const r = http.get(`${BASE}/api/v1/spend/export.csv?${range}&group_by=model`, {
      headers,
      tags: { kind: "export", name: "export" },
    });
    check(r, { "export 200": (res) => res.status === 200 });
  }
  sleep(1 + Math.random() * 2); // a person reading the page
}
