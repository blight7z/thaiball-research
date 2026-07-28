from __future__ import annotations

import unittest

from api import data
from api.ml.retrieval import (
    RAG_VERSION,
    offline_chat_reply,
    retrieval_public_sources,
    retrieval_to_prompt_block,
    retrieve_context,
)


class ScoutRagRetrievalTests(unittest.TestCase):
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
