from __future__ import annotations

from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import secrets
import threading
import time
from typing import Callable, Optional
from urllib.parse import parse_qs, urlsplit

from core import config
from core.accounts.errors import AccountError, AccountErrorKind

_HTML_OK = (
    "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
    "<title>VN Manager</title></head><body>"
    "<h2>Authorization complete / 授权已完成</h2>"
    "<p>You can close this window and return to VN Manager. / 请关闭此页面并返回 VN Manager。</p>"
    "</body></html>"
).encode("utf-8")

_HTML_ERR = (
    "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
    "<title>VN Manager</title></head><body>"
    "<h2>Authorization failed / 授权未完成</h2>"
    "<p>Please return to VN Manager for details. / 请返回 VN Manager 查看详情。</p>"
    "</body></html>"
).encode("utf-8")


@dataclass(frozen=True)
class OAuthCallbackResult:
    code: str

    def __repr__(self) -> str:
        return "OAuthCallbackResult(code=[REDACTED])"


class _SingleCallbackHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class BangumiOAuthCallbackServer:
    """在 127.0.0.1 监听一次 Bangumi OAuth 回调，先校验 state 再处理结果。"""

    def __init__(
        self,
        *,
        expected_state: str,
        host: str = config.BANGUMI_OAUTH_CALLBACK_HOST,
        port: int = config.BANGUMI_OAUTH_CALLBACK_PORT,
        callback_path: str = config.BANGUMI_OAUTH_CALLBACK_PATH,
        connection_timeout: float = 0.5,
    ) -> None:
        self._expected_state = str(expected_state or "")
        self.host = host
        self.requested_port = int(port)
        self.callback_path = callback_path
        self._connection_timeout = max(0.05, float(connection_timeout))
        self._cancel_event = threading.Event()
        self._result_event = threading.Event()
        self._result_code = ""
        self._error: Optional[AccountError] = None
        self._server: Optional[_SingleCallbackHTTPServer] = None
        self._serve_thread: Optional[threading.Thread] = None
        self.port = self.requested_port

    def start(self) -> int:
        """绑定监听端口并启动后台线程，返回实际端口号；被占用时抛出 PORT_IN_USE。"""
        if self._server is not None:
            return self.port
        owner = self

        class _Handler(BaseHTTPRequestHandler):
            timeout = owner._connection_timeout

            def setup(self) -> None:
                super().setup()
                self.connection.settimeout(owner._connection_timeout)

            def handle(self) -> None:
                try:
                    super().handle()
                except (TimeoutError, OSError):
                    return

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlsplit(self.path)
                if parsed.path != owner.callback_path:
                    self.send_response(404)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(b"Not found")
                    return

                params = parse_qs(parsed.query, keep_blank_values=True)
                raw_error = (params.get("error") or [""])[0]
                raw_state = (params.get("state") or [""])[0]
                raw_code = (params.get("code") or [""])[0]

                # 先校验 state，防止第三方请求伪造 error 或错误 state 终止登录
                if not owner._expected_state or not secrets.compare_digest(
                    raw_state, owner._expected_state
                ):
                    self._reply(400, _HTML_ERR)
                    return

                if raw_error:
                    owner._set_error(
                        AccountError(
                            AccountErrorKind.OAUTH_DENIED,
                            "Authorization was denied by the user.",
                            secrets=(raw_code, raw_state),
                        )
                    )
                    self._reply(400, _HTML_ERR)
                    return

                if not raw_code.strip():
                    owner._set_error(
                        AccountError(
                            AccountErrorKind.OAUTH_DENIED,
                            "Authorization callback did not include a code.",
                            secrets=(raw_state,),
                        )
                    )
                    self._reply(400, _HTML_ERR)
                    return

                owner._set_code(raw_code.strip())
                self._reply(200, _HTML_OK)

            def _reply(self, status: int, body: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args) -> None:  # noqa: A002
                return

        try:
            server = _SingleCallbackHTTPServer((self.host, self.requested_port), _Handler)
        except OSError as exc:
            raise AccountError(
                AccountErrorKind.PORT_IN_USE,
                f"Callback port {self.requested_port} is unavailable: {exc.strerror or exc}",
            ) from None
        server.timeout = 0.2
        self._server = server
        self.port = int(server.server_address[1])

        def _serve() -> None:
            server.serve_forever(poll_interval=0.1)

        thread = threading.Thread(target=_serve, daemon=True)
        self._serve_thread = thread
        thread.start()
        return self.port

    def _set_code(self, code: str) -> None:
        if not self._result_event.is_set():
            self._result_code = code
            self._result_event.set()

    def _set_error(self, error: AccountError) -> None:
        if not self._result_event.is_set():
            self._error = error
            self._result_event.set()

    def cancel(self) -> None:
        self._cancel_event.set()

    def wait_for_callback(
        self,
        timeout_seconds: float = 180.0,
        *,
        is_cancelled: Optional[Callable[[], bool]] = None,
    ) -> OAuthCallbackResult:
        """等待一次合法 state 的回调；空闲连接不会阻塞取消或总超时。"""
        if self._server is None:
            self.start()
        deadline = time.monotonic() + max(0.05, float(timeout_seconds))
        try:
            while not self._result_event.is_set():
                if self._cancel_event.is_set() or (is_cancelled is not None and is_cancelled()):
                    raise AccountError(
                        AccountErrorKind.OAUTH_CANCELLED,
                        "Authorization was cancelled.",
                    )
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AccountError(
                        AccountErrorKind.OAUTH_TIMEOUT,
                        "Authorization timed out.",
                    )
                self._result_event.wait(timeout=min(0.1, remaining))
        finally:
            self.close()

        if self._error is not None:
            raise self._error
        return OAuthCallbackResult(code=self._result_code)

    def close(self) -> None:
        server, self._server = self._server, None
        thread, self._serve_thread = self._serve_thread, None
        if server is not None:
            try:
                server.shutdown()
            except OSError:
                pass
            try:
                server.server_close()
            except OSError:
                pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)
