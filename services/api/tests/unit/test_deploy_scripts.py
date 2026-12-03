"""운영 스크립트의 실패 알림 (deploy/job.sh·notify-failure.sh·monitor-backup.sh, T-082).

`docker`·`sentry-cli`는 가짜 명령으로 바꿔 부른 인자만 기록한다. DSN은 가상 예시다.
"""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
FAKE_DSN = "https://public@example.invalid/1"  # 가상 예시


def stub(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text(f"#!/usr/bin/env bash\n{body}\n")
    path.chmod(0o755)


def run(
    tmp_path: Path, script: str, *args: str, docker_exit: int, dsn: str | None, cli: bool = True
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    calls = tmp_path / "sentry-cli.calls"
    stub(bin_dir, "docker", f'echo "job output with secret-looking text"; exit {docker_exit}')
    if cli:
        stub(bin_dir, "sentry-cli", f'echo "DSN=$SENTRY_DSN ARGS=$*" >> "{calls}"')
    env_file = tmp_path / "env"
    env_file.write_text(f"SENTRY_DSN={dsn}\n" if dsn else "SENTRY_DSN=\n")
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "ENV_FILE": str(env_file),
    }
    proc = subprocess.run(
        ["bash", str(ROOT / "deploy" / script), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    lines = calls.read_text().splitlines() if calls.exists() else []
    return proc, lines


@pytest.mark.skipif(os.name != "posix", reason="bash 스크립트")
def test_job_failure_sends_job_name_only_and_keeps_exit_code(tmp_path: Path) -> None:
    proc, calls = run(tmp_path, "job.sh", "correction_maintenance", docker_exit=3, dsn=FAKE_DSN)
    assert proc.returncode == 3
    assert calls == [
        f"DSN={FAKE_DSN} ARGS=send-event -m job failed: correction_maintenance "
        "-e exit_code:3 -t job:correction_maintenance -t kind:job_failed"
    ]
    assert "secret-looking" not in calls[0]  # 잡 출력은 보내지 않는다
    assert FAKE_DSN not in proc.stdout + proc.stderr  # DSN을 출력하지 않는다


def test_job_success_sends_nothing(tmp_path: Path) -> None:
    proc, calls = run(tmp_path, "job.sh", "correction_maintenance", docker_exit=0, dsn=FAKE_DSN)
    assert proc.returncode == 0
    assert calls == []


def test_without_dsn_warns_and_keeps_exit_code(tmp_path: Path) -> None:
    proc, calls = run(tmp_path, "job.sh", "normalize_licenses", docker_exit=1, dsn=None)
    assert proc.returncode == 1 and calls == []
    assert "알리지 못했어요" in proc.stderr


def test_without_cli_warns_and_keeps_exit_code(tmp_path: Path) -> None:
    proc, calls = run(
        tmp_path, "job.sh", "normalize_licenses", docker_exit=1, dsn=FAKE_DSN, cli=False
    )
    assert proc.returncode == 1 and calls == []
    assert "알리지 못했어요" in proc.stderr


def test_monitor_backup_wraps_backup_with_cron_monitor(tmp_path: Path) -> None:
    """백업은 Crons 모니터 `gage-navi-backup`으로 감싼다(일정은 crontab과 같다)."""
    proc, calls = run(tmp_path, "monitor-backup.sh", docker_exit=0, dsn=None)
    # DSN이 없으면 감시 없이 backup.sh를 부른다 — 여기서는 sentry-cli를 부르지 않는 것만 본다
    assert calls == [] and "감시 없이" in proc.stderr
    crontab = (ROOT / "deploy" / "crontab").read_text()
    script = (ROOT / "deploy" / "monitor-backup.sh").read_text()
    assert "30 3 * * * $GAGE_NAVI_DIR/deploy/monitor-backup.sh" in crontab
    assert 'SCHEDULE="30 3 * * *"' in script
    assert 'monitors run -s "$SCHEDULE" --timezone Asia/Seoul' in script
