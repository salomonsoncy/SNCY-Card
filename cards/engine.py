from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any


COLORS = ("red", "yellow", "green", "blue")
COLOR_NAMES = {"red": "Rouge", "yellow": "Jaune", "green": "Vert", "blue": "Bleu"}
ACTION_NAMES = {
    "draw2": "+2",
    "reverse": "Inversion",
    "skip": "Passer",
    "wild": "Joker",
    "wild4": "Joker +4",
    "shuffle": "Mélange des mains",
}


@dataclass(frozen=True)
class Card:
    id: str
    color: str | None
    kind: str
    value: int | None = None

    @property
    def label(self) -> str:
        if self.kind == "number":
            return str(self.value)
        return ACTION_NAMES[self.kind]

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "color": self.color, "kind": self.kind, "value": self.value, "label": self.label}


def build_deck(rng: random.Random | Any = random) -> list[Card]:
    deck: list[Card] = []
    serial = 0

    def add(color: str | None, kind: str, value: int | None = None) -> None:
        nonlocal serial
        deck.append(Card(f"c{serial}", color, kind, value))
        serial += 1

    for color in COLORS:
        add(color, "number", 0)
        for value in range(1, 10):
            add(color, "number", value)
            add(color, "number", value)
        for kind in ("draw2", "reverse", "skip"):
            add(color, kind)
            add(color, kind)
    for _ in range(4):
        add(None, "wild")
        add(None, "wild4")
    add(None, "shuffle")
    rng.shuffle(deck)
    return deck


@dataclass
class GameState:
    names: list[str]
    rng: random.Random = field(default_factory=random.Random)
    hands: list[list[Card]] = field(default_factory=list)
    draw_pile: list[Card] = field(default_factory=list)
    discard_pile: list[Card] = field(default_factory=list)
    current: int = 0
    direction: int = 1
    current_color: str | None = None
    scores: list[int] = field(default_factory=list)
    winner: int | None = None
    round_over: bool = False
    draw_offer: Card | None = None
    challenge: dict[str, Any] | None = None
    uno_pending: int | None = None
    pending_winner: int | None = None
    seen_cards: list[Card] = field(default_factory=list)
    history: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not 2 <= len(self.names) <= 8:
            raise ValueError("Une partie nécessite de 2 à 8 joueurs.")
        if not self.scores:
            self.scores = [0] * len(self.names)
        if not self.hands:
            self._deal_round()

    def _deal_round(self) -> None:
        deck = build_deck(self.rng)
        self.hands = [[deck.pop() for _ in range(7)] for _ in self.names]
        self.draw_pile = deck
        self.discard_pile = []
        self.current = 0
        self.direction = 1
        self.draw_offer = None
        self.challenge = None
        self.uno_pending = None
        self.pending_winner = None
        self.seen_cards = []
        self.winner = None
        self.round_over = False
        opening = self._draw()
        while opening.kind in ("wild4", "shuffle"):
            self.draw_pile.insert(0, opening)
            self.rng.shuffle(self.draw_pile)
            opening = self._draw()
        self.discard_pile.append(opening)
        self.seen_cards.append(opening)
        self.current_color = opening.color
        if opening.kind == "wild":
            self.current_color = self._choose_color(0)
        elif opening.kind == "reverse":
            self.direction = -1
            self.current = len(self.names) - 1
        elif opening.kind == "skip":
            self.current = 1
        elif opening.kind == "draw2":
            self._draw_many(0, 2)
            self.current = 1

    @property
    def top_card(self) -> Card:
        return self.discard_pile[-1]

    def _draw(self) -> Card:
        if not self.draw_pile:
            if len(self.discard_pile) <= 1:
                raise ValueError("La pioche ne contient plus de cartes.")
            top = self.discard_pile.pop()
            self.rng.shuffle(self.discard_pile)
            self.draw_pile = self.discard_pile
            self.discard_pile = [top]
        return self.draw_pile.pop()

    def _draw_many(self, player: int, count: int) -> list[Card]:
        cards = [self._draw() for _ in range(count)]
        self.hands[player].extend(cards)
        return cards

    def _advance(self, steps: int = 1) -> None:
        self.current = (self.current + self.direction * steps) % len(self.names)

    def _choose_color(self, player: int) -> str:
        counts = {color: sum(card.color == color for card in self.hands[player]) for color in COLORS}
        return max(COLORS, key=lambda color: (counts[color], -COLORS.index(color)))

    def legal(self, card: Card) -> bool:
        if card.kind in ("wild", "wild4", "shuffle"):
            return True
        top = self.top_card
        return card.color == self.current_color or (
            card.kind == top.kind and card.kind != "number"
        ) or (card.kind == "number" and top.kind == "number" and card.value == top.value)

    def legal_wild4(self, player: int) -> bool:
        return not any(card.color == self.current_color for card in self.hands[player])

    def play(self, player: int, card_id: str, color: str | None = None) -> None:
        self._require_turn(player)
        if self.challenge:
            raise ValueError("Terminez d'abord l'action en attente.")
        if self.draw_offer and self.draw_offer.id != card_id:
            raise ValueError("Après avoir pioché, vous ne pouvez jouer que la carte piochée.")
        hand = self.hands[player]
        card = next((item for item in hand if item.id == card_id), None)
        if card is None:
            raise ValueError("Cette carte n'est pas dans votre main.")
        if not self.legal(card):
            raise ValueError("Cette carte ne peut pas être jouée maintenant.")
        if card.kind in ("wild", "wild4", "shuffle"):
            if color not in COLORS:
                raise ValueError("Choisissez une couleur.")
        elif color is not None:
            raise ValueError("Cette carte ne permet pas de choisir une couleur.")

        self._penalize_missed_snc_y(player)
        illegal_wild4 = card.kind == "wild4" and not self.legal_wild4(player)
        hand.remove(card)
        self.draw_offer = None
        self.discard_pile.append(card)
        self.seen_cards.append(card)
        self.current_color = color if color else card.color
        self.history.append(f"{self.names[player]} joue {card.label}.")
        if len(hand) == 1:
            self.uno_pending = player
        elif self.uno_pending == player:
            self.uno_pending = None

        if card.kind == "shuffle":
            cards = [item for player_hand in self.hands for item in player_hand]
            self.rng.shuffle(cards)
            index = 0
            for player_index, player_hand in enumerate(self.hands):
                count = len(player_hand)
                self.hands[player_index] = cards[index : index + count]
                index += count
        if card.kind == "reverse":
            self.direction *= -1
            self._advance(2 if len(self.names) == 2 else 1)
        elif card.kind == "skip":
            self._advance(2)
        elif card.kind in ("draw2", "wild4"):
            target = (player + self.direction) % len(self.names)
            if card.kind == "wild4":
                self.challenge = {"actor": player, "target": target, "legal": not illegal_wild4}
                self.current = target
            else:
                self._draw_many(target, 2)
                self.history.append(f"{self.names[target]} pioche 2 cartes.")
                self.current = (target + self.direction) % len(self.names)
        else:
            self._advance()

        if len(self.hands[player]) == 0:
            if self.challenge:
                self.pending_winner = player
            else:
                self._finish_round(player)

    def draw(self, player: int) -> Card:
        self._require_turn(player)
        if self.challenge:
            raise ValueError("Acceptez le +4 ou contestez-le.")
        if self.draw_offer:
            raise ValueError("Jouez la carte piochée ou passez.")
        self._penalize_missed_snc_y(player)
        card = self._draw()
        self.hands[player].append(card)
        self.history.append(f"{self.names[player]} pioche une carte.")
        if self.uno_pending == player and len(self.hands[player]) != 1:
            self.uno_pending = None
        if self.legal(card):
            self.draw_offer = card
        else:
            self._finish_turn(player)
        return card

    def pass_turn(self, player: int) -> None:
        self._require_turn(player)
        if self.challenge:
            self.accept_wild4(player)
            return
        if not self.draw_offer:
            raise ValueError("Vous devez piocher avant de passer.")
        self.draw_offer = None
        self._finish_turn(player)

    def accept_wild4(self, player: int) -> None:
        self._require_challenge_target(player)
        self._penalize_missed_snc_y(player)
        target = self.challenge["target"]
        self._draw_many(target, 4)
        self.history.append(f"{self.names[target]} accepte le +4 et pioche 4 cartes.")
        self.challenge = None
        self.current = (target + self.direction) % len(self.names)
        if self.pending_winner is not None:
            self._finish_round(self.pending_winner)
            self.pending_winner = None

    def challenge_wild4(self, player: int) -> bool:
        self._require_challenge_target(player)
        challenge = self.challenge
        target = challenge["target"]
        if challenge["legal"]:
            self._penalize_missed_snc_y(player)
            self._draw_many(target, 6)
            self.history.append(f"Contestation échouée : {self.names[target]} pioche 6 cartes.")
            self.current = (target + self.direction) % len(self.names)
        else:
            self._draw_many(challenge["actor"], 4)
            self.history.append(f"Contestation réussie : {self.names[challenge['actor']]} pioche 4 cartes.")
            self.current = target
        self.challenge = None
        if self.pending_winner is not None and challenge["legal"]:
            self._finish_round(self.pending_winner)
            self.pending_winner = None
        elif not challenge["legal"]:
            self.pending_winner = None
        return not challenge["legal"]

    def call_uno(self, player: int) -> None:
        if self.uno_pending is None or self.uno_pending == player:
            raise ValueError("Aucun NOKI ! ne peut être signalé.")
        if player != self.current:
            raise ValueError("Seul le joueur dont c'est le tour peut signaler.")
        self._penalize_missed_snc_y(player)

    def announce_uno(self, player: int) -> None:
        if self.round_over or self.uno_pending != player or len(self.hands[player]) != 1:
            raise ValueError("Vous devez avoir une seule carte non annoncée pour dire NOKI !.")
        self.uno_pending = None
        self.history.append(f"{self.names[player]} annonce NOKI !")

    def _penalize_missed_snc_y(self, player: int) -> None:
        if self.uno_pending is None or self.uno_pending == player:
            return
        offender = self.uno_pending
        self._draw_many(offender, 2)
        self.history.append(f"{self.names[offender]} pioche 2 cartes pour oubli de NOKI !")
        self.uno_pending = None

    def _finish_turn(self, player: int) -> None:
        if self.uno_pending is not None and (
            self.uno_pending != player or len(self.hands[player]) != 1
        ):
            self.uno_pending = None
        self._advance()

    def _require_turn(self, player: int) -> None:
        if self.round_over:
            raise ValueError("La manche est terminée.")
        if player != self.current:
            raise ValueError("Ce n'est pas votre tour.")

    def _require_challenge_target(self, player: int) -> None:
        if not self.challenge or self.challenge["target"] != player:
            raise ValueError("Aucun +4 à résoudre pour ce joueur.")

    def _finish_round(self, player: int) -> None:
        self.winner = player
        self.round_over = True
        points = sum(self.card_points(card) for index, hand in enumerate(self.hands) if index != player for card in hand)
        self.scores[player] += points
        self.history.append(f"{self.names[player]} remporte la manche et marque {points} points.")

    @staticmethod
    def card_points(card: Card) -> int:
        if card.kind == "number":
            return int(card.value or 0)
        if card.kind in ("draw2", "reverse", "skip"):
            return 20
        if card.kind in ("wild", "wild4"):
            return 50
        return 40

    def new_round(self) -> None:
        if not self.round_over:
            raise ValueError("La manche n'est pas terminée.")
        self._deal_round()

    def player_view(self, player: int) -> dict[str, Any]:
        return {
            "players": [
                {"name": name, "count": len(hand), "is_you": index == player, "is_current": index == self.current}
                for index, (name, hand) in enumerate(zip(self.names, self.hands))
            ],
            "hand": [card.as_dict() for card in self.hands[player]],
            "top": self.top_card.as_dict(),
            "current_color": self.current_color,
            "current_color_name": COLOR_NAMES[self.current_color] if self.current_color else None,
            "current": self.current,
            "direction": self.direction,
            "draw_count": len(self.draw_pile),
            "scores": [{"name": name, "score": score} for name, score in zip(self.names, self.scores)],
            "winner": self.winner,
            "round_over": self.round_over,
            "game_over": self.round_over and self.scores[self.winner] >= 500 if self.winner is not None else False,
            "draw_offer_id": self.draw_offer.id if self.draw_offer and player == self.current else None,
            "challenge": bool(self.challenge and self.challenge["target"] == player),
            "uno_pending": self.uno_pending is not None and player == self.current and self.uno_pending != player,
            "uno_announce_required": self.uno_pending == player and len(self.hands[player]) == 1,
            "history": self.history[-6:],
        }


def choose_ai_move(state: GameState, player: int) -> tuple[Card | None, str | None]:
    """Choose a hard-mode move from the AI's own hand and public game state."""
    hand = state.hands[player]
    candidates = [card for card in hand if state.legal(card)]
    if not candidates:
        return None, None
    colors = {color: sum(card.color == color for card in hand) for color in COLORS}
    preferred = max(COLORS, key=lambda color: (colors[color], -COLORS.index(color)))
    opponents_close = min(
        (len(hand_cards) for index, hand_cards in enumerate(state.hands) if index != player),
        default=99,
    ) <= 2
    action_rank = {"draw2": 5, "skip": 4, "reverse": 3, "number": 2, "shuffle": 2, "wild4": 1, "wild": 0}
    candidates.sort(
        key=lambda card: (
            card.kind == "wild4" and not opponents_close,
            card.kind == "wild" and not opponents_close,
            card.color != preferred if card.color else True,
            -action_rank[card.kind],
            card.value or 0,
        )
    )
    chosen = candidates[0]
    if chosen.kind in ("wild", "wild4", "shuffle"):
        seen_by_color = {
            color: sum(card.color == color for card in state.seen_cards)
            for color in COLORS
        }
        preferred = max(
            COLORS,
            key=lambda color: (colors[color], -seen_by_color[color], -COLORS.index(color)),
        )
        return chosen, preferred
    return chosen, None
