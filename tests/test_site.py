"""Checks that the shared page stays free of personal plans."""

from pathlib import Path
import tempfile
import unittest

from scripts.reinvent import ValidationError, check_schedule
from scripts.site import (build_personal, build_shared, build_whats_new, load_aws_icons, meters, merge_guides,
                          pick_icon, validate_guide)
from tests.test_reinvent import catalog, item, schedule, session


def events(**overrides):
    entry = {
        "id": "expo", "title": "Welcome reception", "title_ja": "ウェルカム",
        "category": "reception", "date": "2026-11-30",
        "starts_at": "2026-11-30T16:00:00-08:00", "ends_at": "2026-11-30T19:00:00-08:00",
        "venue": "Venetian", "registration": "none", "url": "https://example.com/agenda",
        "checked_on": "2026-10-07", "note_ja": "A101 のあとに行く", "public_note_ja": "誰でも参加可",
        "intent": "maybe",
    }
    entry.update(overrides)
    return {"schema_version": 1, "checked_on": "2026-10-07", "timezone": "America/Los_Angeles",
            "sources": [{"id": "agenda", "url": "https://example.com/agenda", "label_ja": "Agenda"}],
            "events": [entry]}


def guide(**overrides):
    result = {
        "checked_on": "2026-10-07",
        "venues": [{"id": "venetian", "name": "The Venetian", "aliases": ["Venetian"], "role_ja": "基調講演", "lat": 36.12, "lon": -115.17,
                    "year": 2026, "source": "https://example.com/venues"},
                   {"id": "mgm", "name": "MGM Grand", "role_ja": "セッション", "lat": 36.10, "lon": -115.17,
                    "year": 2025, "source": "https://example.com/venues"}],
        "transport": [], "walk_times": [],
        "tips": [{"id": "shoes", "category": "持ち物・服装", "title_ja": "歩きやすい靴<b>",
                  "body_ja": "一日に長く歩く。", "year": 2025, "sources": ["https://example.com/blog"]}],
        "links": [],
    }
    result.update(overrides)
    return result


class SharedPageTests(unittest.TestCase):
    def test_shared_page_omits_personal_notes_and_intents(self):
        html = build_shared(events(), guide(), "2026-10-07")
        self.assertIn("誰でも参加可", html)
        self.assertNotIn("A101", html)
        self.assertNotIn("検討", html)

    def test_tables_carry_column_labels_for_phone_cards(self):
        html = build_shared(events(public_note_ja=None), guide(), "2026-10-07")
        self.assertIn('<table class="stack"><tr class="hd"><th>時間</th>', html)
        self.assertIn('<td class="tm" data-l="時間">16:00–19:00</td>', html)
        self.assertIn('<td class="nil" data-l="メモ">—</td>', html)
        self.assertIn('<nav class="days"><a href="#d-2026-11-30">11/30 月</a></nav>', html)
        self.assertIn('<h3 id="d-2026-11-30">', html)

    def test_tip_categories_fold(self):
        html = build_shared(events(), guide(), "2026-10-07")
        self.assertIn('<details class="cat" id="tip-0"><summary>持ち物・服装<span class="n">1件</span></summary>', html)

    def test_text_is_escaped_and_no_script(self):
        html = build_shared(events(), guide(), "2026-10-07")
        self.assertIn("歩きやすい靴&lt;b&gt;", html)
        self.assertNotIn("<script", html)
        self.assertIn("script-src 'none'", html)

    def test_guide_entries_need_sources(self):
        broken = guide(tips=[{"id": "x", "category": "移動", "title_ja": "t", "body_ja": "b", "sources": []}])
        with self.assertRaises(ValidationError):
            validate_guide(broken)
        with self.assertRaises(ValidationError):
            validate_guide(guide(tips=[{"id": "x", "category": "不明", "title_ja": "t", "body_ja": "b",
                                        "sources": ["https://example.com"]}]))

    def test_private_overlay_is_appended_and_marked(self):
        overlay = {"checked_on": "2026-10-07", "tips": [
            {"id": "pen", "category": "出入国・乗り継ぎ", "title_ja": "ペンを持つ", "body_ja": "書類用。",
             "year": 2025, "origin": "handover", "sources": []}]}
        merged = merge_guides(guide(), overlay)
        self.assertEqual(len(merged["tips"]), 2)
        html = build_shared(events(), merged, "2026-10-07")
        self.assertIn("社内の引き継ぎ", html)
        self.assertIn("ペンを持つ", html)

    def test_map_links_venues_to_google_maps_and_is_to_scale(self):
        html = build_shared(events(), guide(), "2026-10-07")
        self.assertIn("https://www.google.com/maps/search/?api=1&amp;query=The+Venetian%2C+Las+Vegas%2C+NV", html)
        self.assertIn("500m", html)
        a, b = guide()["venues"]
        self.assertAlmostEqual(meters(a, b), 2211, delta=10)  # 0.02 deg latitude

    def test_monorail_estimate_and_station_links(self):
        stations = [{"id": "s1", "kind": "monorail", "name": "North", "lat": 36.12, "lon": -115.168, "source": "https://example.com/m"},
                    {"id": "s2", "kind": "monorail", "name": "South", "lat": 36.10, "lon": -115.168, "source": "https://example.com/m"}]
        line = {"stations": ["s1", "s2"], "minutes": [5], "headway_min": 4, "headway_max": 8,
                "year": 2026, "source": "https://example.com/m"}
        html = build_shared(events(), guide(map_points=stations, monorail=line), "2026-10-07")
        self.assertIn("North駅→South駅", html)
        self.assertIn("query=North+Station%2C+Las+Vegas+Monorail", html)
        self.assertIn("路線・所要は未公表", html)
        self.assertIn('class="stn-tag"', html)
        self.assertIn(">North駅</text>", html)

    def test_map_draws_streets_rail_and_landmarks_inside_the_frame(self):
        osm = "https://www.openstreetmap.org/"
        streets = [{"id": "strip", "name": "Las Vegas Blvd", "kind": "strip", "points": [[36.09, -115.172], [36.13, -115.170]], "source": osm},
                   {"id": "fl", "name": "Flamingo Rd", "kind": "street", "points": [[36.115, -115.19], [36.115, -115.15]], "source": osm},
                   {"id": "i15", "name": "I-15", "kind": "freeway", "points": [[36.09, -115.18], [36.13, -115.178]], "source": osm},
                   {"id": "mono", "name": "Monorail", "kind": "monorail", "points": [[36.10, -115.168], [36.12, -115.168]], "source": osm}]
        points = [{"id": "sphere", "kind": "landmark", "name": "Sphere", "icon": "sphere", "lat": 36.121, "lon": -115.162, "source": osm},
                  {"id": "far", "kind": "landmark", "name": "Far Away", "lat": 36.20, "lon": -115.17, "source": osm}]
        frame = {"north": 36.13, "south": 36.095, "west": -115.185, "east": -115.155}
        html = build_shared(events(), guide(map_streets=streets, map_points=points, map_frame=frame), "2026-10-07")
        self.assertIn('class="strip"', html)
        self.assertIn(">Flamingo Rd</text>", html)
        self.assertIn('class="shield"', html)
        self.assertIn('class="rail"', html)
        self.assertIn(">Sphere</text>", html)
        self.assertNotIn("Far Away", html)
        self.assertIn("© OpenStreetMap contributors", html)

    def test_map_streets_need_points_and_a_source(self):
        bad = [{"id": "x", "name": "X", "kind": "street", "points": [[36.1, -115.1]], "source": "https://www.openstreetmap.org/"}]
        with self.assertRaises(ValidationError):
            validate_guide(guide(map_streets=bad))
        with self.assertRaises(ValidationError):
            validate_guide(guide(map_streets=[dict(bad[0], points=[[36.1, -115.1], [36.2, -115.1]], kind="river")]))
        with self.assertRaises(ValidationError):
            validate_guide(guide(map_streets=[dict(bad[0], points=[[36.1, -115.1], [36.2, -115.1]], label_dy='0" onload="x')]))

    def test_map_embeds_walking_legs_and_time_board_below(self):
        g = guide(map_legs=[{"from": "venetian", "to": "mgm"}], map_board={"to": "mgm"})
        html = build_shared(events(), g, "2026-10-07")
        self.assertIn('class="leg"', html)
        self.assertIn("徒歩38分", html)
        self.assertIn("MGM Grandまで", html)
        self.assertGreater(html.index("MGM Grandまで"), html.index("</svg>"))
        self.assertIn('<table class="board">', html)


    def test_place_names_render_as_linked_stickers(self):
        g = guide(places=[{"name": "Harrah's", "kind": "hotel", "maps_query": "Harrah's Las Vegas"}],
                  tips=[{"id": "x", "category": "食事", "title_ja": "朝食", "year": 2025, "sources": ["https://example.com"],
                         "body_ja": "Harrah's泊でもThe Venetianで食べた。<i>"}])
        html = build_shared(events(), g, "2026-10-07")
        self.assertIn('class="pl pl-v" href="https://www.google.com/maps/search/?api=1&amp;query=The+Venetian%2C+Las+Vegas%2C+NV"', html)
        self.assertIn(">Harrah&#x27;s</a>泊でも", html)
        self.assertIn("&lt;i&gt;", html)

    def test_each_venue_gets_its_own_color(self):
        g = guide()
        g["venues"][0]["color"] = "amber"
        html = build_shared(events(), g, "2026-10-07")
        self.assertIn('class="pl pl-v c-amber"', html)
        self.assertIn('<a class="c-amber" href=', html)
        self.assertIn(".c-amber{--pbg:", html)

    def test_pages_are_always_light(self):
        pages = [build_shared(events(), guide(), "2026-10-07"),
                 build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                                "https://example.com/shared", "2026-10-07T14:00:00+09:00", "2026-10-07")]
        for html in pages:
            self.assertNotIn("prefers-color-scheme", html)
            self.assertIn("color-scheme:light", html)


    def test_private_stay_drives_hotel_section_and_board(self):
        overlay = {"checked_on": "2026-10-07", "stay": {"venue": "mgm", "points_ja": ["朝食はMGM Grandで済ませる。"]}}
        merged = merge_guides(guide(map_board={"to": "mgm"}), overlay)
        html = build_shared(events(), merged, "2026-10-07")
        self.assertIn("宿泊先", html)
        self.assertIn("MGM Grand（宿泊先）から", html)
        self.assertIn("朝食は<a class=", html)
        self.assertNotIn("宿泊先", build_shared(events(), guide(), "2026-10-07"))


    def test_official_badge_needs_aws_sources(self):
        g = guide(tips=[{"id": "a", "category": "食事", "title_ja": "公式", "body_ja": "x", "year": 2026,
                         "sources": ["https://aws.amazon.com/events/reinvent/faqs/"]},
                        {"id": "b", "category": "食事", "title_ja": "記事", "body_ja": "y", "year": 2026,
                         "sources": ["https://news.example.com/a"]}])
        html = build_shared(events(), g, "2026-10-07")
        self.assertEqual(html.count("2026公式"), 1)
        self.assertIn("2026年の情報", html)


class PersonalPageTests(unittest.TestCase):
    def test_review_flag_and_shared_link(self):
        reviewed = dict(item("A101", "reserved"), review_ja="イベント次第でキャンセル")
        html = build_personal(catalog(session()), events(), schedule(reviewed),
                              "https://example.com/shared", "2026-10-07T14:00:00+09:00", "2026-10-07")
        self.assertIn("見直し中", html)
        self.assertIn("イベント次第でキャンセル", html)
        self.assertIn('href="https://example.com/shared"', html)
        self.assertIn("A101 のあとに行く", html)

    def test_personal_page_venues_are_stickers(self):
        html = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                              "https://example.com/shared", "2026-10-07T14:00:00+09:00", "2026-10-07", guide())
        self.assertIn('class="pl pl-v"', html)
        self.assertIn('>Venetian</a>', html)

    def test_personal_page_names_the_room_under_the_venue(self):
        room = session(room="Venetian | Level 3 | Lido 3001A")
        html = build_personal(catalog(room), events(), schedule(item("A101", "reserved")),
                              "https://example.com/shared", "2026-10-07T14:00:00+09:00", "2026-10-07", guide())
        self.assertIn('>Venetian</a><br><span class="room">Level 3 · Lido 3001A</span>', html)

    def test_room_keeps_its_own_building_when_it_differs_from_the_venue(self):
        room = session(room="Palazzo | Level 5 | Toscana 3701")
        html = build_personal(catalog(room), events(), schedule(item("A101", "reserved")),
                              "https://example.com/shared", "2026-10-07T14:00:00+09:00", "2026-10-07", guide())
        self.assertIn('<span class="room">Palazzo · Level 5 · Toscana 3701</span>', html)

    def test_private_plans_show_only_on_personal_page(self):
        plan = {"title_ja": "招待パーティー", "starts_at": "2026-12-02T19:00:00-08:00",
                "ends_at": "2026-12-02T21:00:00-08:00", "venue": "Example Hall", "note_ja": "申込済み"}
        merged = merge_guides(guide(), {"checked_on": "2026-10-07", "plans": [plan]})
        html = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07", merged)
        self.assertIn("招待パーティー", html)
        self.assertIn("申込済み", html)
        self.assertIn("非公開", html)
        self.assertNotIn("招待パーティー", build_shared(events(), merged, "2026-10-07"))

    def test_shared_flag_puts_a_plan_on_both_pages_without_its_private_note(self):
        show = {"kind": "show", "shared": True, "title_ja": "O（シルク・ドゥ・ソレイユ）", "url": "https://example.com/o",
                "starts_at": "2026-11-29T21:00:00-08:00", "ends_at": "2026-11-29T22:30:00-08:00", "venue": "Bellagio",
                "note_ja": "チケット未購入", "public_note_ja": "開場は30分前"}
        merged = merge_guides(guide(), {"checked_on": "2026-10-07", "plans": [show]})
        shared = build_shared(events(), merged, "2026-10-07")
        self.assertIn("O（シルク・ドゥ・ソレイユ）", shared)
        self.assertIn("開場は30分前", shared)
        self.assertIn("ショー", shared)
        self.assertIn('id="d-2026-11-29"', shared)
        self.assertNotIn("チケット未購入", shared)
        personal = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                                  None, "2026-10-07T14:00:00+09:00", "2026-10-07", merged)
        self.assertIn("チケット未購入", personal)
        self.assertIn("ショー", personal)

    def test_meal_plans_get_their_own_badge(self):
        meal = {"kind": "meal", "title_ja": "昼食", "starts_at": "2026-11-30T12:00:00-08:00",
                "ends_at": "2026-11-30T13:00:00-08:00", "venue": "Venetian"}
        merged = merge_guides(guide(), {"checked_on": "2026-10-07", "plans": [meal]})
        html = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07", merged)
        self.assertIn('<span class="badge b-meal">食事</span> 昼食', html)
        self.assertIn('data-l="状態">目安</td>', html)

    def test_booked_shared_meal_reads_booked_on_both_pages(self):
        meal = {"kind": "meal", "shared": True, "booked": True, "title_ja": "夕食：Mon Ami Gabi",
                "starts_at": "2026-11-29T19:00:00-08:00", "ends_at": "2026-11-29T20:15:00-08:00",
                "venue": "Paris Las Vegas", "note_ja": "予約番号 123", "public_note_ja": "Oの前に"}
        merged = merge_guides(guide(), {"checked_on": "2026-10-07", "plans": [meal]})
        shared = build_shared(events(), merged, "2026-10-07")
        self.assertIn("夕食：Mon Ami Gabi", shared)
        self.assertIn("「食事」の行は", shared)
        self.assertIn(">予約済み</td>", shared)
        self.assertNotIn("チケット要", shared)
        self.assertNotIn("予約番号", shared)
        personal = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                                  None, "2026-10-07T14:00:00+09:00", "2026-10-07", merged)
        self.assertIn('data-l="状態">予約済み</td>', personal)
        self.assertIn("予約番号 123", personal)

    def test_travel_plans_get_their_own_badge(self):
        trip = {"kind": "travel", "title_ja": "ラスベガス着", "starts_at": "2026-11-28T16:25:00-08:00", "venue": "LAS"}
        merged = merge_guides(guide(), {"checked_on": "2026-10-07", "plans": [trip]})
        html = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07", merged)
        self.assertIn('<span class="badge b-trip">移動</span> ラスベガス着', html)
        self.assertIn('data-l="状態">確定</td>', html)

    def test_private_plans_need_title_and_times(self):
        with self.assertRaises(ValidationError):
            merge_guides(guide(), {"checked_on": "2026-10-07", "plans": [{"title_ja": "x", "starts_at": "nope"}]})

    def test_prep_tasks_list_before_the_days_and_badge_the_session(self):
        prep = [{"task_ja": "ドキュメントを読む<b>", "done": True}, {"task_ja": "質問を書く", "done": False}]
        html = build_personal(catalog(session()), events(), schedule(dict(item("A101", "reserved"), prep=prep)),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07 10:00 JST")
        self.assertIn('<h2 id="prep">予習</h2>', html)
        self.assertIn("ドキュメントを読む&lt;b&gt;", html)
        self.assertIn('<li class="done">', html)
        self.assertIn("54日", html)
        self.assertIn('<a class="badge b-prep" href="#prep-A101">予習 1/2</a>', html)
        self.assertLess(html.index('id="prep"'), html.index("11/30（月）"))

    def test_finished_prep_shows_as_done(self):
        prep = [{"task_ja": "読む", "done": True}]
        html = build_personal(catalog(session()), events(), schedule(dict(item("A101", "reserved"), prep=prep)),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07")
        self.assertIn('href="#prep-A101">予習済み</a>', html)

    def test_no_prep_section_without_tasks(self):
        html = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07")
        self.assertNotIn('id="prep"', html)

    def test_prep_plans_get_their_own_badge(self):
        block = {"kind": "prep", "title_ja": "翌日のハンズオンを見直す", "starts_at": "2026-11-29T21:00:00-08:00",
                 "ends_at": "2026-11-29T21:30:00-08:00", "venue": "MGM Grand"}
        merged = merge_guides(guide(), {"checked_on": "2026-10-07", "plans": [block]})
        html = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07", merged)
        self.assertIn('<span class="badge b-prep">予習</span> 翌日のハンズオンを見直す', html)

    def test_prep_tasks_must_be_valid(self):
        for prep in ("読む", [{"task_ja": "", "done": False}], [{"task_ja": "読む", "done": "no"}],
                     [{"task_ja": "読む", "done": False, "url": 3}]):
            with self.assertRaises(ValidationError):
                check_schedule(catalog(session()), schedule(dict(item("A101", "reserved"), prep=prep)))

    def test_refresh_status_shows_on_personal_page_only(self):
        refresh = {"ran_at": "2026-10-11T06:30:00+09:00", "outcome": "changed", "summary_ja": "基調講演の時刻が出た<b>",
                   "changes_ja": ["12/2の基調講演を追加"], "api_ja": "カタログはまだ0件", "commit": "abc1234"}
        html = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07", refresh=refresh)
        self.assertIn("自動調査", html)
        self.assertIn("10/11 06:30", html)
        self.assertIn("基調講演の時刻が出た&lt;b&gt;", html)
        self.assertIn("<li>12/2の基調講演を追加</li>", html)
        self.assertIn("カタログはまだ0件", html)
        self.assertNotIn("自動調査", build_shared(events(), guide(), "2026-10-07"))

    def test_failed_refresh_is_flagged(self):
        refresh = {"ran_at": "2026-10-11T06:30:00+09:00", "outcome": "error", "summary_ja": "テストが失敗"}
        html = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07", refresh=refresh)
        self.assertIn('<span class="badge b-rev">要確認</span>', html)

    def test_whats_new_shows_on_personal_page_only(self):
        digest = {"updated_at": "2026-11-25T07:05:00+09:00", "items": [
            {"title": "Cognito CIMD<b>", "url": "https://example.com/cimd", "posted": "2026-11-19",
             "reviews": [{"project": "app-a", "verdict": "adopt (in progress)", "reason": "MCP sign-in <x>"}]},
            {"title": "Polly voice cloning", "url": "https://example.com/polly", "posted": "2026-11-19",
             "reviews": [{"project": "app-b", "verdict": "skip", "reason": "rights decision"}]},
        ]}
        html = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07", whats_new=digest)
        self.assertIn("最新の発表", html)
        self.assertIn('href="https://example.com/cimd"', html)
        self.assertIn("Cognito CIMD&lt;b&gt;", html)
        self.assertIn("MCP sign-in &lt;x&gt;", html)
        self.assertIn("app-a", html)
        self.assertLess(html.index("Cognito CIMD"), html.index("<details"))
        self.assertGreater(html.index("Polly voice cloning"), html.index("<details"))
        self.assertNotIn("最新の発表", build_shared(events(), guide(), "2026-10-07"))

    def test_whats_new_flags_urgent_cost_items(self):
        digest = {"updated_at": "2026-11-25T07:05:00+09:00", "items": [
            {"title": "WAF simplified pricing", "url": "https://example.com/waf", "posted": "2026-11-23",
             "reviews": [{"project": "app-c", "verdict": "adopt-now (COST, act before 2027-02-01)",
                          "reason": "many load balancers"}]}]}
        html = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07", whats_new=digest)
        self.assertIn('<span class="badge b-rev">要確認</span>', html)

    def test_whats_new_shows_trial_notes(self):
        digest = {"updated_at": "2026-11-25T07:05:00+09:00", "items": [
            {"title": "API security with WAF", "url": "https://example.com/api", "posted": "2026-11-23",
             "reviews": [{"project": "app-a", "verdict": "try", "reason": "staging"}],
             "trial_ja": "stagingで検出を1か月"}]}
        html = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07", whats_new=digest)
        self.assertIn("試したメモ", html)
        self.assertIn("stagingで検出を1か月", html)

    def test_no_whats_new_section_without_digest(self):
        html = build_personal(catalog(session()), events(), schedule(item("A101", "reserved")),
                              None, "2026-10-07T14:00:00+09:00", "2026-10-07")
        self.assertNotIn("最新の発表", html)

    def test_review_note_must_be_text(self):
        with self.assertRaises(ValidationError):
            check_schedule(catalog(session()), schedule(dict(item("A101", "reserved"), review_ja=3)))


WN = "https://aws.amazon.com/about-aws/whats-new/2026/12/"


def wn_items():
    return [
        {"id": "a", "title": "Amazon Aurora adds hybrid search", "url": WN + "aurora/", "posted": "2026-12-01T17:00:00Z"},
        {"id": "b", "title": "Amazon EC2 C9 instances are now available in Asia Pacific (Tokyo)", "url": WN + "c9/",
         "posted": "2026-12-01T18:00:00Z"},
        {"id": "c", "title": "AWS WAF adds bot rules <x>", "url": WN + "waf/", "posted": "2026-12-02T07:30:00Z"},
        {"id": "d", "title": "Old launch", "url": WN + "old/", "posted": "2026-11-10T00:00:00Z"},
    ]


def wn_digest():
    return {"updated_at": "2026-12-02T07:00:00", "items": [
        {"title": "Amazon Aurora adds hybrid search", "url": WN + "aurora/", "posted": "2026-12-01",
         "reviews": [{"project": "microfilm", "verdict": "try", "reason": "pg_bigm を置き換えられるか"},
                     {"project": "rekinavi", "verdict": "skip", "reason": "検索なし"}]}]}


class WhatsNewPageTest(unittest.TestCase):
    def test_groups_by_las_vegas_day_newest_first(self):
        html = build_whats_new(wn_items(), None, "2026-12-02 07:00 JST", since="2026-11-17")
        self.assertIn("12/1（火）", html)
        self.assertNotIn("12/2（水）", html)  # 07:30Z is 23:30 on 12/1 in Las Vegas
        self.assertLess(html.index("AWS WAF adds bot rules"), html.index("Amazon Aurora adds hybrid search"))
        self.assertIn("23:30", html)
        self.assertNotIn("Old launch", html)
        self.assertIn("&lt;x&gt;", html)
        self.assertIn(f'href="{WN}aurora/"', html)

    def test_folds_region_and_instance_news(self):
        html = build_whats_new(wn_items(), None, "2026-12-02 07:00 JST", since="2026-11-17")
        self.assertIn("リージョン・インスタンスの追加（1件）", html)
        self.assertGreater(html.index("Amazon EC2 C9"), html.index("リージョン・インスタンスの追加"))
        self.assertLess(html.index("Amazon Aurora adds hybrid search"), html.index("リージョン・インスタンスの追加"))

    def test_shows_project_verdicts_and_lists_actions_first(self):
        html = build_whats_new(wn_items(), wn_digest(), "2026-12-02 07:00 JST", since="2026-11-17")
        self.assertIn("microfilm 試す", html)
        self.assertIn("rekinavi 見送り", html)
        self.assertIn("pg_bigm を置き換えられるか", html)
        self.assertLess(html.index("プロジェクトで採用・試すもの"), html.index('<h3 id="d-2026-12-01"'))
        self.assertLess(html.index('href="#d-2026-12-01"'), html.index("プロジェクトで採用・試すもの"))

    def test_page_is_script_free(self):
        html = build_whats_new(wn_items(), wn_digest(), "2026-12-02 07:00 JST", since="2026-11-17")
        self.assertIn("script-src 'none'", html)
        self.assertNotIn("<script", html)


SVG = ('<?xml version="1.0" encoding="UTF-8"?>\n<svg width="80px" viewBox="0 0 80 80" xmlns="http://www.w3.org/2000/svg">\n'
       '    <title>Icon-Architecture/64/{name}</title>\n    <g id="x" fill="#ED7100"><rect width="80" height="80"></rect></g>\n</svg>')


def icon_dir(tmp: str) -> Path:
    """A miniature AWS Architecture Icons package."""
    root = Path(tmp)
    files = ["Architecture-Service-Icons_07312026/Arch_Compute/64/Arch_Amazon-EC2_64.svg",
             "Architecture-Service-Icons_07312026/Arch_Security-Identity/64/Arch_Amazon-Inspector_64.svg",
             "Architecture-Service-Icons_07312026/Arch_Databases/64/Arch_Amazon-Aurora_64.svg",
             "Architecture-Service-Icons_07312026/Arch_Storage/64/Arch_Amazon-Simple-Storage-Service_64.svg",
             "Architecture-Service-Icons_07312026/Arch_Artificial-Intelligence/64/Arch_Amazon-SageMaker_64.svg",
             "Architecture-Service-Icons_07312026/Arch_Media-Services/64/Arch_AWS-Elemental-Appliances-&-Software_64.svg",
             "Architecture-Service-Icons_07312026/Arch_Compute/32/Arch_Amazon-EC2_32.svg",
             "Category-Icons_07312026/Arch-Category_64/Arch-Category_Security-Identity_64.svg",
             "__MACOSX/Architecture-Service-Icons_07312026/Arch_Compute/64/._Arch_Amazon-EC2_64.svg"]
    for rel in files:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(SVG.format(name=path.stem), encoding="utf-8")
    return root


def tagged(title: str, *tags: str) -> dict:
    return {"title": title, "tags": [f"whats-new-v2#general-products#{t}" if "#" not in t else t for t in tags]}


class WhatsNewIconTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.icons = load_aws_icons(icon_dir(tmp.name))

    def test_loads_64px_service_and_category_icons_only(self):
        self.assertEqual(sorted(self.icons), ["amazon-aurora", "amazon-ec2", "amazon-inspector", "amazon-sagemaker",
                                              "amazon-simple-storage-service", "aws-elemental-appliances---software",
                                              "cat-security-identity"])

    def test_picks_the_service_named_first_in_the_title(self):
        item = tagged("Amazon Inspector now scans EC2 AMIs", "amazon-ec2", "amazon-inspector")
        self.assertEqual(pick_icon(item, self.icons), "amazon-inspector")
        item = tagged("EC2 AMIs can now be scanned through Amazon Inspector", "amazon-ec2", "amazon-inspector")
        self.assertEqual(pick_icon(item, self.icons), "amazon-ec2")

    def test_resolves_short_tag_names_and_sub_services(self):
        self.assertEqual(pick_icon(tagged("S3 adds a thing", "amazon-s3"), self.icons), "amazon-simple-storage-service")
        self.assertEqual(pick_icon(tagged("HyperPod adds a thing", "amazon-sagemaker-hyperpod"), self.icons),
                         "amazon-sagemaker")

    def test_falls_back_to_the_category_then_to_none(self):
        item = tagged("A partner thing", "whats-new-v2#marketing-marchitecture#security-identity-and-compliance")
        self.assertEqual(pick_icon(item, self.icons), "cat-security-identity")
        self.assertIsNone(pick_icon(tagged("Something new", "aws-unknown-thing"), self.icons))
        self.assertIsNone(pick_icon({"title": "No tags"}, self.icons))

    def test_reads_product_tags_from_the_global_namespace(self):
        item = tagged("Lambda adds a thing", "GLOBAL#aws-aws-products-and-services#amazon-inspector")
        self.assertEqual(pick_icon(item, self.icons), "amazon-inspector")

    def test_untagged_items_use_the_service_named_in_the_title(self):
        self.assertEqual(pick_icon({"title": "New Amazon SageMaker and Amazon EC2 features"}, self.icons), "amazon-sagemaker")
        self.assertIsNone(pick_icon({"title": "Amazon Polly adds voices"}, self.icons))

    def test_partner_news_uses_the_marketplace_icon(self):
        icons = dict(self.icons, **{"aws-marketplace_light": self.icons["amazon-ec2"]})
        item = tagged("Partner thing", "whats-new-v2#marketing-marchitecture#partner-network")
        self.assertEqual(pick_icon(item, icons), "aws-marketplace_light")

    def test_page_embeds_each_used_icon_once_as_a_data_url(self):
        items = wn_items() + [{"title": "Amazon Aurora adds a second thing", "url": WN + "aurora2/",
                               "posted": "2026-12-01T19:00:00Z"}]
        items[0]["tags"] = ["whats-new-v2#general-products#amazon-aurora"]
        html = build_whats_new(items, None, "2026-12-02 07:00 JST", since="2026-11-17", icons=self.icons)
        self.assertEqual(html.count(".i-amazon-aurora{background-image:url(\"data:image/svg+xml,"), 1)
        self.assertEqual(html.count('class="ic i-amazon-aurora" role="img" aria-label="Amazon Aurora"'), 2)
        self.assertEqual(html.count('class="ic i-amazon-ec2"'), 1)  # untagged: named in the title
        self.assertIn('<span class="ic" aria-hidden="true"></span>', html)  # no WAF icon in the package
        css = html[html.index(".i-amazon-aurora{"):]
        css = css[:css.index("}")]
        for raw in ("#", "<", ">", "<title>", "<?xml"):
            self.assertNotIn(raw, css.split(",", 1)[1])
        self.assertIn("%23ED7100", css)

    def test_rows_name_the_service_under_the_title(self):
        items = wn_items()
        items[0]["tags"] = ["whats-new-v2#general-products#amazon-aurora"]
        html = build_whats_new(items, None, "2026-12-02 07:00 JST", since="2026-11-17", icons=self.icons)
        row = html[html.index('aria-label="Amazon Aurora"'):]
        row = row[:row.index("</li>")]
        self.assertLess(row.index("Amazon Aurora adds hybrid search"), row.index("Amazon Aurora</span>"))

    def test_category_icons_carry_no_service_name(self):
        items = [{"title": "A partner thing", "url": WN + "p/", "posted": "2026-12-01T17:00:00Z",
                  "tags": ["whats-new-v2#marketing-marchitecture#security-identity-and-compliance"]}]
        html = build_whats_new(items, None, "2026-12-02 07:00 JST", since="2026-11-17", icons=self.icons)
        self.assertIn('aria-label="Security Identity"', html)
        self.assertNotIn("Security Identity</span>", html)


if __name__ == "__main__":
    unittest.main()
