"""성장 지수 (SPEC F7) — 주제 채널의 기간 증가를 점수로 바꾼다.

파생 지표 — 수락 전에는 사이트 · 리포트 · Notion 에 싣지 않는다(D25 · D46).

산식: ``score = Δ값 / (Δ시간h × max(구독자, 1000)^α)``

- 「지금 뜨는」(score_now): α=0.25 — 절대 규모를 조금 반영한다.
- 「새로 뜨는」(score_new): α=1.0 — 구독자 대비 성과로 규모를 중립화한다.
- **α_new ≥ 1.0 은 규약이다.** α<1 이면 신규 점수도 결국 규모 순이 된다.
- Δ값: 두 시점에 모두 있는 영상의 조회수 증가 합. 쇼츠(180초 이하)는 β=0.5 를 곱한다.
  겹치는 영상이 없으면 채널 총 조회수 증가(β 없음)로 대신한다.
- Δ시간은 실제 taken_at 차이로 잰다. 6시간 미만이면 None.

CLI: ``python -m pipeline.growth --topic hiking --days 7``
"""

from __future__ import annotations

import argparse
import json
import pathlib
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pipeline.paths import cache_dir
from pipeline.store import Store

DEFAULT_CONFIG = pathlib.Path(__file__).resolve().parents[1] / "config" / "growth.json"
SHORTS_MAX_DURATION_S = 180
SUBSCRIBER_FLOOR = 1000


@dataclass(frozen=True)
class GrowthConfig:
    """성장 지수 설정 (config/growth.json).

    Attributes:
        alpha_now: 지금 뜨는 α.
        alpha_new: 새로 뜨는 α. 1.0 이상이어야 한다.
        shorts_beta: 쇼츠 증가분 보정 계수.
        min_hours: 이보다 짧은 창은 계산하지 않는다(시간).
    """

    alpha_now: float
    alpha_new: float
    shorts_beta: float
    min_hours: float


@dataclass(frozen=True)
class GrowthResult:
    """채널 하나의 성장 결과.

    Attributes:
        channel_id: 채널 ID.
        delta_value: 기간 증가 값(조회수 기준, 쇼츠 보정 뒤).
        delta_hours: 실제 경과 시간(시간).
        subscribers: 창 끝 시점 구독자 수(없으면 None).
        score_now: 지금 뜨는 점수.
        score_new: 새로 뜨는 점수.
    """

    channel_id: str
    delta_value: float
    delta_hours: float
    subscribers: int | None
    score_now: float
    score_new: float


def load_config(path: pathlib.Path = DEFAULT_CONFIG) -> GrowthConfig:
    """설정 파일을 읽고 규약을 검사한다.

    Args:
        path: growth.json 경로.

    Returns:
        검사를 통과한 설정.

    Raises:
        ValueError: α_new 가 1.0 보다 작을 때.
    """
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    cfg = GrowthConfig(
        alpha_now=float(raw["alpha_now"]),
        alpha_new=float(raw["alpha_new"]),
        shorts_beta=float(raw["shorts_beta"]),
        min_hours=float(raw["min_hours"]),
    )
    if cfg.alpha_new < 1.0:
        raise ValueError(f"alpha_new 는 1.0 이상이어야 한다(받은 값: {cfg.alpha_new})")
    return cfg


def _parse(iso: str) -> datetime:
    """ISO 8601 UTC 문자열을 시각으로 바꾼다."""
    return datetime.fromisoformat(iso).astimezone(UTC)


def _fmt(moment: datetime) -> str:
    """시각을 저장소와 같은 UTC ISO 8601(…Z) 문자열로 바꾼다."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _video_map(store: Store, channel_id: str, taken_at: str) -> dict[str, tuple[int, int]]:
    """특정 수집 시각의 영상마다 (조회수, 길이초)를 돌려준다.

    저장소 밖 조회가 필요해 ``Store`` 의 연결을 직접 쓴다(읽기 전용 질의만).
    """
    rows = store._conn.execute(  # 읽기 전용 질의
        "SELECT video_id, views, duration_sec FROM video_snapshots "
        "WHERE channel_id = ? AND taken_at = ?",
        (channel_id, taken_at),
    ).fetchall()
    return {str(r[0]): (int(r[1]), int(r[2])) for r in rows}


def _score(delta: float, hours: float, subscribers: int | None, alpha: float) -> float:
    """산식 score = Δ값 / (Δ시간 × max(구독자, floor)^α)."""
    subs = max(subscribers or 0, SUBSCRIBER_FLOOR)
    value: float = delta / (hours * subs**alpha)
    return value


def channel_growth(
    store: Store,
    channel_id: str,
    since_iso: str,
    until_iso: str,
    cfg: GrowthConfig,
) -> GrowthResult | None:
    """채널 하나의 [since, until] 구간 성장을 잰다.

    Args:
        store: 저장소.
        channel_id: 채널 ID.
        since_iso: 구간 시작(UTC ISO 8601).
        until_iso: 구간 끝(UTC ISO 8601).
        cfg: 성장 지수 설정.

    Returns:
        결과, 스냅샷이 모자라거나 창이 min_hours 보다 짧으면 None.
    """
    series = [
        row
        for row in store.channel_snapshot_series(channel_id, since_iso)
        if row[0] <= _fmt(_parse(until_iso))
    ]
    if len(series) < 2:
        return None
    first_at, _, first_views = series[0]
    last_at, last_subs, last_views = series[-1]
    hours = (_parse(last_at) - _parse(first_at)).total_seconds() / 3600.0
    if hours < cfg.min_hours:
        return None

    before = _video_map(store, channel_id, first_at)
    after = _video_map(store, channel_id, last_at)
    shared = set(before) & set(after)
    if shared:
        delta = 0.0
        for vid in shared:
            gain: float = float(after[vid][0] - before[vid][0])
            # 쇼츠는 길이를 창 끝 기준으로 본다
            if after[vid][1] <= SHORTS_MAX_DURATION_S:
                gain *= cfg.shorts_beta
            delta += gain
    else:
        delta = float(last_views - first_views)

    return GrowthResult(
        channel_id=channel_id,
        delta_value=delta,
        delta_hours=hours,
        subscribers=last_subs,
        score_now=_score(delta, hours, last_subs, cfg.alpha_now),
        score_new=_score(delta, hours, last_subs, cfg.alpha_new),
    )


def topic_growth(
    store: Store,
    topic_key: str,
    days: int,
    cfg: GrowthConfig,
    now_iso: str,
) -> list[GrowthResult]:
    """주제 채널의 성장을 점수 내림차순으로 돌려준다.

    Args:
        store: 저장소.
        topic_key: 주제 키.
        days: 기간(일).
        cfg: 성장 지수 설정.
        now_iso: 기준 시각(UTC ISO 8601).

    Returns:
        score_now 내림차순 결과 목록(계산 못 한 채널은 뺀다).
    """
    until = _fmt(_parse(now_iso))
    since = _fmt(_parse(now_iso) - timedelta(days=days))
    results: list[GrowthResult] = []
    for channel_id in store.channels_for_topic(topic_key, include_graduated=True):
        res = channel_growth(store, channel_id, since, until, cfg)
        if res is not None:
            results.append(res)
    results.sort(key=lambda r: r.score_now, reverse=True)
    return results


def main(argv: list[str] | None = None) -> int:
    """CLI 진입점: 주제별 성장 결과를 JSON 으로 쓰고 짧은 표를 찍는다.

    Args:
        argv: 명령행 인자. None 이면 sys.argv.

    Returns:
        종료 코드.
    """
    parser = argparse.ArgumentParser(description="성장 지수 (파생 지표, 수락 전 비공개)")
    parser.add_argument("--topic", required=True)
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args(argv)

    db_path = cache_dir() / "db.sqlite"
    if not db_path.exists():
        print("저장소가 없다 — 먼저 스냅샷을 돌린다")
        return 1
    cfg = load_config()
    now_iso = _fmt(datetime.now(UTC))
    with Store(db_path) as store:
        results = topic_growth(store, args.topic, args.days, cfg, now_iso)

    out_dir = cache_dir() / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"growth-{args.topic}.json"
    payload = {
        "topic": args.topic,
        "days": args.days,
        "now": now_iso,
        "results": [asdict(r) for r in results],
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"주제 {args.topic} · {args.days}일 · 계산된 채널 {len(results)}곳")
    print(f"{'channel':<12}{'Δvalue':>12}{'hours':>9}{'subs':>10}{'now':>12}{'new':>12}")
    for r in results[:20]:
        print(
            f"{r.channel_id[:10]:<12}{r.delta_value:>12.0f}{r.delta_hours:>9.1f}"
            f"{(r.subscribers or 0):>10}{r.score_now:>12.4f}{r.score_new:>12.4f}"
        )
    print(f"저장: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
