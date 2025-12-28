from __future__ import annotations

import json
import math
import os
import pickle
import random
import re
import unicodedata
from dataclasses import dataclass
from typing import Any


_TOKEN_RE = re.compile(r"[a-zà-ú]+", re.IGNORECASE)


_STOPWORDS = {
    "a",
    "o",
    "os",
    "as",
    "um",
    "uma",
    "uns",
    "umas",
    "de",
    "do",
    "da",
    "dos",
    "das",
    "no",
    "na",
    "nos",
    "nas",
    "em",
    "para",
    "por",
    "com",
    "sem",
    "e",
    "ou",
    "que",
    "não",
    "nao",
    "mais",
    "menos",
    "muito",
    "pouco",
    "aqui",
    "ali",
    "ao",
    "à",
    "às",
    "aos",
}


def _clamp01(x: float) -> float:
    return float(max(0.0, min(1.0, x)))


def _tokenize(text: str, *, max_ngram: int = 2) -> list[str]:
    tokens = [t.lower() for t in _TOKEN_RE.findall(text or "")]
    base = [t for t in tokens if t not in _STOPWORDS and len(t) >= 2]
    if max_ngram <= 1 or len(base) < 2:
        return base

    # Add simple bigrams to improve context matching (still offline/lightweight).
    out = list(base)
    for i in range(len(base) - 1):
        out.append(f"{base[i]}_{base[i+1]}")
    return out


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter <= 0:
        return 0.0
    return inter / float(len(a | b) or 1)


def _now_iso() -> str:
    # Keep it dependency-free.
    try:
        import datetime as _dt

        return _dt.datetime.now().isoformat(timespec="seconds")
    except Exception:
        return ""


@dataclass
class _VectorStore:
    sentences: list[str]
    vocab: dict[str, int]
    idf: list[float]
    vectors: list[dict[int, float]]  # normalized sparse tf-idf


def _tfidf_vector(text: str, *, vocab: dict[str, int], idf: list[float]) -> dict[int, float]:
    counts: dict[int, int] = {}
    for tok in _tokenize(text):
        idx = vocab.get(tok)
        if idx is None:
            continue
        counts[idx] = counts.get(idx, 0) + 1

    if not counts:
        return {}

    # tf-idf
    vec: dict[int, float] = {}
    norm2 = 0.0
    for idx, tf in counts.items():
        w = float(tf) * float(idf[idx])
        vec[idx] = w
        norm2 += w * w

    norm = math.sqrt(norm2) if norm2 > 0 else 1.0
    for idx in list(vec.keys()):
        vec[idx] = vec[idx] / norm
    return vec


def _cosine_sparse(a: dict[int, float], b: dict[int, float]) -> float:
    if not a or not b:
        return 0.0
    # iterate smaller
    if len(a) > len(b):
        a, b = b, a
    s = 0.0
    for idx, wa in a.items():
        wb = b.get(idx)
        if wb is not None:
            s += wa * wb
    return s


def _load_json(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _sanitize_text(text: str) -> str:
    s = str(text or "")
    if "\x00" in s:
        s = s.replace("\x00", "")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    # Drop other control chars except \n and \t
    out_chars: list[str] = []
    for ch in s:
        o = ord(ch)
        if ch in ("\n", "\t"):
            out_chars.append(ch)
        elif o < 32:
            continue
        else:
            out_chars.append(ch)
    s = "".join(out_chars)
    try:
        s = unicodedata.normalize("NFC", s)
    except Exception:
        pass
    return s


def _read_corpus(path: str) -> list[str]:
    # Be permissive with encodings (Windows editors sometimes save cp1252).
    raw = ""
    for enc in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            with open(path, "r", encoding=enc, errors="replace") as f:
                raw = f.read()
            break
        except Exception:
            raw = ""
    raw = _sanitize_text(raw)
    lines = [ln.strip() for ln in raw.splitlines()]

    # Keep only non-empty and reasonably short lines
    out: list[str] = []
    for ln in lines:
        if not ln:
            continue
        ln = _sanitize_text(ln)
        if len(ln) > 240:
            ln = ln[:240].rstrip()
        out.append(ln)
    return out


def _build_store(sentences: list[str]) -> _VectorStore:
    # vocab + df
    df: dict[str, int] = {}
    docs_tokens: list[set[str]] = []
    for s in sentences:
        toks = set(_tokenize(s))
        docs_tokens.append(toks)
        for t in toks:
            df[t] = df.get(t, 0) + 1

    vocab: dict[str, int] = {t: i for i, t in enumerate(sorted(df.keys()))}
    n = max(1, len(sentences))

    idf: list[float] = [0.0] * len(vocab)
    for tok, idx in vocab.items():
        dfi = df.get(tok, 0)
        # smooth idf
        idf[idx] = math.log((n + 1) / (dfi + 1)) + 1.0

    vectors: list[dict[int, float]] = []
    for s in sentences:
        vectors.append(_tfidf_vector(s, vocab=vocab, idf=idf))

    return _VectorStore(sentences=sentences, vocab=vocab, idf=idf, vectors=vectors)


def _stable_seed(text: str) -> int:
    # deterministic across runs/platforms
    import hashlib

    h = hashlib.md5((text or "").encode("utf-8")).digest()
    return int.from_bytes(h[:4], "little", signed=False)


class NarrativeAgent:
    """Offline/simple narrative generator.

    - Uses a short local corpus as the "DNA" of the game's voice.
    - Builds a tiny TF-IDF vector store once and caches it on disk.
    - Generates text by selecting nearby lines and recombining lightly.
    """

    def __init__(self, config: Any):
        self.config = config

        root = os.path.dirname(os.path.dirname(__file__))
        self._corpus_path = os.path.join(root, "assets", "narrative", "corpus.txt")
        self._dialogue_corpus_path = os.path.join(root, "assets", "narrative", "dialogue_corpus.txt")
        self._rules_path = os.path.join(root, "assets", "narrative", "style_rules.json")
        # v2 forces rebuild when vectorization changes (e.g. bigrams).
        self._store_path = os.path.join(root, "assets", "narrative", "vector_store_v2.pkl")
        self._dialogue_store_path = os.path.join(root, "assets", "narrative", "dialogue_vector_store_v2.pkl")

        self._rules = _load_json(
            self._rules_path,
            {
                "max_length": 240,
                "avoid_words": ["herói", "destino", "salvar"],
                "punctuation_bias": "short",
                "line_break_chance": 0.25,
                "ellipsis_chance": 0.18,
            },
        )

        self._sentences = _read_corpus(self._corpus_path)
        self._dialogue_sentences = _read_corpus(self._dialogue_corpus_path)
        self._store: _VectorStore | None = None
        self._dialogue_store: _VectorStore | None = None

    def _ensure_store(self) -> None:
        if self._store is not None:
            return

        # Try load cached store
        try:
            with open(self._store_path, "rb") as f:
                self._store = pickle.load(f)
                return
        except Exception:
            self._store = None

        # Build and cache (first run only)
        if not self._sentences:
            self._store = _VectorStore(sentences=[], vocab={}, idf=[], vectors=[])
            return

        self._store = _build_store(self._sentences)
        try:
            os.makedirs(os.path.dirname(self._store_path), exist_ok=True)
            with open(self._store_path, "wb") as f:
                pickle.dump(self._store, f)
        except Exception:
            # Cache failure shouldn't break gameplay
            pass

    def _ensure_dialogue_store(self) -> None:
        if self._dialogue_store is not None:
            return

        # Try load cached store
        try:
            with open(self._dialogue_store_path, "rb") as f:
                self._dialogue_store = pickle.load(f)
                return
        except Exception:
            self._dialogue_store = None

        # Build and cache
        if not self._dialogue_sentences:
            self._dialogue_store = _VectorStore(sentences=[], vocab={}, idf=[], vectors=[])
            return

        self._dialogue_store = _build_store(self._dialogue_sentences)
        try:
            os.makedirs(os.path.dirname(self._dialogue_store_path), exist_ok=True)
            with open(self._dialogue_store_path, "wb") as f:
                pickle.dump(self._dialogue_store, f)
        except Exception:
            pass

    def _arrival_prefix(self, place_type: str, display_name: str) -> str:
        # Simple Portuguese articles for known place types.
        pt = (place_type or "").strip().lower()
        article = "a"
        if pt in {"castelo", "porto"}:
            article = "ao"
        elif pt in {"prados", "bosques", "ermos"}:
            article = "aos"
        elif pt in {"terras", "ruínas", "colinas", "fendas"}:
            article = "às"

        # display_name is already capitalized
        # Use lowercased version in the sentence.
        name = (display_name or "").strip()
        name_lc = name[:1].lower() + name[1:] if name else "lugar"
        return f"Você chega {article} {name_lc}."

    def _seed_phrase(self, ctx: dict[str, Any]) -> str:
        # Build a query string that biases retrieval.
        parts: list[str] = []
        for k in ("type", "era", "tone", "emotion", "place_type", "territory"):
            v = ctx.get(k)
            if isinstance(v, str) and v.strip():
                parts.append(v.strip())
        if ctx.get("display_name"):
            parts.append(str(ctx["display_name"]))
        return " ".join(parts) or "chegada"

    def _dialogue_seed_phrase(self, ctx: dict[str, Any]) -> str:
        parts: list[str] = []
        for k in (
            "mode",
            "intent",
            "npc_role",
            "npc_temperament",
            "tone",
            "emotion",
            "place_type",
            "territory",
        ):
            v = ctx.get(k)
            if isinstance(v, str) and v.strip():
                parts.append(v.strip())

        # Input and light history strongly bias retrieval.
        player_text = (ctx.get("player_text") or "").strip()
        if player_text:
            parts.append(player_text)

        history = ctx.get("history")
        if isinstance(history, list) and history:
            # only last few lines (avoid giant queries)
            tail = history[-6:]
            for item in tail:
                try:
                    spk, txt = item
                except Exception:
                    continue
                txt = str(txt or "").strip()
                if not txt:
                    continue
                parts.append(txt)

        if ctx.get("display_name"):
            parts.append(str(ctx["display_name"]))
        return " ".join(parts) or "fala"

    def _split_dialogue_lines(self, text: str, *, max_lines: int) -> list[str]:
        s = _sanitize_text(text).strip()
        if not s:
            return []

        # Prefer explicit newlines first.
        raw_lines = [ln.strip() for ln in s.split("\n") if ln.strip()]
        if len(raw_lines) >= 2:
            return raw_lines[: max(1, int(max_lines))]

        # Otherwise, split into up to N sentences.
        chunks = re.split(r"(?<=[\.!\?])\s+", s)
        out: list[str] = []
        for c in chunks:
            c = c.strip()
            if not c:
                continue
            out.append(c)
            if len(out) >= max(1, int(max_lines)):
                break
        return out or [s]

    def _postprocess_dialogue(self, text: str, rng: random.Random) -> str:
        rules = self._rules or {}
        max_len = int(rules.get("dialogue_max_length", rules.get("max_length", 180)) or 180)
        avoid = {str(w).lower() for w in (rules.get("avoid_words") or [])}

        out = _sanitize_text(text)

        # Dialogue should never look like travel narration.
        out = re.sub(r"^\s*você\s+chega\.?\s*", "", out, flags=re.IGNORECASE)
        out = re.sub(r"^\s*você\s+chega\s+[^\.]+\.\s*", "", out, flags=re.IGNORECASE)

        # Light ellipsis / breaks (lower probability than travel text).
        if rng.random() < float(rules.get("dialogue_ellipsis_chance", 0.10) or 0.10):
            if "..." not in out and rng.random() < 0.6:
                out = out.rstrip(". ") + "…"

        if rng.random() < float(rules.get("dialogue_line_break_chance", 0.10) or 0.10):
            for sep in (". ", " — ", "; "):
                if sep in out:
                    left, right = out.split(sep, 1)
                    out = left.strip() + "\n" + right.strip()
                    break

        lowered = out.lower()
        for w in avoid:
            if w and w in lowered:
                out = out.replace(w, "")
                lowered = out.lower()

        out = out.strip()
        if len(out) > max_len:
            out = out[: max_len - 1].rstrip() + "…"
        return out

    def _dialogue_quality_score(self, ctx: dict[str, Any], *, candidate: str, similarity: float) -> float:
        """Heuristic quality score in [0..1].

        This is not ML training; it's an offline filter to reduce nonsense.
        """
        cand = _sanitize_text(candidate).strip()
        if not cand:
            return 0.0

        s = _clamp01(float(similarity))

        # Too short tends to be unhelpful.
        if len(cand) < 8:
            s -= 0.18

        # Penalize very generic replies for non-empty user inputs.
        player_text = str(ctx.get("player_text") or "").strip()
        intent = str(ctx.get("intent") or "").strip().lower()
        cand_low = cand.lower()
        generic_markers = (
            "depende",
            "talvez",
            "não sei",
            "nao sei",
            "sei lá",
            "sei la",
            "tanto faz",
            "ok",
        )
        if player_text and intent not in ("silence", "goodbye"):
            if any(m in cand_low for m in generic_markers):
                s -= 0.22

        # Reward alignment with intent/topics when they are explicit.
        topics = ctx.get("topics")
        if isinstance(topics, (set, list, tuple)):
            tset = {str(t).lower() for t in topics}
        else:
            tset = set()

        if intent == "question":
            # Encourage answers that contain concrete hints.
            if any(w in cand_low for w in ("onde", "em ", "perto", "longe", "evite", "siga", "não")):
                s += 0.06
        if "perigo" in tset:
            if any(w in cand_low for w in ("perigo", "seguro", "evite", "não", "cuidado")):
                s += 0.06
        if "tempo" in tset:
            if any(w in cand_low for w in ("tempo", "dias", "relóg", "relog", "ano")):
                s += 0.06
        if "lugar" in tset:
            if any(w in cand_low for w in ("aqui", "lugar", "caminho", "ruína", "porto", "castelo")):
                s += 0.06

        # Penalize if it looks like travel narration.
        if cand_low.startswith("você chega") or cand_low.startswith("voce chega"):
            s -= 0.35

        # Hard-penalize meta / fourth-wall leaks.
        # This should almost never appear in the corpus, but protects against accidental matches.
        meta_markers = (
            "chatgpt",
            "openai",
            "inteligência artificial",
            "inteligencia artificial",
            "bot",
            "prompt",
            "developer",
            "desenvolvedor",
            "instruções",
            "instrucoes",
            "código",
            "codigo",
            "python",
            "pygame",
            "token",
            "dataset",
            "llm",
            "slm",
            "quarta parede",
        )
        if any(m in cand_low for m in meta_markers):
            s -= 0.60

        return _clamp01(s)

    def _log_dialogue(self, payload: dict[str, Any]) -> None:
        try:
            rules = self._rules or {}
            if not bool(rules.get("dialogue_log", True)):
                return
            root = os.path.dirname(os.path.dirname(__file__))
            path = os.path.join(root, "assets", "narrative", "dialogue_feedback.jsonl")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        except Exception:
            return

    def _postprocess(self, text: str, rng: random.Random) -> str:
        rules = self._rules or {}
        max_len = int(rules.get("max_length", 240) or 240)
        avoid = {str(w).lower() for w in (rules.get("avoid_words") or [])}

        # Small controlled synonym swaps
        swaps = [
            ("vento", "ar"),
            ("peso", "pressão"),
            ("bruma", "névoa"),
            ("poeira", "pó"),
        ]
        out = _sanitize_text(text)
        for a, b in swaps:
            if rng.random() < 0.15:
                out = re.sub(rf"\b{re.escape(a)}\b", b, out, flags=re.IGNORECASE)

        # Ellipsis and line breaks
        if rng.random() < float(rules.get("ellipsis_chance", 0.18) or 0.18):
            out = out.replace(",", " —", 1) if "," in out else out
            if "..." not in out and rng.random() < 0.5:
                out = out + "..."

        if rng.random() < float(rules.get("line_break_chance", 0.25) or 0.25):
            # break roughly in the middle at a punctuation boundary
            for sep in (". ", " — ", "; "):
                if sep in out:
                    left, right = out.split(sep, 1)
                    out = left.strip() + "\n" + right.strip()
                    break

        # Avoid forbidden words
        lowered = out.lower()
        for w in avoid:
            if w and w in lowered:
                out = out.replace(w, "",)
                lowered = out.lower()

        out = out.strip()
        if len(out) > max_len:
            out = out[: max_len - 1].rstrip() + "…"
        return out

    def generate(self, ctx: dict[str, Any], *, seed: int | None = None) -> str:
        self._ensure_store()
        store = self._store
        if store is None or not store.sentences:
            return _sanitize_text("Você chega. O mundo continua.")

        display_name = str(ctx.get("display_name") or "")
        place_type = str(ctx.get("place_type") or "")

        # Deterministic randomness per node/time if caller provides seed.
        if seed is None:
            seed = _stable_seed(self._seed_phrase(ctx))
        rng = random.Random(int(seed))

        prefix = self._arrival_prefix(place_type, display_name) if display_name else "Você chega."
        prefix = _sanitize_text(prefix)

        query = self._seed_phrase(ctx)
        qv = _tfidf_vector(query, vocab=store.vocab, idf=store.idf)

        scored: list[tuple[float, int]] = []
        for i, sv in enumerate(store.vectors):
            scored.append((_cosine_sparse(qv, sv), i))
        scored.sort(key=lambda t: t[0], reverse=True)

        top = [idx for _, idx in scored[: min(12, len(scored))]]
        if not top:
            body = rng.choice(store.sentences)
            return self._postprocess(prefix + " " + _sanitize_text(body), rng)

        # Pick 1-2 lines from the top bucket and recombine.
        picks = [rng.choice(top)]
        if rng.random() < 0.55 and len(top) >= 2:
            picks.append(rng.choice([i for i in top if i != picks[0]]))

        parts: list[str] = []
        for pi in picks:
            s = store.sentences[pi].strip()
            if s:
                parts.append(s)

        body = " ".join(parts)
        text = prefix + " " + _sanitize_text(body)
        return self._postprocess(text, rng)

    def generate_dialogue(self, ctx: dict[str, Any], *, seed: int | None = None, max_lines: int = 2) -> list[str]:
        """Generate short spoken-like lines for NPC dialogue.

        This uses a separate dialogue corpus so the output doesn't sound like travel narration.
        """
        self._ensure_dialogue_store()
        store = self._dialogue_store
        if store is None or not store.sentences:
            # Graceful fallback
            fallback = _sanitize_text("Certo.")
            return [fallback]

        if seed is None:
            seed = _stable_seed(self._dialogue_seed_phrase(ctx))
        rng = random.Random(int(seed))

        query = self._dialogue_seed_phrase(ctx)
        qv = _tfidf_vector(query, vocab=store.vocab, idf=store.idf)

        scored: list[tuple[float, int]] = []
        for i, sv in enumerate(store.vectors):
            scored.append((_cosine_sparse(qv, sv), i))
        scored.sort(key=lambda t: t[0], reverse=True)

        # Build anti-echo / anti-repeat filters.
        player_text = str(ctx.get("player_text") or "").strip()
        player_toks = set(_tokenize(player_text))

        banned_texts: set[str] = set()
        banned_toks: list[set[str]] = []
        history = ctx.get("history")
        if isinstance(history, list) and history:
            for item in history[-8:]:
                try:
                    spk, txt = item
                except Exception:
                    continue
                if str(spk) != "npc":
                    continue
                t = str(txt or "").strip()
                if not t:
                    continue
                banned_texts.add(t.lower())
                banned_toks.append(set(_tokenize(t)))

        def allowed_sentence(s: str) -> bool:
            s_clean = _sanitize_text(s).strip()
            if not s_clean:
                return False
            s_low = s_clean.lower()
            if s_low in banned_texts:
                return False

            stoks = set(_tokenize(s_clean))

            # Avoid echoing the player's own text.
            if player_toks and _jaccard(stoks, player_toks) >= 0.62:
                return False

            # Avoid repeating recently-used NPC sentences.
            for bt in banned_toks:
                if bt and _jaccard(stoks, bt) >= 0.80:
                    return False
            return True

        rules = self._rules or {}
        min_quality = float(rules.get("dialogue_quality_min", 0.44) or 0.44)
        sample_n = int(rules.get("dialogue_candidates", 18) or 18)

        # Candidate pool: larger top-K for better recall.
        topk = min(90, len(scored))
        candidates: list[tuple[float, int]] = []
        for score, idx in scored[:topk]:
            if allowed_sentence(store.sentences[idx]):
                candidates.append((float(score), int(idx)))

        if not candidates:
            # Fallback: pick any non-banned sentence.
            fallback_pool = [s for s in store.sentences if s and s.strip() and s.strip().lower() not in banned_texts]
            text = rng.choice(fallback_pool) if fallback_pool else rng.choice(store.sentences)
            text = self._postprocess_dialogue(text, rng)
            return self._split_dialogue_lines(text, max_lines=max_lines)

        def weighted_pick(pool: list[tuple[float, int]]) -> int:
            # Weight by similarity but keep some randomness.
            weights: list[float] = []
            for sc, _ in pool:
                w = (max(0.0, sc) + 0.06) ** 2
                weights.append(w)
            total = sum(weights) or 1.0
            r = rng.random() * total
            acc = 0.0
            for (sc, idx), w in zip(pool, weights):
                acc += w
                if acc >= r:
                    return idx
            return pool[0][1]

        # Choose the best line by heuristic quality (rerank), not just similarity.
        chosen_lines: list[str] = []
        used_idxs: set[int] = set()
        local_ban_toks: list[set[str]] = list(banned_toks)

        quality_debug: list[dict[str, Any]] = []

        for _ in range(max(1, int(max_lines))):
            pool: list[tuple[float, int]] = []
            for sc, idx in candidates:
                if idx in used_idxs:
                    continue
                s = store.sentences[idx]
                st = set(_tokenize(s))
                if any(bt and _jaccard(st, bt) >= 0.78 for bt in local_ban_toks):
                    continue
                pool.append((sc, idx))
            if not pool:
                break

            # Sample a few and pick best by quality.
            sample: list[tuple[float, int]] = []
            tries = min(max(6, sample_n), len(pool))
            for _k in range(tries):
                idx = weighted_pick(pool)
                # find score for idx
                sc = 0.0
                for sc0, idx0 in pool:
                    if idx0 == idx:
                        sc = float(sc0)
                        break
                sample.append((sc, idx))

            best_q = -1.0
            best_sc = 0.0
            best_idx = sample[0][1]
            for sc, idx in sample:
                cand = self._postprocess_dialogue(store.sentences[idx], rng)
                q = self._dialogue_quality_score(ctx, candidate=cand, similarity=float(sc))
                if q > best_q:
                    best_q = q
                    best_sc = float(sc)
                    best_idx = int(idx)

            used_idxs.add(best_idx)
            line = self._postprocess_dialogue(store.sentences[best_idx], rng)
            qline = self._dialogue_quality_score(ctx, candidate=line, similarity=float(best_sc))
            quality_debug.append({"idx": best_idx, "sim": float(best_sc), "q": float(qline), "text": line[:120]})
            if qline < min_quality:
                # Signal caller to use its rule-based fallback.
                self._log_dialogue(
                    {
                        "ts": _now_iso(),
                        "ok": False,
                        "reason": "low_quality",
                        "q_min": float(min_quality),
                        "chosen_q": float(qline),
                        "ctx": {
                            "mode": ctx.get("mode"),
                            "intent": ctx.get("intent"),
                            "npc_role": ctx.get("npc_role"),
                            "npc_temperament": ctx.get("npc_temperament"),
                            "npc_motivation": ctx.get("npc_motivation"),
                            "player_text": str(ctx.get("player_text") or "")[:240],
                        },
                        "candidates": quality_debug[-5:],
                    }
                )
                return [""]

            if line:
                chosen_lines.append(line)
                local_ban_toks.append(set(_tokenize(line)))

        # If postprocess introduced newlines, split them.
        final: list[str] = []
        for ln in chosen_lines:
            split_limit = 1 if int(max_lines) <= 1 else 2
            final.extend(self._split_dialogue_lines(ln, max_lines=split_limit))
            if len(final) >= max(1, int(max_lines)):
                break

        out = final[: max(1, int(max_lines))]
        self._log_dialogue(
            {
                "ts": _now_iso(),
                "ok": True if out else False,
                "ctx": {
                    "mode": ctx.get("mode"),
                    "intent": ctx.get("intent"),
                    "npc_role": ctx.get("npc_role"),
                    "npc_temperament": ctx.get("npc_temperament"),
                    "npc_motivation": ctx.get("npc_motivation"),
                    "player_text": str(ctx.get("player_text") or "")[:240],
                },
                "chosen": out,
                "debug": quality_debug[-6:],
            }
        )
        return out or [""]
