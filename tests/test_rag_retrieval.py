from __future__ import annotations

import unittest

from api import data
from api.ml.retrieval import (
    RAG_VERSION,
    _detect_numeric_budget,
    offline_chat_reply,
    retrieval_public_sources,
    retrieval_to_prompt_block,
    retrieve_context,
)
from api.ml.similar_compat import EUR_TO_THB


class ScoutRagRetrievalTests(unittest.TestCase):
    def test_numeric_budget_parser_supports_currency_and_scale_variants(self) -> None:
        cases = {
            "budget €500k": (500_000.0, "EUR"),
            "งบ 500 พันยูโร": (500_000.0, "EUR"),
            "budget ฿20m": (20_000_000.0, "THB"),
            "งบ 20ล้านบาท": (20_000_000.0, "THB"),
        }

        for query, expected in cases.items():
            with self.subTest(query=query):
                self.assertEqual(_detect_numeric_budget(query), expected)

    def test_named_player_team_answer_is_grounded_and_focused(self) -> None:
        context = retrieve_context("Bissoli เหมาะกับ Buriram เพราะอะไร?")

        self.assertEqual(context["version"], RAG_VERSION)
        self.assertEqual(context["language"], "th")
        self.assertEqual(context["resolved_team_name"], "Buriram United")
        self.assertTrue(any("Bissoli" in row for row in context["named_players"]))
        self.assertEqual(context["top_players"], [])
        self.assertFalse(context["policy"]["uses_post_transfer_prediction"])
        self.assertFalse(context["policy"]["uses_financial_roi_prediction"])

        source_ids = [source["id"] for source in context["sources"]]
        self.assertEqual(len(source_ids), len(set(source_ids)))
        self.assertTrue(any(source["kind"] == "player" for source in context["sources"]))
        self.assertTrue(any(source["kind"] == "team" for source in context["sources"]))
        titles = [source["title"] for source in context["sources"]]
        self.assertIn("Tactical Requirement Fit V3.1 methodology", titles)
        self.assertNotIn("Compatibility V3 tactical-alignment methodology", titles)

        prompt = retrieval_to_prompt_block(context)
        self.assertIn("Do not use or mention legacy post-transfer model outputs", prompt)
        for source_id in source_ids:
            self.assertIn(f"[{source_id}]", prompt)

    def test_common_evidence_word_is_not_mistaken_for_player_name(self) -> None:
        context = retrieve_context(
            "Why does Bissoli fit Buriram United? Use the available evidence."
        )

        self.assertEqual(context["resolved_team_name"], "Buriram United")
        self.assertEqual(context["debug"]["named_player_count"], 1)
        self.assertTrue(any("Bissoli" in row for row in context["named_players"]))
        self.assertFalse(
            any("Evidence Makgopa" in row for row in context["named_players"])
        )

    def test_thai_alias_resolves_suphanat_without_stale_history(self) -> None:
        question = "ศุภานัทอยู่ทีมอะไร"
        context = retrieve_context(
            question,
            messages=[
                {"role": "user", "content": "Bissoli เหมาะกับ Buriram ไหม"},
                {"role": "assistant", "content": "คำตอบก่อนหน้า"},
                {"role": "user", "content": question},
            ],
        )

        player_sources = [
            source["title"]
            for source in context["sources"]
            if source["kind"] == "player"
        ]
        self.assertEqual(player_sources, ["Suphanat Mueanta"])
        self.assertEqual(context["debug"]["named_player_count"], 1)
        self.assertTrue(
            any(
                "Current club: Buriram United" in fact
                for record in context["evidence"]
                if record["kind"] == "player"
                for fact in record["facts"]
            )
        )

    def test_ronaldo_messi_comparison_resolves_only_canonical_players(self) -> None:
        question = "Ronaldo กับ Messi ใครโหดกว่ากัน"
        context = retrieve_context(
            question,
            messages=[
                {"role": "user", "content": "Suphanat อยู่ทีมอะไร"},
                {"role": "assistant", "content": "Suphanat อยู่ Buriram United"},
                {"role": "user", "content": question},
            ],
        )

        player_sources = [
            source["title"]
            for source in context["sources"]
            if source["kind"] == "player"
        ]
        self.assertEqual(player_sources, ["Cristiano Ronaldo", "Lionel Messi"])
        self.assertEqual(context["debug"]["named_player_count"], 2)
        self.assertNotIn("Suphanat Mueanta", player_sources)
        self.assertNotIn("Ronaldo Martínez", player_sources)
        self.assertNotIn("Ahmed Adel Messi", player_sources)

        prompt = retrieval_to_prompt_block(context)
        self.assertIn("compare like-for-like metrics only", prompt)
        self.assertIn("Do not declare one player universally better", prompt)

    def test_thai_ronaldo_messi_aliases_resolve_both_players(self) -> None:
        context = retrieve_context("โรนัลโด้โหดกว่าเมสซี่มั้ย")

        player_sources = [
            source["title"]
            for source in context["sources"]
            if source["kind"] == "player"
        ]
        self.assertEqual(player_sources, ["Cristiano Ronaldo", "Lionel Messi"])

    def test_thai_total_goals_intent_uses_snapshot_total_not_g90(self) -> None:
        question = "Messi ยิงไปกี่ลูกแล้ว"
        context = retrieve_context(question)

        self.assertEqual(context["requested_metrics"], ["total_goals"])
        self.assertEqual(context["debug"]["named_player_count"], 1)
        answers = context["requested_stat_answers"]
        self.assertEqual(len(answers), 1)
        self.assertEqual(answers[0]["player_name"], "Lionel Messi")
        self.assertEqual(answers[0]["values"]["total_goals"], 12.0)

        player_record = next(
            record
            for record in context["evidence"]
            if record["kind"] == "player"
        )
        self.assertIn(
            "Snapshot season totals: goals 12 | assists 7 | matches 14 | starts 14 | minutes 1,243",
            player_record["facts"],
        )

        prompt = retrieval_to_prompt_block(context)
        self.assertIn("snapshot season-total goals", prompt)
        self.assertIn("Never substitute G/90", prompt)

        reply = offline_chat_reply([{"role": "user", "content": question}], context)
        self.assertIn("12 ประตูรวม", reply)
        self.assertIn("2026", reply)
        self.assertIn("ไม่ใช่ค่า G/90", reply)

    def test_explicit_per90_intent_remains_rate_based(self) -> None:
        question = "Messi มี G/90 และ A/90 เท่าไร"
        context = retrieve_context(question)

        self.assertEqual(
            context["requested_metrics"],
            ["goals_per90", "assists_per90"],
        )
        reply = offline_chat_reply([{"role": "user", "content": question}], context)
        self.assertIn("G/90 0.87", reply)
        self.assertIn("A/90 0.51", reply)

    def test_mixed_thai_total_stats_and_minutes_are_answered_directly(self) -> None:
        question = "Messi ยิงกี่ลูก แอสซิสต์กี่ครั้ง และลงกี่นาที"
        context = retrieve_context(question)

        self.assertEqual(
            context["requested_metrics"],
            ["total_goals", "total_assists", "minutes"],
        )
        reply = offline_chat_reply([{"role": "user", "content": question}], context)
        self.assertIn("12 ประตูรวม", reply)
        self.assertIn("7 แอสซิสต์รวม", reply)
        self.assertIn("1,243 นาที", reply)

    def test_mixed_total_and_per90_intents_bind_to_the_correct_metric(self) -> None:
        context = retrieve_context("Messi ยิงรวมกี่ลูก และ A/90 เท่าไร")

        self.assertEqual(
            context["requested_metrics"],
            ["total_goals", "assists_per90"],
        )
        answer = context["requested_stat_answers"][0]["values"]
        self.assertEqual(answer["total_goals"], 12.0)
        self.assertAlmostEqual(answer["assists_per90"], 0.5068382944489139)

    def test_missing_total_stat_abstains_instead_of_deriving_from_rate(self) -> None:
        question = "Achita Nawathit ยิงไปกี่ลูกแล้ว"
        context = retrieve_context(question)

        self.assertEqual(context["requested_metrics"], ["total_goals"])
        self.assertIsNone(
            context["requested_stat_answers"][0]["values"]["total_goals"]
        )
        reply = offline_chat_reply([{"role": "user", "content": question}], context)
        self.assertIn("ไม่มีข้อมูลจำนวนประตูรวมใน snapshot", reply)
        self.assertNotIn("— ประตูรวม", reply)
        self.assertIn("never derive a total", retrieval_to_prompt_block(context))

    def test_stat_intent_avoids_shots_aerials_and_generic_game_wording(self) -> None:
        questions = (
            "Messi ยิงตรงกรอบเท่าไร",
            "Messi ชนะลูกกลางอากาศกี่ครั้ง",
            "Buriram มีเกมรุกเท่าไร",
        )
        for question in questions:
            with self.subTest(question=question):
                self.assertEqual(retrieve_context(question)["requested_metrics"], [])

    def test_unknown_player_total_question_does_not_return_unrelated_candidates(self) -> None:
        context = retrieve_context("Somchai Jaidee ยิงไปกี่ลูกแล้ว")

        self.assertEqual(context["requested_metrics"], ["total_goals"])
        self.assertEqual(context["debug"]["named_player_count"], 0)
        self.assertEqual(context["requested_stat_answers"], [])
        self.assertEqual(context["top_players"], [])
        self.assertFalse(
            any(source["kind"] == "candidate" for source in context["sources"])
        )
        self.assertIn(
            "Abstain instead of answering with unrelated candidates",
            retrieval_to_prompt_block(context),
        )

    def test_total_and_per90_comparison_can_have_different_leaders(self) -> None:
        total_context = retrieve_context(
            "Bissoli กับ Kylian Mbappé ใครยิงประตูรวมมากกว่า"
        )
        totals = {
            row["player_name"]: row["values"]["total_goals"]
            for row in total_context["requested_stat_answers"]
        }
        self.assertEqual(totals["Bissoli"], 23.0)
        self.assertEqual(totals["Kylian Mbappé"], 25.0)

        rate_context = retrieve_context(
            "Bissoli กับ Kylian Mbappé ใครมี G/90 สูงกว่า"
        )
        rates = {
            row["player_name"]: row["values"]["goals_per90"]
            for row in rate_context["requested_stat_answers"]
        }
        self.assertGreater(rates["Bissoli"], rates["Kylian Mbappé"])

    def test_explicit_ronaldo_martinez_is_not_rewritten_as_cristiano(self) -> None:
        context = retrieve_context("Ronaldo Martinez เทียบกับ Messi")

        player_sources = [
            source["title"]
            for source in context["sources"]
            if source["kind"] == "player"
        ]
        self.assertEqual(player_sources, ["Ronaldo Martínez", "Lionel Messi"])

    def test_follow_up_pronoun_uses_only_the_latest_named_turn(self) -> None:
        question = "แล้วเขาอยู่ทีมอะไร"
        context = retrieve_context(
            question,
            messages=[
                {"role": "user", "content": "Bissoli เหมาะกับ Buriram ไหม"},
                {"role": "assistant", "content": "คำตอบแรก"},
                {"role": "user", "content": "Suphanat มีสไตล์แบบไหน"},
                {"role": "assistant", "content": "คำตอบล่าสุด"},
                {"role": "user", "content": question},
            ],
        )

        player_sources = [
            source["title"]
            for source in context["sources"]
            if source["kind"] == "player"
        ]
        self.assertEqual(player_sources, ["Suphanat Mueanta"])

    def test_thai_candidate_retrieval_respects_role_quota_and_current_team(self) -> None:
        team = data.get_team("buriram-united")
        self.assertIsNotNone(team)
        context = retrieve_context("หากองหน้าคนไทยที่เหมาะกับทีมนี้", team=team)

        self.assertEqual(context["positions_detected"], ["ST"])
        self.assertEqual(context["quota_detected"], "thai")
        candidates = [source for source in context["sources"] if source["kind"] == "candidate"]
        self.assertGreater(len(candidates), 0)
        for source in candidates:
            player_id = str(source["href"]).rsplit("/", 1)[-1]
            player = data.get_player(player_id)
            self.assertIsNotNone(player)
            assert player is not None
            self.assertEqual(str(player.get("quota_status")).casefold(), "thai")
            current_teams = {
                str(player.get(key) or "").strip().casefold()
                for key in ("profile_current_team", "new_team", "old_club")
            }
            self.assertNotIn("buriram united", current_teams)

    def test_similarity_question_returns_v3_method_and_clickable_evidence(self) -> None:
        context = retrieve_context("นักเตะที่สไตล์คล้าย Bissoli มีใครบ้าง?")

        titles = [source["title"] for source in context["sources"]]
        self.assertIn("Learned Similarity V3 methodology", titles)
        similar = [source for source in context["sources"] if source["kind"] == "similar-player"]
        self.assertGreaterEqual(len(similar), 3)
        self.assertTrue(all(source["href"].startswith("/players/") for source in similar))
        self.assertTrue(all("Learned Similarity V3" in row for row in context["top_players"]))

        public = retrieval_public_sources(context)
        self.assertEqual(public, context["sources"])
        self.assertIsNot(public, context["sources"])

    def test_thai_replacement_phrase_retrieves_ranked_alternatives(self) -> None:
        team = data.get_team("buriram-united")
        self.assertIsNotNone(team)
        context = retrieve_context(
            "Suphanat จะย้ายทีมไป ต้องการหาแทนเขาในตำแหน่ง RW "
            "ขอไม่แพงมากแต่มีประสิทธิภาพไม่ด้อยเยอะ",
            team=team,
        )

        similar = [
            source
            for source in context["sources"]
            if source["kind"] == "similar-player"
        ]
        self.assertGreaterEqual(len(similar), 3)
        self.assertGreaterEqual(len(context["top_players"]), 3)
        self.assertTrue(
            all("Suphanat Mueanta" not in source["title"] for source in similar)
        )
        budget_sources = [
            source
            for source in context["sources"]
            if source["kind"] == "budget-screen"
        ]
        self.assertEqual(len(budget_sources), 1)
        target = data.get_player("suphanat-mueanta")
        self.assertIsNotNone(target)
        assert target is not None
        ceiling = float(target["market_value_eur"])
        for source in similar:
            candidate_id = str(source["href"]).rsplit("/", 1)[-1]
            candidate = data.get_player(candidate_id)
            self.assertIsNotNone(candidate)
            assert candidate is not None
            self.assertLessEqual(float(candidate["market_value_eur"]), ceiling)
        self.assertIn(
            "Learned Similarity V3 methodology",
            [source["title"] for source in context["sources"]],
        )

    def test_explicit_eur_budget_is_applied_before_similarity_top_k(self) -> None:
        ceiling_eur = 500_000.0
        context = retrieve_context(
            "Find players similar to Suphanat Mueanta with a budget of EUR 500,000"
        )

        self.assertEqual(
            context["budget_detected"],
            {"amount": ceiling_eur, "currency": "EUR"},
        )
        budget_sources = [
            source
            for source in context["sources"]
            if source["kind"] == "budget-screen"
        ]
        self.assertEqual(len(budget_sources), 1)
        self.assertEqual(
            budget_sources[0]["description"],
            "Explicit numeric budget ceiling extracted from the question",
        )
        budget_evidence = [
            record
            for record in context["evidence"]
            if record["kind"] == "budget-screen"
        ]
        self.assertEqual(len(budget_evidence), 1)
        self.assertIn("EUR 500,000", budget_evidence[0]["facts"][0])

        similar = [
            source
            for source in context["sources"]
            if source["kind"] == "similar-player"
        ]
        self.assertTrue(similar)
        for source in similar:
            candidate_id = str(source["href"]).rsplit("/", 1)[-1]
            candidate = data.get_player(candidate_id)
            self.assertIsNotNone(candidate)
            assert candidate is not None
            self.assertLessEqual(float(candidate["market_value_eur"]), ceiling_eur)

    def test_explicit_thb_million_budget_is_converted_and_applied(self) -> None:
        ceiling_thb = 20_000_000.0
        context = retrieve_context(
            "หาตัวแทน Suphanat Mueanta ภายใต้งบ THB 20 ล้านบาท"
        )

        self.assertEqual(
            context["budget_detected"],
            {"amount": ceiling_thb, "currency": "THB"},
        )
        budget_evidence = [
            record
            for record in context["evidence"]
            if record["kind"] == "budget-screen"
        ]
        self.assertEqual(len(budget_evidence), 1)
        self.assertIn("THB 20,000,000", budget_evidence[0]["facts"][0])

        ceiling_eur = ceiling_thb / EUR_TO_THB
        similar = [
            source
            for source in context["sources"]
            if source["kind"] == "similar-player"
        ]
        self.assertTrue(similar)
        for source in similar:
            candidate_id = str(source["href"]).rsplit("/", 1)[-1]
            candidate = data.get_player(candidate_id)
            self.assertIsNotNone(candidate)
            assert candidate is not None
            self.assertLessEqual(float(candidate["market_value_eur"]), ceiling_eur)

    def test_bare_age_and_season_numbers_are_not_treated_as_a_budget(self) -> None:
        context = retrieve_context(
            "Cristiano Ronaldo อายุ 41 ปี ฤดูกาล 2025-2026 "
            "มีนักเตะที่คล้ายกันไหม"
        )

        self.assertIsNone(context["budget_detected"])
        self.assertFalse(
            any(record["kind"] == "budget-screen" for record in context["evidence"])
        )

    def test_methodology_only_question_does_not_return_player_rankings(self) -> None:
        question = "Learned Similarity V3 คำนวณอย่างไร?"
        context = retrieve_context(question)

        self.assertEqual(context["named_players"], [])
        self.assertEqual(context["top_players"], [])
        self.assertEqual(
            [source["title"] for source in context["sources"]],
            ["Learned Similarity V3 methodology"],
        )
        reply = offline_chat_reply([{"role": "user", "content": question}], context)
        self.assertIn("logistic-regression", reply)
        self.assertIn("23", reply)
        self.assertIn("[S1]", reply)


if __name__ == "__main__":
    unittest.main()
