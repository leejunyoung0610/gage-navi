"""웹 장애 감지 스크립트 (deploy/check-web.sh, T-128).

로컬 HTTP 서버로 성공(200), 실패(500·404·리다이렉트·응답 없음·연결 거부), 두 번째 시도에서 회복을
본다. `sentry-cli`는 가짜 명령으로 바꿔 부른 인자만 기록한다. DSN은 가상 예시다. 제한 시간·재시도
대기는 테스트에서만 짧게 바꾼다(운영 값 10초·30초는 스크립트 기본값 검사).
"""

import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = ROOT / "deploy" / "check-web.sh"
FAKE_DSN = "https://public@example.invalid/1"  # 가상 예시


class Handler(BaseHTTPRequestHandler):
    hits: dict[str, int] = {}

    def do_GET(self) -> None:  # noqa: N802 (http.server 이름)
        path = self.path.split("?", 1)[0]
        Handler.hits[path] = Handler.hits.get(path, 0) + 1
        if path == "/slow":
            time.sleep(3)
        if path == "/flaky" and Handler.hits[path] == 1:
            self.send_response(503)
        elif path in ("/", "/place/1121510700100470001/1", "/slow"):
            self.send_response(200)
        elif path == "/moved":
            self.send_response(308)
            self.send_header("Location", "/")
        elif path == "/flaky":
            self.send_response(200)
        elif path == "/error":
            self.send_response(500)
        elif path == "/api/v1/health":
            self.send_response(503)  # DB가 안 될 때의 헬스 응답
        else:
            self.send_response(404)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *_: object) -> None:
        return


@pytest.fixture
def server() -> Iterator[str]:
    Handler.hits = {}
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def closed_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
    return port


def run(
    tmp_path: Path, urls: str, *, dsn: str | None = FAKE_DSN
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    calls = tmp_path / "sentry-cli.calls"
    cli = bin_dir / "sentry-cli"
    cli.write_text(f'#!/usr/bin/env bash\necho "DSN=$SENTRY_DSN ARGS=$*" >> "{calls}"\n')
    cli.chmod(0o755)
    env_file = tmp_path / "env"
    env_file.write_text(f"WEB_CHECK_URLS={urls}\nSENTRY_DSN={dsn or ''}\n")
    proc = subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        env={
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "HOME": str(tmp_path),
            "ENV_FILE": str(env_file),
            "CHECK_WEB_TIMEOUT": "1",
            "CHECK_WEB_RETRY_WAIT": "0",
        },
        check=False,
        timeout=60,
    )
    lines = calls.read_text().splitlines() if calls.exists() else []
    return proc, lines


def sent(path: str, kind: str) -> str:
    return (
        f"DSN={FAKE_DSN} ARGS=send-event -m web check failed: {path} -e failure:{kind} "
        f"-t kind:web_check -t check_path:{path}"
    )


def test_success_sends_nothing(tmp_path: Path, server: str) -> None:
    proc, calls = run(tmp_path, f"{server}/, {server}/place/1121510700100470001/1")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines() == [
        "check-web ok /",
        "check-web ok /place/1121510700100470001/1",
    ]
    assert calls == []


def test_non_200_fails_after_one_retry_and_sends_path_only(tmp_path: Path, server: str) -> None:
    proc, calls = run(tmp_path, f"{server}/error?q=가상검색어,{server}/missing,{server}/moved")
    assert proc.returncode == 1
    assert calls == [
        sent("/error", "http_500"),
        sent("/missing", "http_404"),
        sent("/moved", "http_308"),  # 리다이렉트는 따라가지 않는다
    ]
    assert Handler.hits["/error"] == 2  # 같은 실행에서 한 번 더 열었다
    assert "가상검색어" not in "\n".join(calls)  # 쿼리는 보내지 않는다


def test_no_response_within_timeout_is_timeout(tmp_path: Path, server: str) -> None:
    proc, calls = run(tmp_path, f"{server}/slow")
    assert proc.returncode == 1
    assert calls == [sent("/slow", "timeout")]


def test_connection_refused_is_connect(tmp_path: Path) -> None:
    proc, calls = run(tmp_path, f"http://127.0.0.1:{closed_port()}/")
    assert proc.returncode == 1
    assert calls == [sent("/", "connect")]


def test_tls_failure_is_tls(tmp_path: Path, server: str) -> None:
    """https로 TLS가 아닌 서버에 붙으면(인증서·TLS 문제) `tls`."""
    proc, calls = run(tmp_path, server.replace("http://", "https://") + "/api/v1/health")
    assert proc.returncode == 1
    assert calls == [sent("/api/v1/health", "tls")]


def test_api_health_unavailable_is_http_503(tmp_path: Path, server: str) -> None:
    proc, calls = run(tmp_path, f"{server}/, {server}/api/v1/health")
    assert proc.returncode == 1
    assert proc.stdout.splitlines() == ["check-web ok /", "check-web fail /api/v1/health http_503"]
    assert calls == [sent("/api/v1/health", "http_503")]


def test_recovers_on_retry_sends_nothing(tmp_path: Path, server: str) -> None:
    proc, calls = run(tmp_path, f"{server}/flaky")
    assert proc.returncode == 0
    assert calls == [] and Handler.hits["/flaky"] == 2


def test_without_dsn_warns_without_sending(tmp_path: Path, server: str) -> None:
    proc, calls = run(tmp_path, f"{server}/error", dsn=None)
    assert proc.returncode == 1 and calls == []
    assert "알리지 못했어요" in proc.stderr
    assert FAKE_DSN not in proc.stdout + proc.stderr


def test_without_urls_exits_2(tmp_path: Path) -> None:
    proc, calls = run(tmp_path, "")
    assert proc.returncode == 2 and calls == []
    assert "WEB_CHECK_URLS" in proc.stderr


def test_production_numbers_and_cron_line() -> None:
    """운영 숫자(2026-12-04 사용자 결정): 제한 시간 10초, 재시도 대기 30초, 5분마다."""
    script = SCRIPT.read_text()
    assert 'TIMEOUT_SECONDS="${CHECK_WEB_TIMEOUT:-10}"' in script
    assert 'RETRY_WAIT_SECONDS="${CHECK_WEB_RETRY_WAIT:-30}"' in script
    crontab = (ROOT / "deploy" / "crontab").read_text()
    assert "*/5 * * * * $GAGE_NAVI_DIR/deploy/check-web.sh" in crontab
    assert "주소 3개 × (10 + 30 + 10)초 = 150초" in script
    # 예시에 공개 API 헬스가 있다(2026-12-04 사용자 결정)
    example = (ROOT / ".env.example").read_text()
    assert "https://<API 도메인>/api/v1/health" in example
