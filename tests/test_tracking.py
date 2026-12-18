"""추적 졸업 규칙 테스트 (T8-3, SPEC F21). 순수 함수만 다룬다. 가짜 ID 만 쓴다."""

from __future__ import annotations

import json
import pathlib

from pipeline.tracking import (
    TrackInfo,
    TrackingConfig,
    load_config,
    load_protected,
    select_graduations,
)

NOW = "2026-12-18T00:00:00Z"


def _info(
    cid: str,
    *,
    last_upload_at: str | None = "2026-12-10T00:00:00Z",
    avg: float | None = 1000.0,
    reason: str | None = None,
    since: str | None = None,
) -> TrackInfo:
    """가짜 추적 정보 한 건을 만든다."""
    return TrackInfo(
        channel_id=cid,
        last_upload_at=last_upload_at,
        avg_views_recent=avg,
        excluded_reason=reason,
        excluded_since=since,
    )


def _grad(infos: list[TrackInfo], **kwargs: object) -> dict[str, str]:
    """기본 설정(cap 200 · stale 120 · 유예 14일)으로 졸업 대상을 고른다."""
    params: dict[str, object] = {
        "now": NOW,
        "cap": 200,
        "stale_days": 120,
        "excluded_grace_days": 14,
        "protected": set(),
    }
    params.update(kwargs)
    return select_graduations(infos, **params)  # type: ignore[arg-type]


def test_tracking_stale_graduates_only_after_stale_days() -> None:
    """마지막 업로드가 stale_days 를 넘긴 채널만 stale 로 졸업한다."""
    infos = [
        _info("UCfake01", last_upload_at="2026-08-01T00:00:00Z"),  # 139일 전
        _info("UCfake02", last_upload_at="2026-09-01T00:00:00Z"),  # 108일 전
    ]
    assert _grad(infos) == {"UCfake01": "stale"}


def test_tracking_missing_upload_date_is_not_stale() -> None:
    """업로드 날짜를 모르면 stale 로 보지 않는다."""
    assert _grad([_info("UCfake01", last_upload_at=None)]) == {}


def test_tracking_operator_excluded_graduates_immediately() -> None:
    """운영자 제외(operator_excluded)는 유예 없이 바로 졸업한다."""
    infos = [_info("UCfake01", reason="operator_excluded", since=NOW)]
    assert _grad(infos) == {"UCfake01": "excluded"}


def test_tracking_low_fit_waits_for_grace_period() -> None:
    """적합도 미달은 14일 유예가 지나야 졸업하고, 그 전에는 남는다."""
    recent = _info("UCfake01", reason="low_fit", since="2026-12-10T00:00:00Z")
    old = _info("UCfake02", reason="low_fit", since="2026-12-01T00:00:00Z")
    assert _grad([recent, old]) == {"UCfake02": "excluded"}


def test_tracking_excluded_without_since_date_stays() -> None:
    """제외 시작일을 모르면 유예를 셀 수 없으므로 졸업시키지 않는다."""
    assert _grad([_info("UCfake01", reason="other_topic", since=None)]) == {}


def test_tracking_over_cap_drops_lowest_views_none_first() -> None:
    """상한을 넘으면 평균 조회수가 낮은 순으로 빼고, 값이 없는 채널을 가장 먼저 뺀다."""
    infos = [
        _info("UCfake01", avg=5000.0),
        _info("UCfake02", avg=None),
        _info("UCfake03", avg=300.0),
        _info("UCfake04", avg=9000.0),
    ]
    result = _grad(infos, cap=2)
    assert result == {"UCfake02": "over_cap", "UCfake03": "over_cap"}


def test_tracking_over_cap_counts_only_remaining_after_other_rules() -> None:
    """stale 로 먼저 빠진 채널은 상한 계산에서 빠지므로 over_cap 은 생기지 않는다."""
    infos = [
        _info("UCfake01", last_upload_at="2026-01-01T00:00:00Z", avg=1.0),
        _info("UCfake02", avg=500.0),
        _info("UCfake03", avg=800.0),
    ]
    assert _grad(infos, cap=2) == {"UCfake01": "stale"}


def test_tracking_ties_are_broken_by_channel_id() -> None:
    """평균 조회수가 같으면 channel_id 가 작은 쪽을 먼저 뺀다."""
    infos = [_info("UCfake02", avg=100.0), _info("UCfake01", avg=100.0)]
    assert _grad(infos, cap=1) == {"UCfake01": "over_cap"}


def test_tracking_protected_channels_never_graduate() -> None:
    """보호 목록(에피소드 TOP10 · 예비)의 채널은 어떤 규칙으로도 졸업하지 않는다."""
    infos = [
        _info("UCfake01", last_upload_at="2026-01-01T00:00:00Z"),
        _info("UCfake02", reason="operator_excluded", since=NOW),
        _info("UCfake03", avg=10.0),
        _info("UCfake04", avg=20.0),
    ]
    result = _grad(infos, cap=2, protected={"UCfake01", "UCfake02", "UCfake03"})
    assert result == {"UCfake04": "over_cap"}


def test_tracking_under_cap_drops_nothing_for_over_cap() -> None:
    """상한 안이면 over_cap 졸업은 없다."""
    infos = [_info("UCfake01", avg=1.0), _info("UCfake02", avg=2.0)]
    assert _grad(infos, cap=2) == {}


def test_tracking_output_is_deterministic_regardless_of_input_order() -> None:
    """입력 순서를 바꿔도 결과가 같다."""
    infos = [_info(f"UCfake0{i}", avg=float(i % 3)) for i in range(1, 7)]
    first = _grad(infos, cap=3)
    second = _grad(list(reversed(infos)), cap=3)
    assert first == second
    assert len(first) == 3


def test_tracking_load_protected_reads_episode_and_reserve(tmp_path: pathlib.Path) -> None:
    """에피소드 폴더마다 channels · reserve 의 channel_id 를 모은다."""
    folder = tmp_path / "ep-a"
    folder.mkdir()
    episode = {
        "channels": [{"channel_id": "UCfake01"}, {"channel_id": "UCfake02"}],
        "reserve": [{"channel_id": "UCfake03"}],
    }
    (folder / "episode.json").write_text(json.dumps(episode), encoding="utf-8")
    assert load_protected(tmp_path) == {"UCfake01", "UCfake02", "UCfake03"}


def test_tracking_load_protected_missing_root_is_empty(tmp_path: pathlib.Path) -> None:
    """에피소드 폴더가 없으면 빈 집합이다."""
    assert load_protected(tmp_path / "none") == set()


def test_tracking_load_config_defaults_when_missing(tmp_path: pathlib.Path) -> None:
    """설정 파일이 없으면 기본값을 쓴다."""
    assert load_config(tmp_path / "tracking.json") == TrackingConfig(200, 120, 14)


def test_tracking_load_config_reads_file(tmp_path: pathlib.Path) -> None:
    """설정 파일이 있으면 그 값을 쓴다."""
    path = tmp_path / "tracking.json"
    path.write_text(
        json.dumps({"cap_per_topic": 50, "stale_days": 60, "excluded_grace_days": 7}),
        encoding="utf-8",
    )
    assert load_config(path) == TrackingConfig(50, 60, 7)
