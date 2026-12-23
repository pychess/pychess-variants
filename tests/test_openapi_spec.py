import re
from datetime import UTC, datetime, timedelta

import test_logger
from aiohttp.test_utils import AioHTTPTestCase
from mongomock_motor import AsyncMongoMockClient
from pychess_global_app_state_utils import get_app_state

from server import make_app

test_logger.init_test_logger()


class OpenApiSpecTestCase(AioHTTPTestCase):
    async def get_application(self):
        return make_app(
            db_client=AsyncMongoMockClient(tz_aware=True),
            simple_cookie_storage=True,
            with_openapi=True,
        )

    async def tearDownAsync(self):
        await self.client.close()

    async def _openapi_payload(self) -> dict:
        response = await self.client.get("/openapi.json")
        self.assertEqual(response.status, 200)

        payload = await response.json()
        self.assertIsInstance(payload, dict)
        self.assertIn("paths", payload)
        return payload

    async def test_openapi_json_loads_and_contains_user_games_paths(self):
        payload = await self._openapi_payload()

        paths = payload["paths"]
        self.assertIn("/api/games", paths)
        self.assertIn("/api/games/{variant}", paths)
        self.assertIn("/api/games/user/{profileId}", paths)
        self.assertIn("/api/games/user/{profileId}/pgn", paths)

        get_games = paths["/api/games"]["get"]
        get_games_by_variant = paths["/api/games/{variant}"]["get"]
        get_user_games = paths["/api/games/user/{profileId}"]["get"]
        export_user_pgn = paths["/api/games/user/{profileId}/pgn"]["get"]
        self.assertEqual("getOngoingGames", get_games["operationId"])
        self.assertEqual("getOngoingGamesByVariant", get_games_by_variant["operationId"])
        self.assertEqual("getUserGamesJson", get_user_games["operationId"])
        self.assertEqual("exportUserGamesPgn", export_user_pgn["operationId"])

        self.assertEqual(
            ["variant"], [param["name"] for param in get_games_by_variant["parameters"]]
        )
        self.assertEqual("path", get_games_by_variant["parameters"][0]["in"])
        self.assertTrue(get_games_by_variant["parameters"][0]["required"])

        self.assertEqual(
            ["profileId", "p", "max", "filter", "variant", "x"],
            [param["name"] for param in get_user_games["parameters"]],
        )
        self.assertEqual(
            ["profileId", "max", "filter", "variant", "x"],
            [param["name"] for param in export_user_pgn["parameters"]],
        )

        self.assertEqual("path", get_user_games["parameters"][0]["in"])
        self.assertTrue(get_user_games["parameters"][0]["required"])
        self.assertEqual("query", get_user_games["parameters"][1]["in"])
        self.assertFalse(get_user_games["parameters"][1]["required"])

        self.assertEqual("path", export_user_pgn["parameters"][0]["in"])
        self.assertTrue(export_user_pgn["parameters"][0]["required"])
        for param in export_user_pgn["parameters"][1:]:
            self.assertEqual("query", param["in"])
            self.assertFalse(param["required"])

    async def test_openapi_documents_public_oauth_flow(self):
        payload = await self._openapi_payload()
        paths = payload["paths"]
        authorize = paths["/oauth"]["get"]
        token = paths["/api/token"]["post"]
        account = paths["/api/oauth/account"]["get"]
        for operation in (authorize, token, account):
            self.assertEqual(operation["tags"], ["OAuth"])
        self.assertNotIn("/oauth/consent", paths)
        self.assertNotIn("security", payload)
        self.assertNotIn("security", authorize)
        self.assertNotIn("security", token)

        flow = payload["components"]["securitySchemes"]["PyChessOAuth"]["flows"][
            "authorizationCode"
        ]
        self.assertEqual(flow["authorizationUrl"], "https://www.pychess.org/oauth")
        self.assertEqual(flow["tokenUrl"], "https://www.pychess.org/api/token")
        self.assertEqual(flow["scopes"], {})
        self.assertEqual(account["security"], [{"PyChessOAuth": []}])

        params = {param["name"]: param for param in authorize["parameters"]}
        self.assertTrue(params["code_challenge_method"]["required"])
        self.assertEqual(params["code_challenge_method"]["schema"]["enum"], ["S256"])
        form = token["requestBody"]["content"]["application/x-www-form-urlencoded"]["schema"]
        self.assertEqual(
            set(form["required"]),
            {"grant_type", "code", "client_id", "redirect_uri", "code_verifier"},
        )

    async def test_openapi_documents_tournament_calendar_events(self):
        payload = await self._openapi_payload()
        operation = payload["paths"]["/api/calendar"]["get"]
        self.assertEqual(operation["tags"], ["Tournaments"])
        schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
        self.assertEqual(schema["type"], "array")
        event_schema = schema["items"]

        start = datetime(2026, 12, 11, 13, tzinfo=UTC)
        event = {
            "title": "xiangqi",
            "start": start,
            "end": start + timedelta(minutes=90),
            "classNames": "w",
        }
        get_app_state(self.app).tourney_calendar = [
            {**event, "url": "/tournament/sample01"},
            {**event, "borderColor": "gray"},
        ]
        response = await self.client.get("/api/calendar")
        self.assertEqual(response.status, 200)
        linked, planned = await response.json()
        self.assertEqual(set(event_schema["required"]), linked.keys() & planned.keys())
        self.assertEqual(set(event_schema["properties"]), linked.keys() | planned.keys())
        self.assertEqual(event_schema["properties"]["start"]["format"], "date-time")
        self.assertEqual(linked["start"], "2026-12-11T13:00:00Z")

    async def test_openapi_documents_tournament_exports(self):
        payload = await self._openapi_payload()
        export_path = "/games/export/tournament/{tournamentId}"
        for path, content_type in ((export_path, "text/pgn"), (export_path + "/trf", "text/plain")):
            operation = payload["paths"][path]["get"]
            self.assertEqual(operation["tags"], ["Tournaments"])
            self.assertIn(content_type, operation["responses"]["200"]["content"])

        response = await self.client.get("/games/export/tournament/abcd1234")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.content_type, "text/pgn")

    async def test_openapi_documents_bot_workflow(self):
        payload = await self._openapi_payload()
        paths = payload["paths"]
        bot_scheme = payload["components"]["securitySchemes"]["BotToken"]
        self.assertEqual((bot_scheme["type"], bot_scheme["scheme"]), ("http", "bearer"))

        for path in ("/api/stream/event", "/api/bot/game/stream/{gameId}"):
            operation = paths[path]["get"]
            self.assertEqual(operation["security"], [{"BotToken": []}])
            self.assertIn("application/x-ndjson", operation["responses"]["200"]["content"])
        header = paths["/api/stream/event"]["get"]["parameters"][0]
        self.assertEqual((header["name"], header["in"]), ("X-PyChess-Bot-Capabilities", "header"))
        self.assertTrue(header["required"])

        for path in (
            "/api/challenge/{gameId}/accept",
            "/api/challenge/{gameId}/decline",
            "/api/bot/game/{gameId}/move/{move}",
        ):
            self.assertEqual(paths[path]["post"]["security"], [{"BotToken": []}])
        token_test = paths["/api/token/test"]["post"]
        self.assertNotIn("security", token_test)
        self.assertIn("text/plain", token_test["requestBody"]["content"])

        response = await self.client.post("/api/challenge/abcd1234/accept")
        self.assertEqual(response.status, 403)

    async def test_openapi_generic_sanity_for_all_documented_operations(self):
        payload = await self._openapi_payload()
        paths = payload["paths"]

        operation_ids: set[str] = set()
        allowed_methods = {"get", "post", "put", "patch", "delete", "options", "head", "trace"}

        for path, path_item in paths.items():
            self.assertIsInstance(path, str)
            self.assertTrue(path.startswith("/"))
            self.assertIsInstance(path_item, dict)

            path_parameters = path_item.get("parameters", [])
            path_placeholders = set(re.findall(r"{([^}]+)}", path))

            for method, operation in path_item.items():
                if method not in allowed_methods:
                    continue

                self.assertIsInstance(operation, dict)
                self.assertIn("operationId", operation)
                self.assertIsInstance(operation["operationId"], str)
                self.assertNotEqual("", operation["operationId"].strip())
                self.assertNotIn(operation["operationId"], operation_ids)
                operation_ids.add(operation["operationId"])

                self.assertIn("responses", operation)
                self.assertIsInstance(operation["responses"], dict)
                self.assertGreater(len(operation["responses"]), 0)

                operation_parameters = operation.get("parameters", [])
                all_parameters = [*path_parameters, *operation_parameters]

                seen_param_keys: set[tuple[str, str]] = set()
                for param in all_parameters:
                    self.assertIsInstance(param, dict)
                    if "$ref" in param:
                        prefix = "#/components/parameters/"
                        self.assertTrue(param["$ref"].startswith(prefix))
                        param = payload["components"]["parameters"][
                            param["$ref"].removeprefix(prefix)
                        ]
                    self.assertIn("name", param)
                    self.assertIn("in", param)
                    self.assertIsInstance(param["name"], str)
                    self.assertIsInstance(param["in"], str)

                    param_key = (param["name"], param["in"])
                    self.assertNotIn(param_key, seen_param_keys)
                    seen_param_keys.add(param_key)

                    if param["in"] == "path":
                        self.assertTrue(param.get("required", False))
                        self.assertIn(param["name"], path_placeholders)

                documented_path_params = {
                    name for name, location in seen_param_keys if location == "path"
                }
                self.assertTrue(path_placeholders.issubset(documented_path_params))
