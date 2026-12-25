from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from fastapi import Request

from bisheng.user.api.endpoints import kb_sso


class KnowledgeSsoTest(IsolatedAsyncioTestCase):
    def test_nested_selector_precedes_root_selector(self):
        nested, root = "a" * 32, "b" * 32
        cookie = f"other=1; platform_session_hint={nested}; platform_session_hint={root}"
        request = Request({"type": "http", "headers": [(b"cookie", cookie.encode())]})
        self.assertEqual(kb_sso.selected_sid(request), nested)

    def setUp(self):
        sid = "a" * 32
        cookie = f"platform_session_hint={sid}; platform_access_{sid}=access"
        self.request = Request({"type": "http", "headers": [(b"cookie", cookie.encode())]})
        self.consume = self.enterContext(patch.object(kb_sso, "_consume"))
        self.consume.return_value = {"user_id": 1, "tenant_id": 2}
        self.auth = AsyncMock()
        self.enterContext(patch.object(kb_sso, "platform_auth_service", return_value=self.auth))
        self.enterContext(patch.object(kb_sso, "kb_sso_settings")).return_value.redirect_path = "/kb"
        self.enterContext(patch.object(kb_sso, "public_origin", return_value="https://example.org"))
        self.enterContext(patch.object(kb_sso, "deliver"))
        self.auth.inspect.return_value = {
            "session_id": sid, "refresh_mode": "cookie", "user": {"id": 1}, "tenant": {"id": 2},
        }
        self.auth.issue.return_value = {"session_id": "b" * 32, "expires_in": 60}

    async def test_reuse_without_rewriting_cookies(self):
        response = await kb_sso.consume_ticket(self.request, "ticket")
        self.consume.assert_awaited_once_with("ticket")
        self.auth.inspect.assert_awaited_once_with("access")
        self.auth.issue.assert_not_awaited()
        self.assertEqual(response.status_code, 303)
        self.assertNotIn("set-cookie", response.headers)
        self.assertEqual(response.headers["cache-control"], "no-store")

    async def test_ticket_required_even_with_session(self):
        self.consume.return_value = None
        with self.assertRaises(kb_sso.PlatformAuthError):
            await kb_sso.consume_ticket(self.request, "used")
        self.auth.inspect.assert_not_awaited()
        self.auth.issue.assert_not_awaited()

    async def test_issue_for_other_identity_or_unusable_session(self):
        current = self.auth.inspect.return_value
        for change in ({"user": {"id": 3}}, {"tenant": {"id": 3}}, {"session_id": "other"}, {"refresh_mode": "host"}):
            with self.subTest(change=change):
                self.auth.inspect.return_value = current | change
                await kb_sso.consume_ticket(self.request, "ticket")
                self.auth.issue.assert_awaited_once_with(1, 2, "bisheng-web")
                self.auth.issue.reset_mock()
        self.auth.inspect.side_effect = kb_sso.PlatformAuthError("session_revoked")
        await kb_sso.consume_ticket(self.request, "ticket")
        self.auth.issue.assert_awaited_once_with(1, 2, "bisheng-web")
