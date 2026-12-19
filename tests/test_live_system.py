import json
import os
import unittest
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone


class LiveSystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("EVENTHUB_RUN_INTEGRATION_TESTS") != "1":
            raise unittest.SkipTest("Set EVENTHUB_RUN_INTEGRATION_TESTS=1 to run live tests")

        cls.api_url = os.getenv("EVENTHUB_API_URL", "http://localhost:8080").rstrip("/")
        cls.keycloak_url = os.getenv("EVENTHUB_KEYCLOAK_URL", "http://localhost:8081").rstrip("/")
        cls.attendee_token = cls._get_token(
            os.getenv("EVENTHUB_ATTENDEE_USERNAME", "attendee"),
            os.getenv("EVENTHUB_ATTENDEE_PASSWORD", "Attendee123!"),
        )
        cls.organizer_token = cls._get_token(
            os.getenv("EVENTHUB_ORGANIZER_USERNAME", "organizer"),
            os.getenv("EVENTHUB_ORGANIZER_PASSWORD", "Organizer123!"),
        )
        cls.admin_token = cls._get_token(
            os.getenv("EVENTHUB_ADMIN_USERNAME", "admin"),
            os.getenv("EVENTHUB_ADMIN_PASSWORD", "Admin123!"),
        )

    @classmethod
    def _get_token(cls, username, password):
        body = urllib.parse.urlencode(
            {
                "client_id": "eventhub-web",
                "grant_type": "password",
                "username": username,
                "password": password,
            }
        ).encode()
        request = urllib.request.Request(
            f"{cls.keycloak_url}/realms/eventhub/protocol/openid-connect/token",
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.loads(response.read())["access_token"]

    def _request(self, method, path, token=None, key=None, body=None):
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if key:
            headers["Idempotency-Key"] = key
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"{self.api_url}{path}", data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                data = response.read()
                return response.status, json.loads(data) if data else {}
        except urllib.error.HTTPError as error:
            data = error.read()
            return error.code, json.loads(data) if data else {}

    def test_concurrent_reservations_idempotency_and_projection_replay(self):
        event_id = None
        order_ids = set()
        event_body = {
            "title_fr": "Test de concurrence temporaire",
            "title_en": "Temporary concurrency test",
            "description_fr": "Evenement temporaire pour tester les reservations atomiques.",
            "description_en": "Temporary event for testing atomic reservations.",
            "category": "test",
            "city": "Rabat",
            "venue": "Test venue",
            "starts_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
            "price_mad": 1,
            "total_capacity": 1,
            "status": "PUBLISHED",
        }

        try:
            status, event = self._request(
                "POST", "/api/v1/events", self.organizer_token, body=event_body
            )
            self.assertEqual(status, 201)
            event_id = event["id"]

            create_path = "/api/v1/orders"
            body = {"event_id": event_id, "quantity": 1, "locale": "fr"}
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(
                    pool.map(
                        lambda suffix: self._request(
                            "POST",
                            create_path,
                            self.attendee_token,
                            key=f"oversell-{uuid.uuid4().hex}-{suffix}",
                            body=body,
                        ),
                        ("a", "b"),
                    )
                )
            for status, response in responses:
                if status == 201:
                    order_ids.add(response["order_id"])
            self.assertCountEqual([status for status, _ in responses], [201, 409])
            self.assertEqual(len(order_ids), 1)

            winner_id = next(iter(order_ids))
            status, _ = self._request(
                "POST",
                f"/api/v1/orders/{winner_id}/cancel",
                self.attendee_token,
                key=f"cleanup-{uuid.uuid4().hex}",
                body={},
            )
            self.assertEqual(status, 200)
            order_ids.clear()

            same_key = f"duplicate-{uuid.uuid4().hex}"
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(
                    pool.map(
                        lambda _: self._request(
                            "POST",
                            create_path,
                            self.attendee_token,
                            key=same_key,
                            body=body,
                        ),
                        range(2),
                    )
                )
            self.assertEqual([status for status, _ in responses], [201, 201])
            self.assertEqual(
                responses[0][1]["order_id"], responses[1][1]["order_id"]
            )
            order_ids.add(responses[0][1]["order_id"])

            status, stock = self._request(
                "GET", f"/api/v1/events/{event_id}"
            )
            self.assertEqual(status, 200)
            self.assertEqual(stock["available_seats"], 0)

            order_id = next(iter(order_ids))
            status, _ = self._request(
                "POST",
                f"/api/v1/orders/{order_id}/cancel",
                self.attendee_token,
                key=f"cleanup-{uuid.uuid4().hex}",
                body={},
            )
            self.assertEqual(status, 200)
            order_ids.clear()

            status, stock = self._request("GET", f"/api/v1/events/{event_id}")
            self.assertEqual(status, 200)
            self.assertEqual(stock["available_seats"], 1)

            status, replay = self._request(
                "POST", "/api/v1/analytics/admin/replay", self.admin_token
            )
            self.assertEqual(status, 200)
            self.assertEqual(replay["status"], "replayed")
            status, dashboard = self._request(
                "GET", "/api/v1/analytics/dashboard", self.organizer_token
            )
            self.assertEqual(status, 200)
            self.assertEqual(
                replay["meta"]["total_events_replayed"],
                dashboard["projection_meta"]["total_events_replayed"],
            )
        finally:
            for order_id in order_ids:
                self._request(
                    "POST",
                    f"/api/v1/orders/{order_id}/cancel",
                    self.attendee_token,
                    key=f"cleanup-{uuid.uuid4().hex}",
                    body={},
                )
            if event_id:
                self._request(
                    "DELETE",
                    f"/api/v1/events/{event_id}",
                    self.organizer_token,
                )


if __name__ == "__main__":
    unittest.main()
