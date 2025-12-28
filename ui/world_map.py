from __future__ import annotations

import os
import random
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set, Tuple

import pygame

from ui.deco import draw_art_deco_frame


@dataclass
class MapNode:
    id: int
    x: float  # world coords in [0..1]
    y: float  # world coords in [0..1]
    neighbors: List[int] = field(default_factory=list)


@dataclass(frozen=True)
class MapNodeInfo:
    node_id: int
    area_id: int
    territory: str
    place_type: str
    display_name: str


class WorldMap:
    """A lightweight world-map view.

    - Uses a background image (assets/map.png)
    - Generates >=100 nodes distributed across the map
    - Only renders nodes within a radius of the current node
    """

    def __init__(
        self,
        image_path: str,
        node_count: int = 120,
        seed: int = 1337,
    ):
        self.image_path = image_path
        self.node_count = max(100, int(node_count))
        self.seed = seed

        self._rng = random.Random(seed)

        self._base_image: Optional[pygame.Surface] = None
        self._scaled_cache: Dict[float, pygame.Surface] = {}
        self._warped_cache: Dict[Tuple[float, str], pygame.Surface] = {}

        self.nodes: List[MapNode] = []
        self.current_node_id: int = 0

        # Narrative/world meta (deterministic by seed)
        self._node_info: Dict[int, MapNodeInfo] = {}
        self._area_names: Dict[int, str] = {}

        self._load_image()
        self._generate_nodes()
        self._connect_nodes(k=5)
        self._assign_areas_and_names()
        self.current_node_id = self._pick_start_node()

    def get_node_info(self, node_id: int) -> Optional[MapNodeInfo]:
        return self._node_info.get(int(node_id))

    def get_node_display_name(self, node_id: int) -> str:
        info = self.get_node_info(node_id)
        return info.display_name if info else "(desconhecido)"

    def get_node_territory(self, node_id: int) -> str:
        info = self.get_node_info(node_id)
        return info.territory if info else ""

    def get_node_place_type(self, node_id: int) -> str:
        info = self.get_node_info(node_id)
        return info.place_type if info else ""

    def _load_image(self) -> None:
        if os.path.exists(self.image_path):
            try:
                self._base_image = pygame.image.load(self.image_path).convert_alpha()
            except Exception:
                self._base_image = None

    def _image_size(self) -> Tuple[int, int]:
        if self._base_image is not None:
            return self._base_image.get_width(), self._base_image.get_height()
        # placeholder canvas size
        return 1024, 1024

    def _generate_nodes(self) -> None:
        # Spread nodes across the map area with a minimum separation so
        # the "closest" nodes are fewer and more meaningful.
        # Smaller margin to spread nodes across almost the whole image.
        margin = 0.04
        self.nodes = []

        # Try to place nodes with rejection sampling. If it gets too hard,
        # gently relax the minimum distance.
        # Smaller min distance to make node clusters much denser.
        min_dist = 0.022
        attempts = 0
        max_attempts = 120000

        while len(self.nodes) < self.node_count and attempts < max_attempts:
            attempts += 1
            x = self._rng.uniform(margin, 1.0 - margin)
            y = self._rng.uniform(margin, 1.0 - margin)

            ok = True
            for n in self.nodes:
                dx = n.x - x
                dy = n.y - y
                if dx * dx + dy * dy < (min_dist * min_dist):
                    ok = False
                    break

            if ok:
                self.nodes.append(MapNode(id=len(self.nodes), x=x, y=y))

            # Relax every so often if we're stuck.
            if attempts % 12000 == 0 and len(self.nodes) < self.node_count:
                min_dist *= 0.90

        # Fallback: if we didn't reach the target, fill remaining randomly.
        while len(self.nodes) < self.node_count:
            x = self._rng.uniform(margin, 1.0 - margin)
            y = self._rng.uniform(margin, 1.0 - margin)
            self.nodes.append(MapNode(id=len(self.nodes), x=x, y=y))

    def remap(self, *, node_count: int | None = None) -> None:
        """Rebuild all nodes and metadata.

        This is intentionally deterministic for a given seed.
        """
        if node_count is not None:
            self.node_count = max(100, int(node_count))

        # Reset RNG to keep deterministic layouts for the same seed.
        self._rng = random.Random(self.seed)

        self._generate_nodes()
        self._connect_nodes(k=5)
        self._assign_areas_and_names()
        self.current_node_id = self._pick_start_node()

    def radius_norm_for_rect(self, rect: pygame.Rect, *, zoom: float, margin_px: int = 36) -> float:
        """Compute a radius_norm that roughly fits inside the given rect at the given zoom.

        Used to guarantee that nodes picked as "visible" are actually on-screen.
        """
        img_w, img_h = self._image_size()
        zoom = max(0.1, float(zoom))
        # Visible half-size in world coords (normalized)
        half_w_px = max(1.0, (float(rect.width) / 2.0) - float(margin_px))
        half_h_px = max(1.0, (float(rect.height) / 2.0) - float(margin_px))
        rw = half_w_px / (float(img_w) * zoom)
        rh = half_h_px / (float(img_h) * zoom)
        return float(max(0.01, min(rw, rh)))

    def _connect_nodes(self, k: int = 3) -> None:
        # Connect each node to its k nearest neighbors.
        k = max(1, int(k))
        for node in self.nodes:
            node.neighbors.clear()

        def dist2(a: MapNode, b: MapNode) -> float:
            dx = a.x - b.x
            dy = a.y - b.y
            return dx * dx + dy * dy

        for node in self.nodes:
            others = sorted(
                (other for other in self.nodes if other.id != node.id),
                key=lambda o: dist2(node, o),
            )
            for other in others[:k]:
                if other.id not in node.neighbors:
                    node.neighbors.append(other.id)
                if node.id not in other.neighbors:
                    other.neighbors.append(node.id)

    def _assign_areas_and_names(self) -> None:
        """Assign each node to a main area by proximity and generate names.

        Goal:
        - Split nodes into a few main territories (areas)
        - Name each node by type + territory: e.g. 'Prados de Cinzas'
        Deterministic by self.seed.
        """
        if not self.nodes:
            self._node_info = {}
            self._area_names = {}
            return

        def dist2(a: MapNode, b: MapNode) -> float:
            dx = a.x - b.x
            dy = a.y - b.y
            return dx * dx + dy * dy

        # Choose a few anchors using farthest-point sampling for good spread.
        area_count = 7
        area_count = max(3, min(area_count, max(3, len(self.nodes) // 12)))

        anchors: List[int] = []
        anchors.append(self._rng.randrange(0, len(self.nodes)))
        while len(anchors) < area_count:
            best_id = anchors[0]
            best_score = -1.0
            for n in self.nodes:
                # score = distance to closest anchor
                min_d = 1e9
                for aid in anchors:
                    d = dist2(n, self.nodes[aid])
                    if d < min_d:
                        min_d = d
                if min_d > best_score:
                    best_score = min_d
                    best_id = n.id
            if best_id in anchors:
                break
            anchors.append(best_id)

        # Territory name pool (short, evocative, non-specific)
        territories = [
            "Cinzas",
            "Névoa",
            "Sal",
            "Ferro",
            "Carvão",
            "Vidro",
            "Vento",
            "Lodo",
            "Bruma",
            "Ecos",
            "Fendas",
            "Limiar",
            "Lâminas",
            "Argila",
            "Sombra",
            "Cal",
            "Cobre",
            "Silêncio",
            "Marés",
            "Pó",
        ]

        self._area_names = {}
        for i, anchor_id in enumerate(anchors):
            territory = territories[i % len(territories)]
            self._area_names[i] = territory

        # Assign nodes to nearest anchor
        node_to_area: Dict[int, int] = {}
        for n in self.nodes:
            best_area = 0
            best_d = 1e9
            for area_id, anchor_id in enumerate(anchors):
                d = dist2(n, self.nodes[anchor_id])
                if d < best_d:
                    best_d = d
                    best_area = area_id
            node_to_area[n.id] = best_area

        # Precompute distance percentiles per area (to choose place types)
        area_dists: Dict[int, List[float]] = {i: [] for i in range(len(anchors))}
        for nid, area_id in node_to_area.items():
            d = dist2(self.nodes[nid], self.nodes[anchors[area_id]])
            area_dists[area_id].append(d)
        for aid in area_dists:
            area_dists[aid].sort()

        def percentile(area_id: int, d: float) -> float:
            arr = area_dists.get(area_id) or [d]
            if not arr:
                return 0.0
            # simple rank-based percentile
            lo, hi = 0, len(arr)
            while lo < hi:
                mid = (lo + hi) // 2
                if arr[mid] < d:
                    lo = mid + 1
                else:
                    hi = mid
            return lo / max(1, (len(arr) - 1))

        # Types used in node naming. Keep to the requested pattern.
        core_types = ["Terras", "Prados", "Bosques", "Colinas", "Ruínas", "Porto", "Castelo"]

        def pick_place_type(*, area_id: int, node_id: int, is_anchor: bool, p: float) -> str:
            # Anchors are the "Castelo" by default.
            if is_anchor:
                return "Castelo"

            # Deterministic variation per node.
            local_rng = random.Random((self.seed * 1000003) ^ (area_id * 9176) ^ (node_id * 1315423911))

            if p <= 0.18:
                choices = ["Prados", "Terras", "Bosques"]
            elif p <= 0.55:
                choices = ["Terras", "Colinas", "Prados"]
            else:
                choices = ["Ruínas", "Fendas", "Ermos", "Porto"]

            # Keep within known pattern by mapping "Fendas/Ermos" into a safe set.
            mapped = []
            for c in choices:
                if c in ("Fendas", "Ermos"):
                    mapped.append(c)
                else:
                    mapped.append(c)

            return local_rng.choice(mapped)

        self._node_info = {}
        for n in self.nodes:
            area_id = node_to_area.get(n.id, 0)
            territory = self._area_names.get(area_id, "Cinzas")
            anchor_id = anchors[area_id]
            d = dist2(n, self.nodes[anchor_id])
            p = percentile(area_id, d)
            is_anchor = n.id == anchor_id
            place_type = pick_place_type(area_id=area_id, node_id=n.id, is_anchor=is_anchor, p=p)
            display_name = f"{place_type} de {territory}"
            self._node_info[n.id] = MapNodeInfo(
                node_id=n.id,
                area_id=area_id,
                territory=territory,
                place_type=place_type,
                display_name=display_name,
            )

    def _pick_start_node(self) -> int:
        # Start near center.
        cx, cy = 0.5, 0.5
        best = 0
        best_d = 1e9
        for n in self.nodes:
            d = (n.x - cx) ** 2 + (n.y - cy) ** 2
            if d < best_d:
                best = n.id
                best_d = d
        return best

    def _pick_nearest_to(self, ax: float, ay: float) -> int:
        best = 0
        best_d = 1e9
        for n in self.nodes:
            d = (n.x - ax) ** 2 + (n.y - ay) ** 2
            if d < best_d:
                best = n.id
                best_d = d
        return best

    def pick_start_node_for_start_label(self, start_label: str) -> int:
        """Pick a deterministic start node based on the character's 'onde começar' choice.

        The nodes themselves are already deterministic (fixed seed). This method maps
        the 3 known start labels to 3 different anchors on the map.
        """
        label = (start_label or "").strip().lower()

        # Anchors chosen to be distinct and stable.
        anchors = {
            "refúgio de cinzas": (0.28, 0.28),
            "porto sem relógios": (0.74, 0.36),
            "ruínas do primeiro sinal": (0.52, 0.78),
        }

        for key, (ax, ay) in anchors.items():
            if label == key:
                return self._pick_nearest_to(ax, ay)

        # Fallback: keep the default center-start.
        return self._pick_start_node()

    def _get_scaled_image(self, zoom: float) -> pygame.Surface:
        zoom = float(zoom)
        if zoom in self._scaled_cache:
            return self._scaled_cache[zoom]

        w, h = self._image_size()
        target = (max(1, int(w * zoom)), max(1, int(h * zoom)))

        if self._base_image is None:
            # Placeholder: dark panel with simple border.
            surf = pygame.Surface(target, pygame.SRCALPHA)
            surf.fill((10, 10, 15, 255))
            pygame.draw.rect(surf, (120, 120, 120), pygame.Rect(0, 0, target[0], target[1]), 6)
        else:
            surf = pygame.transform.smoothscale(self._base_image, target)

        self._scaled_cache[zoom] = surf
        return surf

    def visible_nodes(self, radius_norm: float = 0.16, max_visible: int = 3) -> Set[int]:
        """Return current node + a small set of local neighbor nodes.

        This guarantees options stay close to the current location (on-screen)
        and keeps movement choices to a small number.
        """
        radius_norm = max(0.01, float(radius_norm))
        max_visible = max(1, int(max_visible))

        cur = self.nodes[self.current_node_id]
        r2 = radius_norm * radius_norm

        # Use global nearest nodes for visibility.
        # Rationale: with high zoom, even "neighbors" can end up offscreen if spacing is uneven.
        candidates: List[Tuple[float, int]] = []
        for n in self.nodes:
            if n.id == self.current_node_id:
                continue
            dx = n.x - cur.x
            dy = n.y - cur.y
            candidates.append((dx * dx + dy * dy, n.id))

        # Sort by distance for stable, deterministic selection.
        candidates.sort(key=lambda t: t[0])

        # Prefer nodes within the radius, but ALWAYS fill to max_visible options.
        picked_list: List[int] = []
        for d2, node_id in candidates:
            if d2 <= r2:
                picked_list.append(int(node_id))
                if len(picked_list) >= max_visible:
                    break

        if len(picked_list) < max_visible:
            for _, node_id in candidates:
                nid = int(node_id)
                if nid in picked_list:
                    continue
                picked_list.append(nid)
                if len(picked_list) >= max_visible:
                    break

        picked: Set[int] = set(picked_list)
        picked.add(int(self.current_node_id))
        return picked

    def _world_to_screen(
        self,
        node: MapNode,
        rect: pygame.Rect,
        zoom: float,
        camera_world_px: Tuple[float, float],
    ) -> Tuple[int, int]:
        img_w, img_h = self._image_size()
        world_px_x = node.x * img_w * zoom
        world_px_y = node.y * img_h * zoom

        sx = int(rect.left + rect.width / 2 + (world_px_x - camera_world_px[0]))
        sy = int(rect.top + rect.height / 2 + (world_px_y - camera_world_px[1]))
        return sx, sy

    def _camera_for_current(self, rect: pygame.Rect, zoom: float) -> Tuple[float, float]:
        # Center camera on the current node.
        img_w, img_h = self._image_size()
        cur = self.nodes[self.current_node_id]
        cam_x = cur.x * img_w * zoom
        cam_y = cur.y * img_h * zoom
        return cam_x, cam_y

    def _camera_for_world_pos(self, rect: pygame.Rect, zoom: float, *, world_x: float, world_y: float) -> Tuple[float, float]:
        img_w, img_h = self._image_size()
        cam_x = float(world_x) * img_w * float(zoom)
        cam_y = float(world_y) * img_h * float(zoom)
        return cam_x, cam_y

    def render(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        zoom: float = 2.6,
        radius_norm: float = 0.16,
        max_visible: int = 3,
        show_non_current_nodes: bool = True,
        node_color: Tuple[int, int, int] = (80, 140, 80),
        player_color: Tuple[int, int, int] = (100, 80, 140),
        color_text: Tuple[int, int, int] = (180, 140, 100),
        color_dim: Tuple[int, int, int] = (120, 120, 120),
        player_world_pos: Optional[Tuple[float, float]] = None,
        camera_world_pos: Optional[Tuple[float, float]] = None,
        draw_background: bool = True,
        draw_nodes: bool = True,
        background_warp: Optional[str] = None,
        draw_frame: bool = True,
    ) -> None:
        zoom = float(zoom)
        if camera_world_pos is not None:
            camera = self._camera_for_world_pos(rect, zoom, world_x=float(camera_world_pos[0]), world_y=float(camera_world_pos[1]))
        else:
            camera = self._camera_for_current(rect, zoom)
        scaled = self._get_scaled_image(zoom)

        # Compute top-left of the scaled image relative to the rect center.
        img_w, img_h = self._image_size()
        scaled_w, scaled_h = int(img_w * zoom), int(img_h * zoom)
        img_left = int(rect.left + rect.width / 2 - camera[0])
        img_top = int(rect.top + rect.height / 2 - camera[1])

        old_clip = surface.get_clip()
        surface.set_clip(rect)

        # Background image
        if bool(draw_background):
            bg = scaled
            mode = str(background_warp or "").strip().lower()
            if mode == "fisheye_topfade":
                # Warp only near the top of the visible rect (screen-space), fade to none at the bottom.
                self._blit_background_fisheye_topfade(
                    surface=surface,
                    rect=rect,
                    bg=bg,
                    img_left=img_left,
                    img_top=img_top,
                )
                bg = None
            elif mode == "fisheye":
                bg = self._get_warped_image(zoom, mode)
            if bg is not None:
                surface.blit(bg, (img_left, img_top))

        if bool(draw_nodes):
            visible = self.visible_nodes(radius_norm=radius_norm, max_visible=max_visible)

            # Draw connections between visible nodes
            for node_id in visible:
                node = self.nodes[node_id]
                x1, y1 = self._world_to_screen(node, rect, zoom, camera)
                for nb in node.neighbors:
                    if nb in visible:
                        other = self.nodes[nb]
                        x2, y2 = self._world_to_screen(other, rect, zoom, camera)
                        pygame.draw.line(surface, color_dim, (x1, y1), (x2, y2), 1)

            player_drawn = False
            for node_id in visible:
                node = self.nodes[node_id]
                x, y = self._world_to_screen(node, rect, zoom, camera)
                # Black background disk behind every node for readability.
                # (Keep it opaque to work on non-alpha surfaces.)
                pygame.draw.circle(surface, (0, 0, 0), (x, y), 13, 0)
                if player_world_pos is not None and (not player_drawn):
                    # Draw player marker at an interpolated world position (movement animation).
                    # Convert world to screen by faking a node.
                    tmp = MapNode(id=-1, x=float(player_world_pos[0]), y=float(player_world_pos[1]))
                    sx, sy = self._world_to_screen(tmp, rect, zoom, camera)
                    pygame.draw.circle(surface, player_color, (sx, sy), 10, 2)
                    points = [(sx, sy - 9), (sx + 9, sy), (sx, sy + 9), (sx - 9, sy)]
                    pygame.draw.polygon(surface, player_color, points, 2)
                    player_drawn = True
                elif node_id == self.current_node_id:
                    # Player marker: diamond + ring for strong contrast.
                    pygame.draw.circle(surface, player_color, (x, y), 10, 2)
                    points = [(x, y - 9), (x + 9, y), (x, y + 9), (x - 9, y)]
                    pygame.draw.polygon(surface, player_color, points, 2)
                else:
                    if show_non_current_nodes:
                        # Node marker: thicker outlined circle.
                        pygame.draw.circle(surface, node_color, (x, y), 7, 2)

        # Frame
        if bool(draw_frame):
            draw_art_deco_frame(surface, rect, color_dim, thickness=2)

        surface.set_clip(old_clip)

    def _blit_background_fisheye_topfade(
        self,
        *,
        surface: pygame.Surface,
        rect: pygame.Rect,
        bg: pygame.Surface,
        img_left: int,
        img_top: int,
    ) -> None:
        """Draw background with a subtle top-only arc (no rounded side edges).

        Goals:
        - The top edge of the ground forms a gentle full-width arc.
        - The bottom edge stays straight.
        - No lateral rounding: we do not shrink scanlines.
        - Camera consistency: background pans exactly like nodes (no clamping).
        """
        bw, bh = int(bg.get_width()), int(bg.get_height())
        if bw <= 2 or bh <= 2 or rect.width <= 2 or rect.height <= 2:
            surface.blit(bg, (img_left, img_top))
            return

        sw = int(rect.width)
        sh = int(rect.height)

        # Build a local buffer in rect-space so camera offsets match nodes even near image borders.
        tmp = pygame.Surface((sw, sh), pygame.SRCALPHA)
        # Fill with a ground-like color to avoid transparent gaps near map edges.
        try:
            sample = bg.get_at((max(0, min(bw - 1, bw // 2)), max(0, min(bh - 1, int(bh * 0.78)))))
            fill_rgb = (int(sample.r), int(sample.g), int(sample.b))
        except Exception:
            fill_rgb = (20, 20, 20)
        tmp.fill((*fill_rgb, 255))
        try:
            tmp.blit(bg, (int(img_left - rect.left), int(img_top - rect.top)))
        except Exception:
            # Fallback: draw directly.
            surface.blit(bg, (img_left, img_top))
            return

        # Top arc mask: cut only the TOP edge into an arc; keep full width so sides aren't rounded.
        try:
            arc_depth = int(max(8, min(22, sh * 0.10)))
            cx = max(1.0, (sw - 1) / 2.0)

            mask = pygame.Surface((sw, sh), pygame.SRCALPHA)
            mask.fill((255, 255, 255, 0))

            top_pts = []
            step = 4
            x = 0
            while x < sw:
                t = (float(x) - cx) / cx
                # Parabola: 0 at center, max at edges.
                y_arc = int(float(arc_depth) * (t * t))
                top_pts.append((int(x), int(y_arc)))
                x += step
            if not top_pts or top_pts[-1][0] != (sw - 1):
                t = (float(sw - 1) - cx) / cx
                y_arc = int(float(arc_depth) * (t * t))
                top_pts.append((sw - 1, int(y_arc)))

            poly = top_pts + [(sw - 1, sh), (0, sh)]
            pygame.draw.polygon(mask, (255, 255, 255, 255), poly)

            # Multiply alpha by mask alpha (cuts the curved top edge; no side shrink).
            tmp.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        except Exception:
            pass

        surface.blit(tmp, (rect.left, rect.top))

    def _get_warped_image(self, zoom: float, mode: str) -> pygame.Surface:
        """Return a cached warped version of the scaled background image."""
        key = (float(zoom), str(mode))
        cached = self._warped_cache.get(key)
        if cached is not None:
            return cached

        base = self._get_scaled_image(float(zoom))
        if str(mode).strip().lower() == "fisheye":
            warped = self._fisheye_warp_surface(base)
        else:
            warped = base

        # Keep cache bounded (avoid unbounded VRAM/RAM usage).
        if len(self._warped_cache) >= 3:
            self._warped_cache.clear()
        self._warped_cache[key] = warped
        return warped

    def _fisheye_warp_surface(self, src: pygame.Surface) -> pygame.Surface:
        """Apply a barrel-like warp to the whole image in image-space.

        This is done before camera cropping so the curvature is consistent across panning.
        Leaves transparent side margins (so a backdrop can show through).
        """
        try:
            w, h = int(src.get_width()), int(src.get_height())
        except Exception:
            return src
        if w <= 2 or h <= 2:
            return src

        strength = 0.18
        strip_h = 4
        half_h = max(1.0, h / 2.0)

        out = pygame.Surface((w, h), pygame.SRCALPHA)
        out.fill((0, 0, 0, 0))

        for y in range(0, h, strip_h):
            h0 = min(strip_h, h - y)
            cy = float(y) + (h0 / 2.0)
            ny = (cy - half_h) / half_h  # [-1..1]
            scale_x = 1.0 - (strength * (ny * ny))
            scale_x = max(0.70, min(1.0, float(scale_x)))

            dst_w = max(1, int(w * scale_x))
            dst_x = int((w - dst_w) / 2)

            try:
                strip = src.subsurface(pygame.Rect(0, y, w, h0))
                scaled = pygame.transform.smoothscale(strip, (dst_w, h0))
                out.blit(scaled, (dst_x, y))
            except Exception:
                # If anything goes wrong, fall back to the original.
                return src

        return out

    def get_node_screen_pos(
        self,
        node_id: int,
        rect: pygame.Rect,
        *,
        zoom: float = 2.6,
        camera_world_pos: Optional[Tuple[float, float]] = None,
    ) -> Tuple[int, int]:
        """Return screen position for a node.

        If camera_world_pos is provided, uses the same camera that render() would
        use when panning/lerping during travel.
        """
        zoom = float(zoom)
        node = self.nodes[int(node_id)]
        if camera_world_pos is not None:
            camera = self._camera_for_world_pos(rect, zoom, world_x=float(camera_world_pos[0]), world_y=float(camera_world_pos[1]))
        else:
            camera = self._camera_for_current(rect, zoom)
        return self._world_to_screen(node, rect, zoom, camera)

    def pick_node_at_pos(
        self,
        pos: Tuple[int, int],
        rect: pygame.Rect,
        *,
        zoom: float = 2.6,
        radius_norm: float = 0.16,
        max_visible: int = 3,
        max_pick_px: int = 18,
        camera_world_pos: Optional[Tuple[float, float]] = None,
    ) -> Optional[int]:
        """Return the closest visible node at pos (including current), without moving."""
        if not rect.collidepoint(pos):
            return None

        visible = self.visible_nodes(radius_norm=radius_norm, max_visible=max_visible)
        if camera_world_pos is not None:
            camera = self._camera_for_world_pos(rect, float(zoom), world_x=float(camera_world_pos[0]), world_y=float(camera_world_pos[1]))
        else:
            camera = self._camera_for_current(rect, float(zoom))

        best_id: Optional[int] = None
        best_d2: float = float("inf")
        for node_id in visible:
            node = self.nodes[node_id]
            sx, sy = self._world_to_screen(node, rect, float(zoom), camera)
            dx = pos[0] - sx
            dy = pos[1] - sy
            d2 = dx * dx + dy * dy
            if d2 < best_d2:
                best_id = node_id
                best_d2 = d2

        if best_id is None:
            return None
        if best_d2 <= float(max_pick_px * max_pick_px):
            return int(best_id)
        return None

    def handle_click(
        self,
        pos: Tuple[int, int],
        rect: pygame.Rect,
        zoom: float = 2.6,
        radius_norm: float = 0.16,
        max_visible: int = 3,
        max_pick_px: int = 18,
        camera_world_pos: Optional[Tuple[float, float]] = None,
    ) -> Optional[int]:
        if not rect.collidepoint(pos):
            return None

        visible = self.visible_nodes(radius_norm=radius_norm, max_visible=max_visible)
        if camera_world_pos is not None:
            camera = self._camera_for_world_pos(rect, float(zoom), world_x=float(camera_world_pos[0]), world_y=float(camera_world_pos[1]))
        else:
            camera = self._camera_for_current(rect, zoom)

        best_id: Optional[int] = None
        best_d2: float = float("inf")

        for node_id in visible:
            node = self.nodes[node_id]
            sx, sy = self._world_to_screen(node, rect, zoom, camera)
            dx = pos[0] - sx
            dy = pos[1] - sy
            d2 = dx * dx + dy * dy
            if d2 < best_d2:
                best_id = node_id
                best_d2 = d2

        if best_id is None:
            return None

        if best_d2 <= float(max_pick_px * max_pick_px) and best_id != self.current_node_id:
            self.current_node_id = best_id
            return best_id

        return None
