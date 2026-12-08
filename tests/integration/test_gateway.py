"""Edge-gateway tests: Traefik, Consul and the internal-route guard (WAMS 2.5-2.6).

The stack exposes the web client on ``/`` and each microservice on
``/svc/<service>``. Service-to-service endpoints (``/api/internal/...``) are
never reachable through the gateway.

Run against the Compose stack with Traefik running::

    docker compose -f infra/docker/docker-compose.yml up -d --build
    python -m unittest tests.integration.test_gateway -v
"""

import os
import time
import unittest

import requests

DEFAULT_GATEWAY_BASE_URL = "http://localhost"
GATEWAY_BASE_URL = os.environ.get(
    "GATEWAY_BASE_URL", DEFAULT_GATEWAY_BASE_URL
).rstrip("/")
CONSUL_BASE_URL = os.environ.get("CONSUL_BASE_URL", "http://localhost:8500").rstrip("/")

REQUEST_TIMEOUT_SECONDS = 10
GATEWAY_STARTUP_TIMEOUT_SECONDS = 60
SERVICES = ("identity", "offers", "applications", "internships", "notifications")


def wait_for_gateway():
    deadline = time.monotonic() + GATEWAY_STARTUP_TIMEOUT_SECONDS
    last_error = None
    while time.monotonic() < deadline:
        try:
            response = requests.get(GATEWAY_BASE_URL, timeout=REQUEST_TIMEOUT_SECONDS)
            if response.status_code == 200:
                return
            last_error = f"HTTP {response.status_code}"
        except requests.RequestException as exc:
            last_error = str(exc)
        time.sleep(1)
    raise RuntimeError(f"Traefik gateway did not become ready: {last_error}")


def setUpModule():
    wait_for_gateway()


class GatewayRoutingTests(unittest.TestCase):
    def test_web_client_is_served_at_the_root(self):
        response = requests.get(GATEWAY_BASE_URL, timeout=REQUEST_TIMEOUT_SECONDS)

        self.assertEqual(response.status_code, 200)
        self.assertIn("<!doctype html>", response.text.lower())

    def test_each_service_is_reachable_under_its_prefix(self):
        for service in SERVICES:
            with self.subTest(service=service):
                response = requests.get(
                    f"{GATEWAY_BASE_URL}/svc/{service}/health/",
                    timeout=REQUEST_TIMEOUT_SECONDS,
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {"status": "ok", "service": service})

    def test_the_prefix_is_stripped_before_reaching_the_service(self):
        # /svc/identity/health/ must reach Identity's /health/, not /svc/identity/health/.
        response = requests.get(
            f"{GATEWAY_BASE_URL}/svc/identity/health/",
            timeout=REQUEST_TIMEOUT_SECONDS,
        )

        self.assertEqual(response.status_code, 200)

    def test_internal_endpoints_are_not_exposed(self):
        for service in SERVICES:
            with self.subTest(service=service):
                response = requests.post(
                    f"{GATEWAY_BASE_URL}/svc/{service}/api/internal/notifications/",
                    json={},
                    timeout=REQUEST_TIMEOUT_SECONDS,
                )

                self.assertEqual(response.status_code, 404)


class ConsulRegistrationTests(unittest.TestCase):
    def test_every_service_is_registered_with_a_health_check(self):
        response = requests.get(
            f"{CONSUL_BASE_URL}/v1/catalog/services",
            timeout=REQUEST_TIMEOUT_SECONDS,
        )

        self.assertEqual(response.status_code, 200)
        catalog = response.json()
        for service in SERVICES:
            with self.subTest(service=service):
                self.assertIn(service, catalog)
                self.assertIn("traefik.enable=true", catalog[service])

    def test_registered_instances_are_healthy(self):
        for service in SERVICES:
            with self.subTest(service=service):
                response = requests.get(
                    f"{CONSUL_BASE_URL}/v1/health/service/{service}",
                    timeout=REQUEST_TIMEOUT_SECONDS,
                )

                self.assertEqual(response.status_code, 200)
                instances = response.json()
                self.assertTrue(instances, f"{service} has no registered instance")
                self.assertTrue(
                    all(
                        instance["Checks"][0]["Status"] == "passing"
                        for instance in instances
                    ),
                    f"{service} has a failing health check",
                )
