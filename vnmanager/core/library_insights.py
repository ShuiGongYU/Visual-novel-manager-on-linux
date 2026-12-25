from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Literal, Sequence

from core.metadata.detail import DetailTag

PLAYED_STATUSES = frozenset({"completed", "playing", "on_hold"})
ELIGIBLE_TAG_CATEGORIES = frozenset({"cont", "ero"})
MIN_PLAYED_FOR_LIFT = 5
MIN_LIFT = 1.15
# 倍数的上限就是全库与玩过之比，几乎全玩过时比不出偏好
MIN_LIBRARY_RATIO = 1.5
TOP_TAGS_LIMIT = 7
TOP_PEOPLE_LIMIT = 5
RATING_DIFF_NEUTRAL = 0.3

# 整词匹配角色类标签
_CHARACTER_RE = re.compile(
    r"\b(?:Heroine|Protagonist|Character|Hero|Sibling|Sister|Brother|Mother|Father)\b",
    re.IGNORECASE,
)

# 整词匹配身材/敏感类标签，避免 Butterfly 误命中 Butt
_BODY_SENSITIVE_RE = re.compile(
    r"\b(?:Breasts?|Loli(?:con)?|Shota|Flat\s+Chest|Oppai|Buttocks?|Butt)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class GameFacts:
    name: str
    status: str
    my_rating: int
    public_rating: float
    developers: tuple[str, ...]
    voice_actors: tuple[str, ...]
    tags: tuple[DetailTag, ...]
    length_minutes: int


@dataclass(frozen=True, slots=True)
class TagAffinity:
    name: str
    count: int
    lift: float | None
    hidden: bool
    game_names: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CountEntry:
    name: str
    count: int
    game_names: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RatingComparison:
    counts_mine: tuple[int, ...]
    counts_public: tuple[int, ...]
    games_by_score: tuple[tuple[str, ...], ...]
    rated_count: int
    average_mine: float
    average_public: float
    diff: float
    compared_count: int


@dataclass(frozen=True, slots=True)
class BacklogSummary:
    total_minutes: int
    known_count: int
    unknown_count: int
    unknown_names: tuple[str, ...]
    short_names: tuple[str, ...]      # < 10h
    medium_names: tuple[str, ...]     # 10h <= len < 30h
    long_names: tuple[str, ...]       # >= 30h
    all_backlog_count: int


@dataclass(frozen=True, slots=True)
class LibraryInsights:
    total_games: int
    played_tagged_count: int
    has_tag_data: bool
    use_lift: bool
    theme_tags: tuple[TagAffinity, ...]
    character_tags: tuple[TagAffinity, ...]
    developers: tuple[CountEntry, ...]
    voice_actors: tuple[CountEntry, ...]
    rating: RatingComparison
    status_counts: dict[str, int]
    backlog: BacklogSummary


def is_played(facts: GameFacts) -> bool:
    return facts.status in PLAYED_STATUSES or facts.my_rating > 0


def is_character_tag(name: str) -> bool:
    return bool(_CHARACTER_RE.search(name or ""))


def is_body_sensitive_tag(name: str) -> bool:
    return bool(_BODY_SENSITIVE_RE.search(name or ""))


def _is_adult_tag(tag: DetailTag) -> bool:
    return tag.sensitive or tag.category == "ero" or is_body_sensitive_tag(tag.name)


def _eligible_tags(facts: GameFacts) -> list[DetailTag]:
    return [
        t for t in facts.tags
        if t.name and t.category in ELIGIBLE_TAG_CATEGORIES
    ]


def _top_tags(entries: list[TagAffinity]) -> tuple[TagAffinity, ...]:
    """按次数与倍数的综合得分选取，再按条形长度所用的值排列。"""
    picked = sorted(
        entries,
        key=lambda e: (-e.count * (math.log(e.lift) if e.lift else 1.0), e.name.casefold()),
    )[:TOP_TAGS_LIMIT]
    picked.sort(key=lambda e: (-(e.lift or e.count), -e.count, e.name.casefold()))
    return tuple(picked)


def _compute_tag_groups(
    games: Sequence[GameFacts],
) -> tuple[bool, bool, int, tuple[TagAffinity, ...], tuple[TagAffinity, ...]]:
    library_tagged = 0
    played_tagged = 0
    lib_counts: dict[str, int] = {}
    played_names: dict[str, list[str]] = {}
    adult_names: set[str] = set()
    spoiler_counts: dict[str, int] = {}

    for g in games:
        tags = _eligible_tags(g)
        if not tags:
            continue
        library_tagged += 1
        played = is_played(g)
        if played:
            played_tagged += 1

        for name in {t.name for t in tags}:
            lib_counts[name] = lib_counts.get(name, 0) + 1
            if played:
                played_names.setdefault(name, []).append(g.name)
        if played:
            adult_names.update(t.name for t in tags if _is_adult_tag(t))
            for name in {t.name for t in tags if t.spoiler > 0}:
                spoiler_counts[name] = spoiler_counts.get(name, 0) + 1

    has_tag_data = library_tagged > 0
    use_lift = (
        played_tagged >= MIN_PLAYED_FOR_LIFT
        and library_tagged >= played_tagged * MIN_LIBRARY_RATIO
    )

    themes: list[TagAffinity] = []
    characters: list[TagAffinity] = []
    for name, names in played_names.items():
        count = len(names)
        lift = None
        if use_lift:
            lift = (count / played_tagged) / (lib_counts[name] / library_tagged)
            if count < 2 or lift <= MIN_LIFT:
                continue
        entry = TagAffinity(
            name=name,
            count=count,
            lift=lift,
            # “悬疑”这类常见题材偶尔会被个别作品标成剧透，至少一半才算
            hidden=name in adult_names or spoiler_counts.get(name, 0) * 2 >= count,
            game_names=tuple(names),
        )
        (characters if is_character_tag(name) else themes).append(entry)

    return (
        has_tag_data,
        use_lift,
        played_tagged,
        _top_tags(themes),
        _top_tags(characters),
    )


def _compute_developers(games: Sequence[GameFacts]) -> tuple[CountEntry, ...]:
    by_name: dict[str, list[str]] = {}
    for g in games:
        seen: set[str] = set()
        for dev in g.developers:
            clean = (dev or "").strip()
            if not clean or clean in seen:
                continue
            seen.add(clean)
            by_name.setdefault(clean, []).append(g.name)
    entries = [
        CountEntry(name=name, count=len(names), game_names=tuple(names))
        for name, names in by_name.items()
    ]
    entries.sort(key=lambda e: (-e.count, e.name.casefold()))
    return tuple(entries[:TOP_PEOPLE_LIMIT])


def _compute_voice_actors(games: Sequence[GameFacts]) -> tuple[CountEntry, ...]:
    display_name: dict[str, str] = {}
    by_key: dict[str, list[str]] = {}
    for g in games:
        seen: set[str] = set()
        for va in g.voice_actors:
            raw = (va or "").strip()
            # 各数据源对日文姓名的空格写法不一
            key = "".join(raw.split()).casefold()
            if not key or key in seen:
                continue
            seen.add(key)
            display_name.setdefault(key, raw)
            by_key.setdefault(key, []).append(g.name)
    entries = [
        CountEntry(name=display_name[key], count=len(names), game_names=tuple(names))
        for key, names in by_key.items()
    ]
    entries.sort(key=lambda e: (-e.count, e.name.casefold()))
    return tuple(entries[:TOP_PEOPLE_LIMIT])


def _compute_rating(games: Sequence[GameFacts]) -> RatingComparison:
    by_score: list[list[str]] = [[] for _ in range(10)]
    counts_public = [0] * 10
    mine: list[int] = []
    pairs: list[tuple[int, float]] = []

    for g in games:
        if g.my_rating <= 0:
            continue
        my_score = min(10, g.my_rating)
        by_score[my_score - 1].append(g.name)
        mine.append(my_score)
        if g.public_rating > 0.0:
            counts_public[min(10, max(1, int(g.public_rating + 0.5))) - 1] += 1
            pairs.append((my_score, g.public_rating))

    compared = len(pairs)
    average_public = sum(p for _, p in pairs) / compared if compared else 0.0
    return RatingComparison(
        counts_mine=tuple(len(b) for b in by_score),
        counts_public=tuple(counts_public),
        games_by_score=tuple(tuple(b) for b in by_score),
        rated_count=len(mine),
        average_mine=sum(mine) / len(mine) if mine else 0.0,
        average_public=average_public,
        diff=sum(m for m, _ in pairs) / compared - average_public if compared else 0.0,
        compared_count=compared,
    )


def _compute_backlog(games: Sequence[GameFacts]) -> BacklogSummary:
    total_minutes = 0
    known = 0
    unknown_names: list[str] = []
    short_names: list[str] = []
    medium_names: list[str] = []
    long_names: list[str] = []
    backlog_count = 0

    for g in games:
        if g.status != "not_started":
            continue
        backlog_count += 1
        mins = max(0, int(g.length_minutes or 0))
        if mins <= 0:
            unknown_names.append(g.name)
            continue
        known += 1
        total_minutes += mins
        if mins < 600:
            short_names.append(g.name)
        elif mins < 1800:
            medium_names.append(g.name)
        else:
            long_names.append(g.name)

    return BacklogSummary(
        total_minutes=total_minutes,
        known_count=known,
        unknown_count=len(unknown_names),
        unknown_names=tuple(unknown_names),
        short_names=tuple(short_names),
        medium_names=tuple(medium_names),
        long_names=tuple(long_names),
        all_backlog_count=backlog_count,
    )


def compute_library_insights(games: Sequence[GameFacts]) -> LibraryInsights:
    status_counts = {
        "completed": 0,
        "playing": 0,
        "on_hold": 0,
        "not_started": 0,
    }
    for g in games:
        if g.status in status_counts:
            status_counts[g.status] += 1

    has_tag_data, use_lift, played_tagged, themes, characters = _compute_tag_groups(games)
    return LibraryInsights(
        total_games=len(games),
        played_tagged_count=played_tagged,
        has_tag_data=has_tag_data,
        use_lift=use_lift,
        theme_tags=themes,
        character_tags=characters,
        developers=_compute_developers(games),
        voice_actors=_compute_voice_actors(games),
        rating=_compute_rating(games),
        status_counts=status_counts,
        backlog=_compute_backlog(games),
    )


@dataclass(frozen=True, slots=True)
class BacklogEstimate:
    minutes_per_week: float
    uses_user_pace: bool
    unit: Literal["weeks", "months", "years_months"]
    primary: int
    secondary: int


def estimate_backlog_time(
    backlog_minutes: int,
    recent_28d_seconds: int,
    recent_28d_active_days: int,
    earliest_session_age_days: int | None,
) -> BacklogEstimate:
    """估算清空待玩所需时间；样本充足时用近 28 天速度，否则按每周 5 小时。"""
    uses_user_pace = (
        recent_28d_active_days >= 7
        and earliest_session_age_days is not None
        and earliest_session_age_days >= 14
        and recent_28d_seconds > 0
    )
    if uses_user_pace:
        minutes_per_week = (recent_28d_seconds / 60.0) / 4.0
    else:
        minutes_per_week = 5.0 * 60.0

    weeks = backlog_minutes / minutes_per_week
    if weeks < 8.0:
        return BacklogEstimate(
            minutes_per_week=minutes_per_week,
            uses_user_pace=uses_user_pace,
            unit="weeks",
            primary=max(1, round(weeks)) if backlog_minutes > 0 else 0,
            secondary=0,
        )

    months = round(weeks / 4.345)
    if months < 12:
        return BacklogEstimate(
            minutes_per_week=minutes_per_week,
            uses_user_pace=uses_user_pace,
            unit="months",
            primary=max(1, months),
            secondary=0,
        )

    years, rem_months = divmod(months, 12)
    return BacklogEstimate(
        minutes_per_week=minutes_per_week,
        uses_user_pace=uses_user_pace,
        unit="years_months",
        primary=years,
        secondary=rem_months,
    )
