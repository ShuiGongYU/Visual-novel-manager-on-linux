from core.library_insights import (
    GameFacts,
    compute_library_insights,
    estimate_backlog_time,
    is_body_sensitive_tag,
    is_character_tag,
)
from core.metadata.detail import DetailTag


def _tag(name: str, category: str = "cont", sensitive: bool = False, spoiler: int = 0) -> DetailTag:
    return DetailTag(name=name, category=category, sensitive=sensitive, spoiler=spoiler)


def _game(
    name: str,
    status: str = "not_started",
    my_rating: int = 0,
    public_rating: float = 0.0,
    developers: tuple[str, ...] = (),
    vas: tuple[str, ...] = (),
    tags: tuple[DetailTag, ...] = (),
    length: int = 0,
) -> GameFacts:
    return GameFacts(
        name=name,
        status=status,
        my_rating=my_rating,
        public_rating=public_rating,
        developers=developers,
        voice_actors=vas,
        tags=tags,
        length_minutes=length,
    )


def test_body_sensitive_and_character_tag_matching():
    assert is_body_sensitive_tag("Butterfly") is False
    assert is_body_sensitive_tag("Butter") is False
    assert is_body_sensitive_tag("Large Breasts") is True
    assert is_body_sensitive_tag("Breast") is True
    assert is_body_sensitive_tag("loli") is True
    assert is_body_sensitive_tag("Lolicon") is True
    assert is_body_sensitive_tag("Flat Chest") is True
    assert is_body_sensitive_tag("Buttocks") is True
    assert is_body_sensitive_tag("butt") is True

    assert is_character_tag("Quiet Heroine") is True
    assert is_character_tag("Younger Sister") is True
    assert is_character_tag("Hero") is True
    assert is_character_tag("Mystery") is False


def test_lift_ranking_excludes_tech_and_empty_category_and_marks_hidden():
    # 玩过 5 部（4 completed + 1 my_rating>0），全库 10 部
    games = [
        _game("g1", "completed", tags=(_tag("Mystery", spoiler=1), _tag("Quiet Heroine"), _tag("ADV", "tech"), _tag("2020", ""), _tag("Butterfly"))),
        _game("g2", "completed", tags=(_tag("Mystery"), _tag("Quiet Heroine"), _tag("Breasts"), _tag("Plot Twist", spoiler=1))),
        _game("g3", "playing", tags=(_tag("Mystery"), _tag("Ero Tag", "ero"))),
        _game("g4", "on_hold", tags=(_tag("Mystery"), _tag("Ero Tag", "ero"))),
        _game("g5", "not_started", my_rating=8, tags=(_tag("Common"), _tag("Plot Twist"))),
        _game("g6", "not_started", tags=(_tag("Common"),)),
        _game("g7", "not_started", tags=(_tag("Common"),)),
        _game("g8", "not_started", tags=(_tag("Common"),)),
        _game("g9", "not_started", tags=(_tag("Common"),)),
        _game("g10", "not_started", tags=(_tag("Common"),)),
    ]
    res = compute_library_insights(games)
    assert res.has_tag_data is True
    assert res.use_lift is True
    assert res.played_tagged_count == 5

    theme_names = [t.name for t in res.theme_tags]
    assert "ADV" not in theme_names
    assert "2020" not in theme_names
    assert "Common" not in theme_names  # 占比偏低，lift <= 1.15
    assert "Mystery" in theme_names
    assert "Ero Tag" in theme_names

    char_names = [t.name for t in res.character_tags]
    assert char_names == ["Quiet Heroine"]

    by_name = {t.name: t for t in res.theme_tags}
    assert by_name["Ero Tag"].hidden is True
    assert by_name["Plot Twist"].hidden is True
    assert by_name["Mystery"].hidden is False


def test_small_played_sample_falls_back_to_count_without_lift():
    games = [
        _game("g1", "completed", tags=(_tag("Sci-Fi"), _tag("Drama"))),
        _game("g2", "completed", tags=(_tag("Sci-Fi"),)),
        _game("g3", "not_started", tags=(_tag("Drama"),)),
    ]
    res = compute_library_insights(games)
    assert res.use_lift is False
    assert [t.name for t in res.theme_tags] == ["Sci-Fi", "Drama"]
    assert all(t.lift is None for t in res.theme_tags)


def test_mostly_played_library_falls_back_to_count():
    tags = [DetailTag("Mystery", category="cont"), DetailTag("Drama", category="cont")]
    res = compute_library_insights([_game(f"g{i}", "completed", tags=tags[: 1 + i % 2]) for i in range(6)])
    assert res.use_lift is False
    assert [(t.name, t.count) for t in res.theme_tags] == [("Mystery", 6), ("Drama", 3)]


def test_developers_voice_actors_rating_and_backlog_boundaries():
    games = [
        _game("a", "completed", my_rating=8, public_rating=7.6, developers=("Key", "Key"), vas=("Hanazawa Kana", "花澤 香菜"), length=500),
        _game("b", "playing", my_rating=6, public_rating=7.4, developers=("Key",), vas=("hanazawakana", "花澤香菜"), length=600),
        _game("c", "not_started", my_rating=0, public_rating=8.5, developers=("Nitro",), length=599),   # <10h
        _game("d", "not_started", length=600),   # 恰好 10h -> 10-30h
        _game("e", "not_started", length=1799),  # <30h -> 10-30h
        _game("f", "not_started", length=1800),  # 恰好 30h -> >=30h
        _game("g", "not_started", length=0),     # 未知
    ]
    res = compute_library_insights(games)
    assert [(d.name, d.count) for d in res.developers] == [("Key", 2), ("Nitro", 1)]
    assert [(v.name, v.count) for v in res.voice_actors] == [("Hanazawa Kana", 2), ("花澤 香菜", 2)]

    assert res.rating.compared_count == 2
    assert res.rating.counts_mine[7] == 1  # 8 分
    assert res.rating.counts_mine[5] == 1  # 6 分
    assert res.rating.counts_public[7] == 1  # 7.6 -> 8
    assert res.rating.counts_public[6] == 1  # 7.4 -> 7
    assert abs(res.rating.average_mine - 7.0) < 1e-6
    assert abs(res.rating.average_public - 7.5) < 1e-6
    assert abs(res.rating.diff - (-0.5)) < 1e-6

    assert res.backlog.short_names == ("c",)
    assert res.backlog.medium_names == ("d", "e")
    assert res.backlog.long_names == ("f",)
    assert res.backlog.unknown_names == ("g",)
    assert res.backlog.total_minutes == 599 + 600 + 1799 + 1800
    assert res.backlog.known_count == 4
    assert res.backlog.unknown_count == 1


def test_rating_without_public_score_counts_only_as_mine():
    res = compute_library_insights([
        _game("a", "completed", my_rating=9),
        _game("b", "completed", my_rating=5, public_rating=8.5),
    ])
    rating = res.rating
    assert (rating.rated_count, rating.compared_count) == (2, 1)
    assert rating.average_mine == 7.0
    assert rating.diff == -3.5
    assert rating.games_by_score[8] == ("a",)
    assert sum(rating.counts_public) == rating.counts_public[8] == 1


def test_tags_are_listed_in_bar_length_order():
    tag = DetailTag
    games = [_game(f"p{i}", "completed", tags=[tag("Rare", category="cont"), tag("Common", category="cont")]) for i in range(2)]
    games += [_game(f"q{i}", "completed", tags=[tag("Common", category="cont")]) for i in range(4)]
    games += [_game(f"n{i}", "not_started", tags=[tag("Common" if i < 2 else "Other", category="cont")]) for i in range(8)]
    tags = compute_library_insights(games).theme_tags
    assert [t.name for t in tags] == ["Rare", "Common"]
    assert tags[0].lift > tags[1].lift


def test_estimate_backlog_time_paces_and_zero_safety():
    est_default = estimate_backlog_time(600, 0, 0, None)
    assert est_default.uses_user_pace is False
    assert est_default.minutes_per_week == 300.0
    assert est_default.unit == "weeks" and est_default.primary == 2

    # 近 28 天 7 天以上、最早 >= 14 天 -> 使用用户速度 (28h / 4 = 7h/week = 420m/week)
    est_user = estimate_backlog_time(4200, 28 * 3600, 10, 20)
    assert est_user.uses_user_pace is True
    assert est_user.minutes_per_week == 420.0
    assert est_user.unit == "months"

    est_zero = estimate_backlog_time(0, 0, 10, 20)
    assert est_zero.uses_user_pace is False
    assert est_zero.primary == 0
