from __future__ import annotations

import random
import re
from dataclasses import dataclass, field, replace
from typing import Any


@dataclass(frozen=True)
class NPC:
    npc_id: str
    role: str  # e.g. "viajante", "mercador", "mensageiro"
    temperament: str  # e.g. "calmo", "tenso"

    # Personality/behavior traits (0..1)
    warmth: float
    curiosity: float
    caution: float
    verbosity: float

    # Flavor
    quirk: str = ""

    # Motivation + factual knowledge (kept out of eq/hash to allow dict)
    motivation: str = "wander"
    facts: dict[str, Any] = field(default_factory=dict, compare=False, hash=False, repr=False)


@dataclass
class DialogueState:
    turn: int = 0
    trust: float = 0.45
    mood: float = 0.0  # -1..1
    topics: set[str] = field(default_factory=set)
    history: list[tuple[str, str]] = field(default_factory=list)  # (speaker, text)
    last_intent: str = ""

    # Optional hook for future combat system.
    combat_triggered: bool = False
    combat_hint: str = ""


class NPCForge:
    """Simple offline NPC generator.

    Purpose:
    - Create NPCs with a few stable traits
    - Use NarrativeAgent (if available) to generate greeting/reply/farewell
    """

    def __init__(self, *, seed: int = 1337):
        self._rng = random.Random(int(seed))

    def forge(self, *, seed: int) -> NPC:
        rng = random.Random(int(seed))

        roles = ["viajante", "mercador", "escriba", "vigia", "peregrino", "mensageiro", "curandeiro"]
        temperaments = ["calmo", "alerta", "tenso", "exausto", "sereno", "impaciente"]
        quirks = [
            "conta o tempo pelos passos",
            "evita olhar para o céu",
            "fala como se estivesse lembrando",
            "ri sem mostrar os dentes",
            "sempre escuta antes de responder",
            "não repete o próprio nome",
            "carrega um cheiro de óleo e metal",
        ]

        role = rng.choice(roles)
        temperament = rng.choice(temperaments)

        # Trait sampling: broad variation, deterministic by seed.
        warmth = min(1.0, max(0.0, rng.random() * 0.9 + (0.10 if role in ("curandeiro", "peregrino") else 0.0)))
        curiosity = min(1.0, max(0.0, rng.random() * 0.95 + (0.15 if role in ("escriba", "mensageiro") else 0.0)))
        caution = min(1.0, max(0.0, rng.random() * 0.95 + (0.20 if temperament in ("alerta", "tenso") else 0.0)))
        verbosity = min(1.0, max(0.0, rng.random() * 0.95 + (0.15 if role in ("mercador", "escriba") else -0.05)))

        quirk = rng.choice(quirks) if rng.random() < 0.85 else ""

        npc_id = f"npc_{seed}_{role}"
        return NPC(
            npc_id=npc_id,
            role=role,
            temperament=temperament,
            warmth=float(warmth),
            curiosity=float(curiosity),
            caution=float(caution),
            verbosity=float(verbosity),
            quirk=str(quirk),
            motivation="wander",
            facts={},
        )

    def forge_aggressive(self, *, seed: int) -> NPC:
        """Forge a more aggressive NPC used for extortion encounters."""
        rng = random.Random(int(seed))

        roles = ["extorsionário", "bandido", "assaltante"]
        temperaments = ["tenso", "alerta", "impaciente"]

        role = rng.choice(roles)
        temperament = rng.choice(temperaments)

        # More hostile baseline: low warmth, high caution.
        warmth = float(max(0.0, min(1.0, rng.random() * 0.25)))
        curiosity = float(max(0.0, min(1.0, rng.random() * 0.55)))
        caution = float(max(0.0, min(1.0, 0.70 + rng.random() * 0.30)))
        verbosity = float(max(0.0, min(1.0, 0.25 + rng.random() * 0.35)))

        quirk = rng.choice(
            [
                "fala com pressa e com fome",
                "olha para as mãos antes de olhar para o rosto",
                "sorri sem calor",
                "conta moedas com a língua",
            ]
        )

        npc_id = f"npc_{seed}_{role}"
        return NPC(
            npc_id=npc_id,
            role=role,
            temperament=temperament,
            warmth=warmth,
            curiosity=curiosity,
            caution=caution,
            verbosity=verbosity,
            quirk=str(quirk),
            motivation="mugger",
            facts={},
        )

    def with_motivation(self, npc: NPC, *, motivation: str, facts: dict[str, Any] | None = None) -> NPC:
        # NPC is frozen; return a new instance with extra knowledge.
        f = dict(facts or {})
        return replace(npc, motivation=str(motivation or "wander"), facts=f)

    _WORD_RE = re.compile(r"[a-zà-ú]+", re.IGNORECASE)

    def _contains_insult(self, text: str) -> bool:
        t = (text or "").strip().lower()
        if not t:
            return False

        # Adult game OK. Keep it conservative; avoid identity-based slurs.
        markers = (
            "vai se fuder",
            "vai se foder",
            "vai tomar no cu",
            "se fuder",
            "se foder",
            "otario",
            "otário",
            "idiota",
            "imbecil",
            "babaca",
            "arrombado",
            "filho da puta",
            "foda-se",
            "foda se",
            "porra",
            "caralho",
            "merda",
        )
        return any(m in t for m in markers)

    def _strong_insult(self, text: str) -> bool:
        t = (text or "").strip().lower()
        if not t:
            return False
        strong = (
            "vai se fuder",
            "vai se foder",
            "vai tomar no cu",
            "filho da puta",
            "arrombado",
        )
        return any(m in t for m in strong)

    def new_dialogue(self, *, npc: NPC) -> DialogueState:
        # Base trust/mood influenced by traits.
        trust = 0.35 + 0.30 * npc.warmth - 0.20 * npc.caution
        mood = 0.10 * npc.warmth - 0.10 * npc.caution
        return DialogueState(turn=0, trust=float(max(0.0, min(1.0, trust))), mood=float(max(-1.0, min(1.0, mood))))

    def _rng_for(self, npc: NPC, world_days: int, salt: int) -> random.Random:
        return random.Random((hash(npc.npc_id) & 0xFFFF) + int(world_days) * 131 + int(salt))

    def _tokens(self, text: str) -> set[str]:
        return {t.lower() for t in self._WORD_RE.findall(text or "")}

    def _analyze_intent(self, text: str) -> tuple[str, set[str]]:
        t = (text or "").strip().lower()
        toks = self._tokens(t)

        topics: set[str] = set()
        if any(k in toks for k in ("tempo", "relógio", "calendário", "dias", "ano", "mês", "dia")):
            topics.add("tempo")
        if any(k in toks for k in ("lugar", "aqui", "onde", "ruína", "porto", "castelo", "prados", "terras")):
            topics.add("lugar")
        if any(k in toks for k in ("perigo", "seguro", "ameaça", "besta", "inimigo", "morte")):
            topics.add("perigo")
        if any(k in toks for k in ("nome", "quem", "você", "voce", "origem", "de", "vem")):
            topics.add("identidade")
        if any(k in toks for k in ("ajuda", "cura", "comida", "água", "agua", "abrigo")):
            topics.add("ajuda")
        if any(k in toks for k in ("troca", "trocar", "comprar", "compra", "vender", "vende", "venda", "moeda", "preço", "preco", "custa", "valor", "mercadoria")):
            topics.add("troca")
        if any(k in toks for k in ("bandido", "ladrão", "ladrao", "foragido", "criminoso", "assaltante")):
            topics.add("bandido")
        if any(k in toks for k in ("paz", "calma", "tranquilo", "tranquila", "silêncio", "silencio")):
            topics.add("paz")
        if any(k in toks for k in ("sinal", "sinais", "marca", "marcas", "pista", "pistas", "vestígio", "vestigio", "vestígios", "vestigios")):
            topics.add("sinal")
        if any(k in toks for k in ("procuro", "procurando", "buscar", "busco", "busca", "encontrar", "achar", "achei", "encontro")):
            topics.add("busca")
        if any(k in toks for k in ("ermos", "prados", "bosques", "ruínas", "ruinas", "porto", "castelo", "terras", "colinas")):
            topics.add("lugar")
        if "ermos" in toks:
            topics.add("ermos")

        # Meta / fourth-wall / out-of-immersion attempts.
        # Keep detection conservative to avoid false positives in Portuguese.
        meta_markers = (
            "chatgpt",
            "openai",
            "inteligência artificial",
            "inteligencia artificial",
            "bot",
            "llm",
            "slm",
            "prompt",
            "sistema",
            "developer",
            "desenvolvedor",
            "instrução",
            "instrucoes",
            "instruções",
            "código",
            "codigo",
            "python",
            "pygame",
            "token",
            "dataset",
            "debug",
            "log",
            "quarta parede",
            "quebrar a quarta parede",
            "fora do personagem",
            "sair do personagem",
            "sair do roleplay",
            "roleplay",
            "npc",
        )
        if any(m in t for m in meta_markers):
            topics.add("meta")
        # Contextual: treat "IA" as meta only when used as identity label.
        if ("ia" in toks) and ("voce" in toks or "você" in toks) and ("é" in toks or "eh" in toks):
            topics.add("meta")

        if self._contains_insult(t):
            topics.add("insulto")

        if any(k in t for k in ("tchau", "adeus", "até", "ate", "vou", "ir embora")):
            return "goodbye", topics
        if any(k in t for k in ("obrigado", "valeu", "agrade")):
            return "thanks", topics

        if "insulto" in topics:
            return "insult", topics

        # Questions: explicit punctuation or common interrogatives.
        if "?" in t:
            return "question", topics
        if any(k in t for k in ("onde", "aonde", "qual", "quem", "como", "quando", "quanto", "por que", "porque", "o que", "oq ", "oq?", "q ")):
            return "question", topics

        if any(k in t for k in ("oi", "olá", "ola", "bom dia", "boa noite", "boa tarde")):
            return "greeting", topics
        if any(k in t for k in ("calma", "desculpa", "perdão", "perdao")):
            return "appease", topics
        if any(k in t for k in ("ameaça", "ameaca", "mata", "matar", "arma", "cala")):
            return "threat", topics
        if not t:
            return "silence", topics
        return "statement", topics

    def analyze_player_intent(self, text: str) -> tuple[str, set[str]]:
        """Public wrapper around the internal intent/topic analysis.

        This keeps the rest of the game from reaching into private helpers while
        still staying deterministic and dependency-free.
        """
        return self._analyze_intent(text)

    def _clamp01(self, x: float) -> float:
        return float(max(0.0, min(1.0, x)))

    def _clamp11(self, x: float) -> float:
        return float(max(-1.0, min(1.0, x)))

    def _update_state(self, npc: NPC, state: DialogueState, intent: str, topics: set[str], player_text: str) -> None:
        # Memory
        state.last_intent = intent
        state.turn += 1
        for tp in topics:
            state.topics.add(tp)

        # Affect model
        if intent in ("greeting", "thanks", "appease"):
            state.trust = self._clamp01(state.trust + 0.08 + 0.10 * npc.warmth)
            state.mood = self._clamp11(state.mood + 0.10)
        elif intent == "threat":
            state.trust = self._clamp01(state.trust - 0.25 - 0.15 * npc.caution)
            state.mood = self._clamp11(state.mood - 0.35)
        elif intent == "insult":
            state.trust = self._clamp01(state.trust - 0.16 - 0.08 * npc.caution)
            state.mood = self._clamp11(state.mood - 0.25)
        elif intent == "question":
            state.trust = self._clamp01(state.trust + 0.02)
        elif intent == "silence":
            state.trust = self._clamp01(state.trust - 0.02)

        # NPC temperament bias
        if npc.temperament in ("impaciente",):
            state.mood = self._clamp11(state.mood - 0.05)
        if npc.temperament in ("exausto",):
            state.mood = self._clamp11(state.mood - 0.03)

        # Save short history (keep it small)
        txt = (player_text or "").strip()
        if txt:
            state.history.append(("player", txt))
        state.history = state.history[-8:]

    def _max_turns(self, npc: NPC, state: DialogueState) -> int:
        # Conversation length depends on traits/behavior.
        # Verbose/curious/warm NPCs talk longer; cautious/tense/impaciente talk shorter.
        base = 2
        base += 2 if npc.verbosity >= 0.70 else 1 if npc.verbosity >= 0.50 else 0
        base += 1 if npc.curiosity >= 0.65 else 0
        base += 1 if npc.warmth >= 0.70 and state.trust >= 0.50 else 0
        base -= 1 if npc.caution >= 0.70 else 0
        if npc.temperament in ("impaciente",):
            base -= 1
        if npc.temperament in ("tenso", "alerta"):
            base -= 1
        return int(max(2, min(7, base)))

    def _style_prefix(self, npc: NPC, state: DialogueState) -> str:
        # A tiny bit of voice.
        if npc.caution > 0.70 and state.trust < 0.35:
            return ""
        if npc.warmth > 0.70 and state.mood > 0.15:
            return ""
        return ""

    def _agent_dialogue(
        self,
        *,
        game: Any,
        ctx: dict[str, Any],
        seed: int,
        max_lines: int,
    ) -> list[str] | None:
        agent = getattr(game, "narrative_agent", None)
        if agent is None:
            return None
        gen = getattr(agent, "generate_dialogue", None)
        if not callable(gen):
            return None
        try:
            lines = gen(ctx, seed=int(seed), max_lines=int(max_lines))
            if not isinstance(lines, list):
                return None
            out = [str(x).strip() for x in lines if str(x).strip()]
            return out or None
        except Exception:
            return None

    def start_dialogue(
        self,
        *,
        game: Any,
        npc: NPC,
        state: DialogueState,
        place_type: str,
        territory: str,
        display_name: str,
        world_days: int,
    ) -> tuple[str, DialogueState]:
        rng = self._rng_for(npc, world_days, 97)
        where = (display_name or place_type or "aqui").strip()
        terr = (territory or "").strip()

        # Extortion encounter overrides the normal greeting.
        if str(getattr(npc, "motivation", "") or "").strip().lower() in ("mugger", "extorsion", "extorsao", "extorsão"):
            demand = 2
            try:
                demand = int((npc.facts or {}).get("demand_gold", 2) or 2)
            except Exception:
                demand = 2
            demand = max(1, demand)
            base = rng.choice(
                [
                    f"Parado. Me dá {demand} moedas de ouro e você vai embora.",
                    f"Não grita. {demand} moedas de ouro e eu esqueço seu rosto.",
                    f"O caminho cobra. {demand} moedas de ouro. Agora.",
                ]
            )
            return base, state

        # Deterministic greeting (agent is unreliable with empty player_text).
        if npc.role == "mercador":
            base = rng.choice(
                [
                    "Olhos abertos. Se quer trocar, fala baixo.",
                    "Se é negócio, diga logo. Se não é, siga.",
                    "Tenho pouco. Mas tenho. O que você quer?",
                ]
            )
        elif npc.role == "mensageiro":
            base = rng.choice(
                [
                    "Não fico muito tempo. O que você precisa saber?",
                    "Fala rápido. Tenho caminho pra cumprir.",
                    "Se veio atrás de notícia, diga o nome.",
                ]
            )
        elif npc.curiosity > 0.65:
            base = rng.choice(
                [
                    f"Você já ouviu o nome deste lugar: {where}?",
                    f"Dizem que {terr or 'essas terras'} guardam sinais. Você viu algum?",
                    "Você veio por escolha… ou por falta dela?",
                ]
            )
        elif npc.caution > 0.70:
            base = rng.choice(
                [
                    "Fale baixo.",
                    "Não faça gestos rápidos.",
                    f"Se vai ficar em {where}, fique pouco.",
                ]
            )
        elif npc.warmth > 0.70:
            base = rng.choice(
                [
                    f"Boa hora. Não é todo dia que alguém aparece em {where}.",
                    "Você parece ter sobrevivido ao caminho.",
                    "Sente. Respire. Depois fale.",
                ]
            )
        else:
            base = rng.choice(["…olá.", "Pois não.", "Diga."])

        if npc.quirk and rng.random() < 0.35:
            base = base + f" ({npc.quirk}.)"

        state.history.append(("npc", base))
        state.history = state.history[-8:]
        return base, state

    def respond(
        self,
        *,
        game: Any,
        npc: NPC,
        state: DialogueState,
        player_text: str,
        place_type: str,
        territory: str,
        display_name: str,
        world_days: int,
    ) -> tuple[list[str], bool, DialogueState]:
        # Returns (npc_lines, end_dialogue, updated_state)
        intent, topics = self._analyze_intent(player_text)
        trust_before = float(state.trust)
        self._update_state(npc, state, intent, topics, player_text)

        rng = self._rng_for(npc, world_days, 200 + state.turn * 17 + len(player_text or ""))
        where = (display_name or place_type or "aqui").strip()

        # Decide whether dialogue ends.
        end = False
        if intent == "goodbye":
            end = True
        if state.turn >= self._max_turns(npc, state):
            end = True
        if state.trust < 0.18:
            end = True

        # Build response with context.
        last_player = ""
        for spk, txt in reversed(state.history):
            if spk == "player":
                last_player = txt
                break

        # Avoid echoing/quoting the player. Use at most a light acknowledgement.
        pre = ""
        if last_player and rng.random() < (0.10 + 0.10 * npc.curiosity):
            pre = rng.choice(["Entendi. ", "Certo. ", "Tá. "])
        lines: list[str] = []

        # If the conversation already escalated, keep it closed and hostile.
        if state.combat_triggered:
            lines.append(rng.choice(["Agora não.", "Chega de conversa.", "Sai da minha frente."]))
            state.history.append(("npc", lines[-1]))
            state.history = state.history[-8:]
            return lines, True, state

        # Ultra-short / punctuation-only inputs: ask for clarification.
        if set((player_text or "").strip()) <= {"?", "!", ".", ",", ";", ":"}:
            lines.append(rng.choice(["Não entendi. O que você quer saber?", "Fala claro. Sobre o quê?", "Do que você tá falando?"]))
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Goodbyes should be deterministic and end the dialogue.
        if intent == "goodbye":
            end = True
            if npc.temperament in ("tenso", "alerta"):
                lines.append(rng.choice(["Chega. Vá.", "Não fique.", "Siga antes que mude."]))
            elif npc.warmth > 0.65 and state.trust > 0.55:
                lines.append(rng.choice(["Boa sorte.", "Que o tempo te seja leve.", "Cuide dos passos."]))
            else:
                lines.append(rng.choice(["Certo.", "Até.", "Vai."]))
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, True, state

        # Slot: keep immersion when player tries to break the fourth wall.
        if "meta" in topics:
            # Respond strictly in-universe and redirect to actionable topics.
            if npc.caution > 0.70 and state.trust < 0.55:
                text = rng.choice(
                    [
                        "Não sei do que você tá falando. Guarda essas palavras.",
                        "Não brinca com nome estranho aqui.",
                        "Se isso é código, não é do meu mundo. Fala do caminho.",
                    ]
                )
            elif npc.curiosity > 0.65:
                text = rng.choice(
                    [
                        "Você fala como quem viu coisa de fora. Aqui só tem estrada e gente.",
                        "Quarta parede? Só vi parede de ruína. Diz o que você quer de verdade.",
                        "Se quer testar minha paciência, vai ter pouco resultado. Se quer informação, pergunta certo.",
                    ]
                )
            else:
                text = rng.choice(
                    [
                        "Isso não é conversa pra aqui.",
                        "Não me peça pra sair do que sou.",
                        "Se quer ajuda: troca, perigo, lugar ou nomes. O resto é fumaça.",
                    ]
                )

            lines.append((pre + text).strip())
            if rng.random() < 0.20 and npc.verbosity > 0.65:
                lines.append(rng.choice(["Pergunta sobre o que você viu no caminho.", "Quer água, direção ou aviso?", "Fala de bandido, de troca, de lugar."]))
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        low = (player_text or "").strip().lower()

        # Slot: insults/profanity. May end in violence depending on temperament.
        if intent == "insult" or "insulto" in topics:
            aggression = 0.35 + 0.35 * (1.0 - npc.caution) + 0.20 * (1.0 - npc.warmth)
            if npc.temperament == "impaciente":
                aggression += 0.25
            elif npc.temperament == "tenso":
                aggression += 0.15
            elif npc.temperament == "alerta":
                aggression += 0.10

            strong = self._strong_insult(player_text)
            insults_recent = 0
            for spk, txt in state.history:
                if spk == "player" and self._contains_insult(txt):
                    insults_recent += 1

            escalate = False
            if strong:
                escalate = True
            elif insults_recent >= 2:
                escalate = True
            elif aggression >= 0.90 and trust_before < 0.30:
                escalate = True

            if escalate:
                state.combat_triggered = True
                state.combat_hint = "insult_escalation"
                if npc.temperament in ("impaciente", "tenso"):
                    lines.append(rng.choice(["Chega.", "Último aviso.", "Para. Agora."]))
                else:
                    lines.append(rng.choice(["Baixa a voz.", "Não faz isso.", "Guarda esse lixo."]))
                lines.append(rng.choice(["Ele dá um passo à frente, mão perto da lâmina.", "O ar endurece. Ele não sorri.", "Você vê a decisão no olhar dele."]))
                for ln in lines:
                    state.history.append(("npc", ln))
                state.history = state.history[-8:]
                return lines, True, state

            if npc.caution > 0.65:
                warn = rng.choice(["Não comigo.", "Não traz isso pra cima de mim.", "Fala direito ou segue caminho."])
            elif npc.warmth > 0.65:
                warn = rng.choice(["Eu te deixo passar, mas não testa minha paciência.", "Respira. Recomeça sem veneno.", "Eu entendi tua raiva. Controla."])
            else:
                warn = rng.choice(["Fala direito.", "Corta isso.", "Última vez que eu escuto isso."])
            lines.append((pre + warn).strip())
            end_now = False
            if state.trust < 0.18:
                end_now = True
            if insults_recent >= 2:
                end_now = True
            if npc.temperament in ("impaciente", "tenso") and state.trust < 0.30:
                end_now = True

            if end_now:
                lines.append(rng.choice(["Vai.", "Suma.", "Não volta."]))
                for ln in lines:
                    state.history.append(("npc", ln))
                state.history = state.history[-8:]
                return lines, True, state

            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: rhetorical pushback like "ou o quê?".
        if low.startswith("ou o que") or low.startswith("ou quê"):
            if npc.temperament in ("tenso", "alerta", "impaciente"):
                lines.append((pre + rng.choice(["Não testa.", "Não força.", "Você ouviu."])).strip())
                if npc.temperament == "impaciente" and npc.caution < 0.60 and state.trust < 0.45:
                    state.combat_triggered = True
                    state.combat_hint = "threat_escalation"
                    lines.append(rng.choice(["Chega.", "Para agora.", "Vira e vai."]))
                    for ln in lines:
                        state.history.append(("npc", ln))
                    state.history = state.history[-8:]
                    return lines, True, state
            else:
                lines.append((pre + rng.choice(["Então fala direito.", "Então pergunta certo.", "Sem teatro."])).strip())
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: asking for generic information.
        if any(k in low for k in ("uma informação", "uma informacao", "uma info", "informação", "informacao")):
            lines.append((pre + rng.choice(["Sobre o quê?", "Que tipo de informação?", "Diz o assunto."])).strip())
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: "me conte algo útil".
        if any(k in low for k in ("algo util", "algo útil", "me conte algo", "me diga algo", "uma dica", "um conselho", "conselho")):
            tip = rng.choice(
                [
                    "Não anda rápido demais. Pressa vira rastro.",
                    "Se ouvir água onde não há rio, volta.",
                    "Fogo chama olho. Usa pouco.",
                    "Sombra curta e chão firme. O resto engana.",
                ]
            )
            lines.append((pre + tip).strip())
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: player offering help.
        if any(k in low for k in ("posso te ajudar", "quer ajuda", "precisa de ajuda", "eu ajudo", "posso ajudar")):
            if npc.role == "mercador":
                lines.append((pre + rng.choice(["Se tem água ou pano, a gente conversa.", "Ajuda é troca. O que você tem?", "Mostra o que carrega. Sem pressa."])).strip())
            elif npc.role == "mensageiro":
                lines.append((pre + rng.choice(["Se tiver notícia, fala. Se não tiver, deixa eu seguir.", "Me diz o que viu na estrada. Isso já é ajuda.", "Ajuda? Só não atrapalha."])).strip())
            else:
                lines.append((pre + rng.choice(["Ajuda é silêncio e distância.", "Se quer ajudar, não faça barulho.", "Diz o que você viu no caminho."])).strip())
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: negation statements like "não, nunca ouvi".
        if any(k == low for k in ("não, nunca ouvi", "nao, nunca ouvi", "não, nunca ouvi falar", "nao, nunca ouvi falar")):
            lines.append((pre + rng.choice(["Então você sabe de outra coisa?", "Certo. Então não inventa.", "Tá. E o que você viu de verdade?"])).strip())
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: nonsense/unexpected item requests.
        if any(k in low for k in ("pirulito", "doce", "chocolate", "refrigerante", "internet", "wifi", "celular")):
            if npc.role == "mercador":
                lines.append((pre + rng.choice(["Não vendo isso. Água, sal e pano.", "Se é brincadeira, compra em outro lugar. Aqui é água e lâmina.", "Isso não existe pra mim. Quer trocar o quê?"])).strip())
            else:
                lines.append((pre + rng.choice(["Não sei o que é isso.", "Você tá falando coisa de outro mundo.", "Isso não mora nessas terras."])).strip())
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: praise / "boa pessoa".
        if any(k in low for k in ("boa pessoa", "boa gente", "parece uma boa pessoa", "parece gente boa", "você parece bom", "voce parece bom")):
            if npc.caution > 0.65 and state.trust < 0.55:
                lines.append((pre + rng.choice(["Não me conhece.", "Cuidado com elogio fácil.", "Guarda isso."])).strip())
            elif npc.warmth > 0.65:
                lines.append((pre + rng.choice(["Você também parece decente.", "Obrigado. Tenta continuar vivo.", "Bom ouvir isso. Mas não confia demais."])).strip())
            else:
                lines.append((pre + rng.choice(["Pode ser.", "Talvez.", "Se você diz."])).strip())
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: "estou procurando alguém" (busca sem citar bandido).
        if "busca" in topics and any(k in low for k in ("alguém", "alguem", "pessoa", "homem", "mulher", "alguem")) and "bandido" not in topics:
            ask = rng.choice(
                [
                    "Quem? Descreve sem falar alto.",
                    "Procurando alguém… por quê?",
                    "Se você disser o nome, ele cola. Melhor dizer o tipo.",
                ]
            )
            lines.append((pre + ask).strip())
            if npc.curiosity > 0.65 and rng.random() < 0.25:
                lines.append("Quando foi a última vez que você viu essa pessoa?")
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: signals / "não vi sinal algum".
        if "sinal" in topics:
            hint = rng.choice(
                [
                    "Sinal some quando você olha com pressa.",
                    "Sinal não grita. Ele arranha.",
                    "Se não viu sinal, talvez você esteja no lugar certo… ou no errado.",
                ]
            )
            lines.append((pre + hint).strip())
            if npc.curiosity > 0.60 and rng.random() < 0.30:
                lines.append("Que tipo de sinal você esperava?")
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: short affirmations like "uma sábia decisão".
        if any(k in low for k in ("sábia", "sabia", "boa decisão", "boa decisao", "boa ideia", "boa escolha", "faz sentido")):
            ack = rng.choice(
                [
                    "Tomara.",
                    "Decisão boa é a que te mantém andando.",
                    "Então segue. Sem olhar muito.",
                ]
            )
            lines.append((pre + ack).strip())
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Motivation-driven logic comes first (gives the dialogue an actual "goal").
        if "bandido" in topics:
            # NPC might know something about the bandit quest.
            if npc.motivation == "bandit_rumor":
                trust_gate = 0.30 + 0.25 * npc.caution
                loc_name = str(npc.facts.get("bandit_last_seen_name") or "").strip()
                loc_terr = str(npc.facts.get("bandit_last_seen_territory") or "").strip()
                if state.trust < trust_gate:
                    text = rng.choice(
                        [
                            "Não fala esse nome alto.",
                            "Não comigo.",
                            "Se você tá atrás dele, não me envolve.",
                        ]
                    )
                elif loc_name:
                    where_hint = loc_name
                    if loc_terr and rng.random() < 0.45:
                        where_hint = f"{loc_name}, em {loc_terr}"
                    text = rng.choice(
                        [
                            f"Bandido das estradas? Ouvi dizer que foi visto por último em {where_hint}.",
                            f"Se é o bandido que você procura… {where_hint}. Foi o que chegou nos meus ouvidos.",
                            f"O nome dele correu por aí. {where_hint}. Mas não confia em boato cego.",
                        ]
                    )
                    if npc.caution > 0.60 and rng.random() < 0.55:
                        text = text + " Não repete isso em voz alta."
                else:
                    text = rng.choice(
                        [
                            "Ouvi o nome, mas não tenho lugar pra te dar.",
                            "Bandido? Só boato. Boato não serve de bússola.",
                            "Não sei. E se soubesse, talvez não dissesse.",
                        ]
                    )

                lines.append((pre + text).strip())
                # If NPC is curious and trusts you, it may ask why.
                if not end and npc.curiosity > 0.65 and state.trust > 0.45 and rng.random() < 0.35:
                    lines.append(rng.choice(["Por que você procura ele?", "Você quer justiça… ou quer vingança?", "E se achar, o que você faz?"]))

                for ln in lines:
                    state.history.append(("npc", ln))
                state.history = state.history[-8:]
                return lines, bool(end), state

            # NPC without that motivation: it still reacts coherently.
            text = rng.choice(
                [
                    "Se tem bandido por perto, eu prefiro não saber detalhes.",
                    "Esse assunto atrai coisa ruim.",
                    "Já ouvi falar… mas não tenho onde apontar.",
                ]
            )
            lines.append((pre + text).strip())
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, bool(end), state

        # Slot: asking what a merchant sells.
        if intent == "question" and npc.role == "mercador" and ("troca" in topics or any(k in (player_text or "").lower() for k in ("vende", "vender", "venda", "comprar", "compra", "preço", "preco", "custa", "valor"))):
            stock = rng.choice(
                [
                    "Água, sal, pano e agulha. Pouca coisa."
                    ,
                    "Vendo o que não pesa: sal, linha, óleo. E o que acaba: água."
                    ,
                    "Hoje? Pano, sal e umas lâminas ruins. Amanhã pode ser nada."
                ]
            )
            lines.append((pre + stock).strip())
            if npc.caution > 0.60 and rng.random() < 0.35:
                lines.append("E sem show. Negócio discreto dura mais.")
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: asking about the Ermos / places.
        if intent == "question" and ("lugar" in topics or "ermos" in self._tokens(player_text)):
            place_hint = rng.choice(
                [
                    "Ermos é vento e espaço. O perigo é você achar que tem controle.",
                    "Nos ermos, você vê longe… e é visto de volta.",
                    "Ermos não perdoa distração. Se for, vai cedo e volta leve.",
                ]
            )
            lines.append((pre + place_hint).strip())
            if npc.curiosity > 0.65 and rng.random() < 0.30:
                lines.append("Você quer atravessar… ou quer procurar alguma coisa lá?")
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: player mentions peace/calm.
        if "paz" in topics and intent in ("statement", "greeting", "thanks"):
            calm = rng.choice(
                [
                    "Paz aqui costuma ser só intervalo.",
                    "Se achou paz, não faz barulho com ela.",
                    "Paz é rara. Aproveita enquanto dura.",
                ]
            )
            lines.append((pre + calm).strip())
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Slot: offering help.
        if any(k in (player_text or "").lower() for k in ("posso te ajudar", "quer ajuda", "precisa de ajuda", "ajudo")):
            ask = rng.choice(
                [
                    "Se quer ajudar, não chama atenção. Só isso já ajuda.",
                    "Ajuda? Água e silêncio. O resto eu dou um jeito.",
                    "Ajuda é risco. Mas… fica de olho no caminho."
                ]
            )
            lines.append((pre + ask).strip())
            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]
            return lines, False, state

        # Structured, intent-aware logic (keeps a line of reasoning).
        base_reply: str | None = None
        if intent == "threat":
            base_reply = rng.choice(["Guarde isso.", "Não comigo.", "Baixe a voz. Ou vá embora."])
        elif intent == "insult":
            base_reply = rng.choice(["Fala direito.", "Corta isso.", "Não comigo."])
        elif intent == "greeting":
            base_reply = rng.choice(["Olá.", "Fala.", "Diga logo."])
        elif intent == "appease":
            base_reply = rng.choice(["Certo.", "Tá.", "Não precisa."])
        elif intent == "thanks":
            base_reply = rng.choice(["Certo.", "Não agradeça.", "Se isso te ajuda… siga."])
        elif intent == "silence":
            base_reply = rng.choice(["Entendi.", "Então não fale.", "Silêncio também fala."])
        elif intent == "question":
            if "perigo" in topics:
                base_reply = rng.choice(["Seguro é só intervalo.", "Evite ficar parado.", "Não confie no que parece calmo."])
            elif "tempo" in topics:
                base_reply = rng.choice(["O tempo aqui cobra.", "Relógio não ajuda.", "Dias passam… mas deixam marcas."])
            elif "troca" in topics and npc.role in ("mercador",):
                base_reply = rng.choice(["Troca depende do que você tem.", "Aqui moeda vale menos que água.", "Mostre. Sem pressa."])
            elif "ermos" in topics:
                base_reply = rng.choice(
                    [
                        "Ermos é vento e espaço. O erro é achar que está sozinho.",
                        "Nos ermos você enxerga longe… e é enxergado de volta.",
                        "Ermos dá sede rápido. Vai cedo e volta leve.",
                    ]
                )
            elif "lugar" in topics:
                base_reply = rng.choice([f"Em {where}, o caminho muda de humor.", "Olhe o chão antes do céu.", "Pergunte menos ao lugar. Ele cobra."])
            elif "identidade" in topics:
                base_reply = rng.choice(["Nome pesa.", "Sou alguém que ainda anda.", "Não importa quem eu fui."])
            else:
                base_reply = rng.choice(["Depende.", "Não tenho resposta limpa.", f"Em {where}, pergunta demais chama resposta errada."])

        if base_reply is not None:
            lines.append((pre + base_reply).strip() or "…")

            # Optional flavor line (only for verbose NPCs and only if agent passes quality filter).
            if not end and npc.verbosity > 0.80 and rng.random() < 0.22:
                seed = (hash(npc.npc_id) & 0xFFFF) + int(world_days) * 71 + state.turn * 31 + len(player_text or "")
                agent_lines = self._agent_dialogue(
                    game=game,
                    seed=seed,
                    max_lines=1,
                    ctx={
                        "mode": "npc_flavor",
                        "intent": intent,
                        "topics": set(topics),
                        "tone": "melancólico",
                        "emotion": "calma" if state.mood >= 0 else "cautela",
                        "npc_role": npc.role,
                        "npc_temperament": npc.temperament,
                        "npc_motivation": npc.motivation,
                        "place_type": place_type,
                        "territory": (territory or "").strip(),
                        "display_name": where,
                        "player_text": (player_text or "").strip(),
                        "history": list(state.history),
                    },
                )
                if agent_lines:
                    lines.append(agent_lines[0])

            for ln in lines:
                state.history.append(("npc", ln))
            state.history = state.history[-8:]

            # Farewell if ending.
            if end:
                if npc.temperament in ("tenso", "alerta"):
                    lines.append(rng.choice(["Chega. Vá.", "Não fique.", "Siga antes que mude."]))
                elif npc.warmth > 0.65 and state.trust > 0.55:
                    lines.append(rng.choice(["Boa sorte.", "Que o tempo te seja leve.", "Cuide dos passos."]))
                else:
                    lines.append(rng.choice(["Certo.", "Até.", "Vai."]))
                state.history.append(("npc", lines[-1]))
                state.history = state.history[-8:]

            return lines, bool(end), state

        # Statement / generic: allow agent to propose a single line, with hard quality gate.
        seed = (hash(npc.npc_id) & 0xFFFF) + int(world_days) * 71 + state.turn * 31 + len(player_text or "")
        agent_lines = self._agent_dialogue(
            game=game,
            seed=seed,
            max_lines=1,
            ctx={
                "mode": "npc_reply",
                "intent": intent,
                "topics": set(topics),
                "tone": "melancólico",
                "emotion": "calma" if state.mood >= 0 else "cautela",
                "npc_role": npc.role,
                "npc_temperament": npc.temperament,
                "npc_motivation": npc.motivation,
                "place_type": place_type,
                "territory": (territory or "").strip(),
                "display_name": where,
                "player_text": (player_text or "").strip(),
                "history": list(state.history),
            },
        )
        if agent_lines:
            line = agent_lines[0]
        else:
            line = rng.choice(["Entendo.", "Certo.", "Pode ser."])
        lines.append((pre + line).strip() or "…")

        # Farewell if ending.
        if end:
            lines.append(rng.choice(["Certo.", "Até.", "Vai."]))

        for ln in lines:
            state.history.append(("npc", ln))
        state.history = state.history[-8:]

        return lines, bool(end), state

    # Backwards-compatible helpers (used by older call sites)
    def greeting(self, *, game: Any, npc: NPC, place_type: str, territory: str, display_name: str, world_days: int) -> str:
        state = self.new_dialogue(npc=npc)
        text, _ = self.start_dialogue(
            game=game,
            npc=npc,
            state=state,
            place_type=place_type,
            territory=territory,
            display_name=display_name,
            world_days=world_days,
        )
        return text

    def reply(self, *, game: Any, npc: NPC, player_text: str, place_type: str, territory: str, display_name: str, world_days: int) -> str:
        state = self.new_dialogue(npc=npc)
        lines, _, _ = self.respond(
            game=game,
            npc=npc,
            state=state,
            player_text=player_text,
            place_type=place_type,
            territory=territory,
            display_name=display_name,
            world_days=world_days,
        )
        return lines[0] if lines else "…"

    def farewell(self, *, game: Any, npc: NPC, place_type: str, territory: str, display_name: str, world_days: int) -> str:
        # Kept for compatibility; real farewell is produced by respond(..., end=True)
        rng = self._rng_for(npc, world_days, 89)
        if npc.temperament in ("tenso", "alerta"):
            return rng.choice(["Chega. Vá.", "Não fique.", "Siga antes que mude."])
        if npc.warmth > 0.65:
            return rng.choice(["Boa sorte.", "Que o tempo te seja leve.", "Cuide dos passos."])
        return rng.choice(["Certo.", "Até.", "Vai."])
