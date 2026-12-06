import asyncio
import json
import re
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from aiohttp import BasicAuth
from aiohttp.test_utils import AioHTTPTestCase
from csrf import CSRF_FORM_FIELD
from login import get_code_challenge
from mongomock_motor import AsyncMongoMockClient
from pychess_global_app_state_utils import get_app_state
from test_login import FakeClientSession

from server import make_app

CALLBACK = "https://xiangqi.example/login/callback?game=1&game=2&label="
VERIFIER = "a" * 64
CLIENT_ID = "xiangqi.example"
STATE = "lixiangqi+session/1="


class OAuthProviderTest(AioHTTPTestCase):
    async def get_application(self):
        return make_app(db_client=AsyncMongoMockClient(tz_aware=True), simple_cookie_storage=True)

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.db = get_app_state(self.app).db
        await self.db.user.insert_one(
            {
                "_id": "Alice",
                "oauth_provider": "lichess",
                "oauth_id": "alice",
                "enabled": True,
                "perfs": {},
                "pperfs": {},
            }
        )

    def sign_in(self):
        self.client.session.cookie_jar.update_cookies(
            {
                "AIOHTTP_SESSION": json.dumps(
                    {
                        "session": {"user_name": "Alice"},
                        "created": int(datetime.now(UTC).timestamp()),
                    }
                )
            }
        )

    async def start(self, *, extra_params=(), **overrides):
        params = {
            "client_id": CLIENT_ID,
            "redirect_uri": CALLBACK,
            "response_type": "code",
            "code_challenge": get_code_challenge(VERIFIER),
            "code_challenge_method": "S256",
            "state": STATE,
            **overrides,
        }
        query = urlencode([*params.items(), *extra_params])
        return await self.client.get(f"/oauth?{query}", allow_redirects=False)

    async def prompt(self, **overrides):
        consent = await self.start(**overrides)
        self.assertEqual(consent.status, 303)
        location = consent.headers["Location"]
        response = await self.client.get(location)
        self.assertEqual(response.status, 200)
        self.assertEqual(response.headers["Referrer-Policy"], "same-origin")
        self.assertEqual(response.headers["Content-Security-Policy"], "frame-ancestors 'none'")
        html = await response.text()
        token = re.search(r'name="_csrf_token" value="([^"]+)"', html)
        self.assertIsNotNone(token)
        assert token is not None
        return (
            location,
            html,
            {
                "request": parse_qs(urlsplit(location).query)["request"][0],
                CSRF_FORM_FIELD: token[1],
            },
        )

    async def decide(self, form, **overrides):
        return await self.client.post(
            "/oauth/consent",
            data={**form, "username": "Alice", "decision": "approve", **overrides},
            allow_redirects=False,
        )

    async def authorize(self):
        _, html, form = await self.prompt()
        self.assertIn("xiangqi.example", html)
        self.assertIn("Signed in as", html)
        response = await self.decide(form)
        self.assertEqual(response.status, 303)
        location = urlsplit(response.headers["Location"])
        self.assertEqual(
            (location.scheme, location.netloc, location.path),
            ("https", "xiangqi.example", "/login/callback"),
        )
        self.assertTrue(location.query.startswith("game=1&game=2&label=&"))
        params = parse_qs(location.query)
        self.assertEqual(params["state"], [STATE])
        return params["code"][0]

    async def exchange(self, code, *, headers=None, **overrides):
        return await self.client.post(
            "/api/token",
            data={
                "grant_type": "authorization_code",
                "client_id": CLIENT_ID,
                "redirect_uri": CALLBACK,
                "code": code,
                "code_verifier": VERIFIER,
                **overrides,
            },
            headers=headers,
        )

    async def identity(self, token):
        return await self.client.get(
            "/api/oauth/account", headers={"Authorization": f"Bearer {token}"}
        )

    async def test_unregistered_client_login_and_stable_identity(self):
        self.sign_in()
        ids = []
        for _ in range(2):
            code = await self.authorize()
            response = await self.exchange(code)
            self.assertEqual(response.status, 200, await response.text())
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            token = await response.json()
            self.assertEqual(set(token), {"access_token", "token_type", "expires_in"})
            self.assertEqual(token["token_type"], "Bearer")
            identity = await self.identity(token["access_token"])
            self.assertEqual(identity.status, 200)
            data = await identity.json()
            self.assertEqual(set(data), {"id", "username"})
            self.assertEqual(data["username"], "Alice")
            ids.append(data["id"])
        self.assertEqual(ids[0], ids[1])
        self.assertTrue(ids[0])
        self.assertNotEqual(ids[0], "alice")

    async def test_simultaneous_exchanges_can_only_issue_one_token(self):
        self.sign_in()
        code = await self.authorize()
        # The test client deliberately starts both requests before awaiting either.
        responses = await asyncio.gather(self.exchange(code), self.exchange(code))
        self.assertEqual(sorted(response.status for response in responses), [200, 400])
        for response in responses:
            if response.status == 400:
                self.assertEqual((await response.json())["error"], "invalid_grant")
        self.assertEqual(
            await self.db.oauth_provider_grant.count_documents({"tokenHash": {"$exists": True}}),
            1,
        )
        self.assertEqual((await self.exchange(code)).status, 400)

    async def test_exchange_is_bound_to_client_callback_and_verifier(self):
        self.sign_in()
        code = await self.authorize()
        for override in (
            {"client_id": "wrong.example"},
            {"redirect_uri": CALLBACK.replace("game=1", "game=3")},
            {"code_verifier": "z" * 64},
            {"code_verifier": ""},
        ):
            with self.subTest(override=override):
                response = await self.exchange(code, **override)
                self.assertEqual(response.status, 400)
                self.assertEqual((await response.json())["error"], "invalid_grant")
        response = await self.exchange(code)
        self.assertEqual(response.status, 200)

    async def test_http_basic_receives_public_client_instructions(self):
        self.sign_in()
        code = await self.authorize()
        response = await self.exchange(
            code, headers={"Authorization": BasicAuth(CLIENT_ID).encode()}
        )
        self.assertEqual(response.status, 401)
        self.assertEqual(response.headers["WWW-Authenticate"], 'Basic realm="PyChess"')
        error = await response.json()
        self.assertEqual(error["error"], "invalid_client")
        self.assertIn("Send client_id in the form body", error["error_description"])
        self.assertEqual((await self.exchange(code)).status, 200)

    async def test_rejects_duplicate_parameters_and_json_token_requests(self):
        duplicate_query = await self.start(extra_params=[("client_id", CLIENT_ID)])
        self.assertEqual(duplicate_query.status, 400)
        self.assertNotIn("Location", duplicate_query.headers)

        duplicate_form = await self.client.post(
            "/api/token",
            data=[("grant_type", "authorization_code"), ("code", "one"), ("code", "two")],
        )
        json_body = await self.client.post("/api/token", json={"grant_type": "authorization_code"})
        for response in (duplicate_form, json_body):
            self.assertEqual(response.status, 400)
            self.assertEqual((await response.json())["error"], "invalid_request")

    async def test_https_callback_preserves_ipv6_and_explicit_ports(self):
        self.sign_in()
        for authority in ("xiangqi.example:8443", "[2001:db8::1]:8443"):
            with self.subTest(authority=authority):
                callback = f"https://{authority}/login/callback"
                _, page, form = await self.prompt(redirect_uri=callback)
                self.assertIn(authority, page)
                approval = await self.decide(form)
                self.assertEqual(approval.status, 303)
                location = urlsplit(approval.headers["Location"])
                self.assertEqual(location.netloc, authority)
                code = parse_qs(location.query)["code"][0]
                mismatch = await self.exchange(
                    code, redirect_uri=callback.replace(":8443", ":9443")
                )
                self.assertEqual((await mismatch.json())["error"], "invalid_grant")
                self.assertEqual((await self.exchange(code, redirect_uri=callback)).status, 200)

    async def test_consent_requires_csrf_and_is_single_use(self):
        self.sign_in()
        _, _, form = await self.prompt()
        response = await self.decide(form, _csrf_token="incorrect")
        self.assertEqual(response.status, 403)
        response = await self.client.post(
            "/oauth/consent",
            data={**form, "username": "Alice", "decision": "approve"},
            headers={"Origin": "https://xiangqi.example", "Sec-Fetch-Site": "cross-site"},
            allow_redirects=False,
        )
        self.assertEqual(response.status, 403)
        session = self.client.session.cookie_jar.filter_cookies(self.client.make_url("/"))
        self.assertEqual((await self.decide(form)).status, 303)
        self.client.session.cookie_jar.update_cookies(session)
        self.assertEqual((await self.decide(form)).status, 400)

    async def test_cancel_returns_state_and_never_issues_code(self):
        _, _, form = await self.prompt()
        response = await self.decide(form, decision="deny")
        self.assertEqual(response.status, 303)
        params = parse_qs(urlsplit(response.headers["Location"]).query)
        self.assertEqual(params["error"], ["access_denied"])
        self.assertEqual(params["state"], [STATE])
        self.assertNotIn("code", params)

    async def test_rejects_unsafe_callbacks_and_non_pkce_grants(self):
        for override in (
            {"redirect_uri": "http://example.org/callback"},
            {"redirect_uri": "https://pseudoclient.example@other.example/callback"},
            {"redirect_uri": "https://example.org/callback#fragment"},
            {"redirect_uri": "https://example.org/callback?code=foo"},
            {"code_challenge_method": "plain"},
            {"code_challenge": ""},
            {"response_type": "token"},
            {"scope": "bot:play"},
            {"scope": "openid"},
        ):
            with self.subTest(override=override):
                response = await self.start(**override)
                self.assertEqual(response.status, 400)
                self.assertNotIn("Location", response.headers)

    async def test_expired_code_and_inactive_identity(self):
        self.sign_in()
        expired = await self.authorize()
        await self.db.oauth_provider_grant.update_many(
            {}, {"$set": {"codeExpiresAt": datetime.now(UTC) - timedelta(seconds=5)}}
        )
        self.assertEqual((await self.exchange(expired)).status, 400)
        code = await self.authorize()
        response = await self.exchange(code)
        self.assertEqual(response.status, 200)
        token = (await response.json())["access_token"]
        bot_account = await self.client.get(
            "/api/account", headers={"Authorization": f"Bearer {token}"}
        )
        self.assertEqual(bot_account.status, 403)
        await self.db.user.update_one({"_id": "Alice"}, {"$set": {"enabled": False}})
        # Machine callers have no PyChess browser session.
        self.client.session.cookie_jar.clear()
        self.assertEqual((await self.identity(token)).status, 401)

    async def test_signed_out_user_can_sign_in_and_resume_consent(self):
        location, page, _ = await self.prompt(redirect_uri="https://lixiangqi.com/callback")
        self.assertNotIn("/oauth/lixiangqi?", page)
        request_id = parse_qs(urlsplit(location).query)["request"][0]
        loop = await self.client.get(f"/oauth/lixiangqi?consent_request={request_id}")
        self.assertEqual(loop.status, 400)
        response = await self.client.get(
            f"/oauth/lichess?consent_request={request_id}", allow_redirects=False
        )
        state = parse_qs(urlsplit(response.headers["Location"]).query)["state"][0]
        with (
            patch("login.aiohttp.ClientSession", FakeClientSession),
            patch("login.get_user_data", return_value={"id": "alice", "username": "Alice"}),
        ):
            response = await self.client.get(
                f"/oauth/lichess?state={state}&code=abc", allow_redirects=False
            )
        self.assertEqual(response.headers["Location"], location)
        response = await self.client.get(location)
        self.assertIn("Signed in as", await response.text())

    async def test_signup_preserves_pending_consent(self):
        location, _, form = await self.prompt()
        response = await self.client.get(
            f"/oauth/lichess?consent_request={form['request']}", allow_redirects=False
        )
        state = parse_qs(urlsplit(response.headers["Location"]).query)["state"][0]
        with (
            patch("login.aiohttp.ClientSession", FakeClientSession),
            patch(
                "login.get_user_data", return_value={"id": "new-player", "username": "NewPlayer"}
            ),
        ):
            response = await self.client.get(
                f"/oauth/lichess?state={state}&code=abc", allow_redirects=False
            )
        self.assertEqual(response.headers["Location"], "/select-username")
        signup = await self.client.post("/api/confirm-username", json={"username": "NewPlayer"})
        self.assertEqual(await signup.json(), {"success": True, "redirect": location})
        response = await self.client.get(location)
        self.assertIn("<strong>NewPlayer</strong>", await response.text())
