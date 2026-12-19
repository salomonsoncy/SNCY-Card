import random
import unittest
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase

from cards.engine import Card, GameState, build_deck, choose_ai_move
from cards.consumers import GameConsumer
from cards.rooms import RoomManager


def state_with(hands, top, color, draw_pile=None):
    game = GameState(
        names=[f"Player {index}" for index in range(len(hands))],
        rng=random.Random(12),
        hands=hands,
        draw_pile=draw_pile or [],
        discard_pile=[top],
        current_color=color,
    )
    return game


class BrandingTests(TestCase):
    def test_home_uses_linked_noki_logo_and_has_no_old_brand_text(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<title>NOKI — À vous de jouer</title>")
        self.assertContains(response, 'alt="NOKI"')
        self.assertContains(response, 'href="/"')
        self.assertNotContains(response, "SNCY")
        self.assertTrue(
            (
                Path(__file__).resolve().parent.parent
                / "static"
                / "cards"
                / "logo-noki.png"
            ).is_file()
        )


class DeckTests(unittest.TestCase):
    def test_deck_has_exact_109_cards_and_expected_composition(self):
        deck = build_deck(random.Random(4))
        self.assertEqual(len(deck), 109)
        self.assertEqual(sum(card.kind == "number" and card.value == 0 for card in deck), 4)
        self.assertEqual(sum(card.kind == "number" and card.value == 7 for card in deck), 8)
        self.assertEqual(sum(card.kind == "draw2" for card in deck), 8)
        self.assertEqual(sum(card.kind == "reverse" for card in deck), 8)
        self.assertEqual(sum(card.kind == "skip" for card in deck), 8)
        self.assertEqual(sum(card.kind == "wild" for card in deck), 4)
        self.assertEqual(sum(card.kind == "wild4" for card in deck), 4)
        self.assertEqual(sum(card.kind == "shuffle" for card in deck), 1)


class RulesTests(unittest.TestCase):
    def test_matching_color_number_or_action_is_legal(self):
        top = Card("top", "red", "number", 5)
        game = state_with(
            [[Card("same-color", "red", "number", 2), Card("same-number", "blue", "number", 5),
              Card("same-color-2", "green", "number", 7)], [Card("other", "blue", "number", 1)]],
            top, "red",
        )
        self.assertTrue(game.legal(game.hands[0][0]))
        self.assertTrue(game.legal(game.hands[0][1]))
        self.assertFalse(game.legal(game.hands[0][2]))

    def test_rejected_play_keeps_the_card_in_the_players_hand(self):
        card = Card("illegal", "blue", "number", 2)
        game = state_with([[card], [Card("other", "green", "number", 4)]],
                          Card("top", "red", "number", 5), "red")
        with self.assertRaisesRegex(ValueError, "ne peut pas être jouée"):
            game.play(0, card.id)
        self.assertEqual(game.hands[0], [card])

    def test_draw_two_draws_and_skips_without_stacking(self):
        draw2 = Card("d2", "red", "draw2")
        deck = [Card(f"draw-{index}", "blue", "number", index) for index in range(4)]
        game = state_with([[draw2], [Card("b", "yellow", "number", 4)], [Card("c", "green", "number", 8)]],
                          Card("top", "red", "number", 1), "red", deck)
        game.play(0, "d2")
        self.assertEqual(len(game.hands[1]), 3)
        self.assertEqual(game.current, 2)

    def test_reverse_is_skip_in_a_two_player_game(self):
        reverse = Card("reverse", "red", "reverse")
        game = state_with([[reverse, Card("spare", "yellow", "number", 2)],
                           [Card("opponent", "blue", "number", 5)]],
                          Card("top", "red", "number", 1), "red")
        game.play(0, "reverse")
        self.assertEqual(game.direction, -1)
        self.assertEqual(game.current, 0)

    def test_skip_skips_next_player(self):
        skip = Card("skip", "red", "skip")
        hands = [[skip, Card("spare", "yellow", "number", 2)],
                 [Card("one", "blue", "number", 5)],
                 [Card("two", "green", "number", 3)]]
        game = state_with(hands, Card("top", "red", "number", 1), "red")
        game.play(0, "skip")
        self.assertEqual(game.current, 2)

    def test_wild_sets_the_chosen_color(self):
        game = state_with([[Card("wild", None, "wild"), Card("blue", "blue", "number", 4)],
                           [Card("opponent", "yellow", "number", 7)]],
                          Card("top", "red", "number", 1), "red")
        game.play(0, "wild", "blue")
        self.assertEqual(game.current_color, "blue")
        self.assertEqual(game.current, 1)

    def test_shuffle_wild_redistributes_all_remaining_cards(self):
        shuffle = Card("shuffle", None, "shuffle")
        hands = [[shuffle, Card("a", "red", "number", 1), Card("b", "blue", "number", 2)],
                 [Card("c", "green", "number", 3)],
                 [Card("d", "yellow", "number", 4), Card("e", "red", "number", 5)]]
        game = state_with(hands, Card("top", "red", "number", 8), "red")
        game.play(0, "shuffle", "green")
        self.assertEqual([len(hand) for hand in game.hands], [2, 1, 2])
        self.assertEqual(sum(map(len, game.hands)), 5)
        self.assertEqual(game.current_color, "green")

    def test_wild_four_challenge_uses_hidden_hand_legality(self):
        wild4 = Card("w4", None, "wild4")
        red_card = Card("red-card", "red", "number", 4)
        target_hand = [Card("target", "yellow", "number", 3)]
        draw_pile = [Card(f"draw-{index}", "blue", "number", index) for index in range(10)]
        illegal = state_with([[wild4, red_card], target_hand.copy()], Card("top", "red", "number", 7), "red", draw_pile.copy())
        illegal.play(0, "w4", "blue")
        self.assertEqual(illegal.current, 1)
        self.assertTrue(illegal.challenge_wild4(1))
        self.assertEqual(len(illegal.hands[0]), 5)
        self.assertEqual(illegal.current, 1)

        legal = state_with([[wild4, Card("green", "green", "number", 2)], target_hand.copy()],
                           Card("top-2", "red", "number", 7), "red", draw_pile.copy())
        legal.play(0, "w4", "blue")
        self.assertFalse(legal.challenge_wild4(1))
        self.assertEqual(len(legal.hands[1]), 7)
        self.assertEqual(legal.current, 0)

    def test_missed_uno_can_be_called_for_two_cards(self):
        game = state_with([[Card("last", "red", "number", 2), Card("played", "red", "number", 1)],
                           [Card("reply", "yellow", "number", 7)]],
                          Card("top", "red", "number", 8), "red",
                          [Card("p1", "blue", "number", 3), Card("p2", "green", "number", 4)])
        game.play(0, "played")
        self.assertEqual(game.uno_pending, 0)
        game.call_uno(1)
        self.assertEqual(len(game.hands[0]), 3)
        self.assertIsNone(game.uno_pending)

    def test_snc_y_announcement_is_validated_and_public(self):
        game = state_with(
            [[Card("last", "red", "number", 2), Card("played", "red", "number", 1)],
             [Card("reply", "yellow", "number", 7)]],
            Card("top", "red", "number", 8), "red",
        )
        game.play(0, "played")
        self.assertTrue(game.player_view(0)["uno_announce_required"])
        self.assertFalse(game.player_view(1)["uno_announce_required"])
        game.announce_uno(0)
        self.assertIsNone(game.uno_pending)
        self.assertFalse(game.player_view(0)["uno_announce_required"])
        self.assertIn("Player 0 annonce NOKI !", game.player_view(1)["history"])
        with self.assertRaisesRegex(ValueError, "une seule carte non annoncée"):
            game.announce_uno(0)

    def test_unannounced_player_draws_two_when_next_player_plays(self):
        game = state_with(
            [[Card("last", "red", "number", 2), Card("offender-play", "red", "number", 1)],
             [Card("next-play", "red", "number", 4), Card("spare", "blue", "number", 7)]],
            Card("top", "red", "number", 8), "red",
            [Card(f"draw-{index}", "yellow", "number", index) for index in range(4)],
        )
        game.play(0, "offender-play")
        game.play(1, "next-play")
        self.assertEqual(len(game.hands[0]), 3)
        self.assertEqual(game.uno_pending, 1)
        self.assertIn("Player 0 pioche 2 cartes pour oubli de NOKI !", game.history)

    def test_unannounced_player_draws_two_when_next_player_draws(self):
        game = state_with(
            [[Card("last", "red", "number", 2), Card("offender-play", "red", "number", 1)],
             [Card("held", "blue", "number", 7)]],
            Card("top", "red", "number", 8), "red",
            [Card("target-draw", "yellow", "number", 3),
             Card("penalty-1", "green", "number", 4),
             Card("penalty-2", "blue", "number", 5)],
        )
        game.play(0, "offender-play")
        game.draw(1)
        self.assertEqual(len(game.hands[0]), 3)
        self.assertEqual(len(game.hands[1]), 2)
        self.assertIn("Player 0 pioche 2 cartes pour oubli de NOKI !", game.history)

    def test_announcement_is_required_again_after_drawing_and_returning_to_one_card(self):
        game = state_with(
            [[Card("first", "red", "number", 1), Card("last", "red", "number", 2)],
             [Card("p1-first", "red", "number", 3), Card("p1-second", "red", "number", 1),
              Card("p1-spare", "green", "number", 9)],
             [Card("draw-two", "red", "draw2"), Card("p2-play", "red", "number", 4),
              Card("p2-spare", "blue", "number", 3)]],
            Card("top", "red", "number", 8), "red",
            [Card("p2-draw", "green", "number", 8), Card("p1-draw", "yellow", "number", 7),
             Card("return-draw", "yellow", "number", 3), Card("return-play", "red", "number", 5)],
        )
        game.play(0, "first")
        game.announce_uno(0)
        game.play(1, "p1-first")
        game.play(2, "draw-two")
        self.assertEqual(len(game.hands[0]), 3)
        self.assertIsNone(game.uno_pending)
        game.play(1, "p1-second")
        game.announce_uno(1)
        game.play(2, "p2-play")
        game.announce_uno(2)
        game.play(0, "last")
        game.draw(1)
        game.draw(2)
        game.play(0, "return-play")
        self.assertEqual(len(game.hands[0]), 1)
        self.assertTrue(game.player_view(0)["uno_announce_required"])

    def test_ai_announces_snc_y_automatically(self):
        room = RoomManager().create_ai_game("host", "Host")
        room.game = state_with(
            [[Card("host-card", "blue", "number", 7)],
             [Card("ai-play", "red", "number", 3), Card("ai-last", "green", "number", 4)]],
            Card("top", "red", "number", 8), "red",
        )
        room.game.names = ["Host", "NOKI Bot"]
        room.game.current = 1
        GameConsumer()._play_ai_turn(room)
        self.assertIsNone(room.game.uno_pending)
        self.assertIn("NOKI Bot annonce NOKI !", room.game.history)

    def test_final_wild_four_resolves_draw_before_finishing_round(self):
        game = state_with([[Card("last", None, "wild4")],
                           [Card("held", "yellow", "number", 7)]],
                          Card("top", "red", "number", 8), "red",
                          [Card(f"penalty-{i}", "blue", "number", i) for i in range(4)])
        game.play(0, "last", "green")
        self.assertFalse(game.round_over)
        game.accept_wild4(1)
        self.assertTrue(game.round_over)
        self.assertEqual(game.winner, 0)
        self.assertEqual(len(game.hands[1]), 5)
        self.assertEqual(game.scores[0], 13)

    def test_drawn_playable_card_can_only_be_played_or_passed(self):
        playable = Card("drawn", "red", "number", 3)
        spare = Card("spare", "yellow", "number", 8)
        game = state_with([[spare], [Card("other", "blue", "number", 4)]],
                          Card("top", "red", "number", 1), "red", [playable])
        game.draw(0)
        with self.assertRaisesRegex(ValueError, "piochée"):
            game.play(0, "spare")
        game.pass_turn(0)
        self.assertEqual(game.current, 1)

    def test_empty_draw_pile_recycles_discard_but_keeps_top(self):
        game = state_with([[Card("hand", "red", "number", 2)],
                           [Card("other", "blue", "number", 4)]],
                          Card("top", "red", "number", 1), "red")
        game.discard_pile = [
            Card("discard-1", "green", "number", 6),
            Card("discard-2", "yellow", "number", 7),
            Card("top", "red", "number", 1),
        ]
        drawn = game._draw()
        self.assertIn(drawn.id, {"discard-1", "discard-2"})
        self.assertEqual(game.top_card.id, "top")

    def test_last_card_wins_and_scores_remaining_hand_points(self):
        game = state_with([[Card("last", "red", "number", 2)],
                           [Card("action", "blue", "skip"), Card("number", "yellow", "number", 3)]],
                          Card("top", "red", "number", 1), "red")
        game.play(0, "last")
        self.assertTrue(game.round_over)
        self.assertEqual(game.winner, 0)
        self.assertEqual(game.scores[0], 23)

    def test_private_view_never_contains_other_hands_or_draw_pile(self):
        game = state_with([[Card("secret", "red", "number", 2)],
                           [Card("hidden", "blue", "number", 7)]],
                          Card("top", "yellow", "number", 1), "yellow",
                          [Card("deck-secret", "green", "number", 4)])
        view = game.player_view(0)
        self.assertEqual([card["id"] for card in view["hand"]], ["secret"])
        self.assertNotIn("hands", view)
        self.assertNotIn("draw_pile", view)
        self.assertNotIn("hidden", str(view))
        self.assertNotIn("deck-secret", str(view))

    def test_ai_prefers_its_most_frequent_color(self):
        red_a = Card("red-a", "red", "number", 3)
        red_b = Card("red-b", "red", "number", 4)
        blue = Card("blue", "blue", "number", 6)
        game = state_with([[red_a, red_b, blue], [Card("opponent", "yellow", "number", 2)]],
                          Card("top", "red", "number", 1), "red")
        card, color = choose_ai_move(game, 0)
        self.assertIn(card.id, {"red-a", "red-b"})
        self.assertIsNone(color)


class RoomTests(unittest.TestCase):
    def test_room_requires_two_players_and_rejects_ninth(self):
        manager = RoomManager()
        room = manager.create("host", "Host")
        with self.assertRaisesRegex(ValueError, "au moins 2"):
            manager.start(room, "host")
        for index in range(1, 8):
            manager.join(room.code, f"player-{index}", f"Player {index}")
        with self.assertRaisesRegex(ValueError, "complète"):
            manager.join(room.code, "ninth", "Ninth")
        manager.start(room, "host")
        with self.assertRaisesRegex(ValueError, "déjà commencé"):
            manager.join(room.code, "late", "Late")

    def test_disconnected_player_is_removed_after_grace_period(self):
        manager = RoomManager()
        room = manager.create("host", "Host")
        manager.join(room.code, "guest", "Guest")
        manager.start(room, "host")
        removed_hand = {card.id for card in room.game.hands[1]}
        with patch("cards.rooms.time.monotonic", return_value=100):
            manager.mark_disconnected(room.code, "guest")
        with patch("cards.rooms.time.monotonic", return_value=159.9):
            self.assertFalse(manager.expire_player(room.code, "guest"))
        with patch("cards.rooms.time.monotonic", return_value=160.1):
            self.assertTrue(manager.expire_player(room.code, "guest"))
        self.assertEqual(len(room.players), 1)
        self.assertEqual(len(room.game.hands), 1)
        self.assertTrue(room.game.round_over)
        self.assertTrue(removed_hand.issubset({card.id for card in room.game.draw_pile}))

    def test_deal_animation_is_sent_once_per_player(self):
        manager = RoomManager()
        room = manager.create_ai_game("host", "Host")
        first_view = manager.public_view(room, 0)
        reconnect_view = manager.public_view(room, 0)
        self.assertTrue(first_view["deal_animation"])
        self.assertFalse(reconnect_view["deal_animation"])
        self.assertNotIn("hands", first_view)
        self.assertNotIn("draw_pile", first_view)

    def test_ai_turn_token_is_private_to_the_human_player_and_clears_after_turn(self):
        manager = RoomManager()
        room = manager.create_ai_game("host", "Host")
        room.game.current = 1
        manager.prepare_ai_turn(room)
        token = room.ai_turn_id
        self.assertTrue(room.ai_turn_pending)
        self.assertIsNotNone(token)
        view = manager.public_view(room, 0)
        self.assertTrue(view["ai_turn_pending"])
        self.assertEqual(view["ai_turn_id"], token)
        room.game.current = 0
        room.ai_turn_pending = False
        room.ai_turn_id = None
        manager.prepare_ai_turn(room)
        self.assertFalse(room.ai_turn_pending)
        self.assertIsNone(room.ai_turn_id)


if __name__ == "__main__":
    unittest.main()
