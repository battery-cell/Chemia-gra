"""Chem-Lab Chaos — Physics-based chemistry lab simulator inspired by Space Station 14."""

from dataclasses import dataclass
import math
from pathlib import Path
import random
from typing import Dict, List, Optional, Tuple

import pygame
import pymunk

import chemistry


# ---------------------------------------------------------------------------
# Paths & Constants
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
GRAPHICS_DIR = BASE_DIR / "assets" / "graphics"

DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 760
MIN_WIDTH = 1024
MIN_HEIGHT = 640
FPS = 60

SIDEBAR_WIDTH = 224
TOPBAR_HEIGHT = 76
WORKBENCH_HEIGHT = 82

ROOM_TEMP_K = 294.0
MIN_TEMP_K = 77.0   # Cryo liquid-nitrogen floor (safe above 0 K)
MAX_TEMP_K = 723.0  # Hotplate ceiling (~450 C)

MAX_BEAKER_CAPACITY = 60
STARTING_MONEY = 1000
BEAKER_COST = 300
REAGENT_UNIT_COST = 5
DISPOSAL_FEE = 50


# Dark SS14-inspired sci-fi lab palette
THEME = {
    "bg_top": (18, 24, 34),
    "bg_bottom": (26, 35, 48),
    "grid_line": (31, 42, 58),
    "panel_bg": (20, 27, 38),
    "panel_elevated": (27, 36, 51),
    "panel_hover": (37, 50, 70),
    "panel_border": (50, 66, 92),
    "panel_border_hi": (78, 104, 142),
    "bench_top": (56, 68, 86),
    "bench_edge": (76, 92, 114),
    "bench_front": (32, 40, 54),
    "bench_shadow": (14, 19, 27),
    "text_primary": (235, 242, 250),
    "text_secondary": (152, 168, 192),
    "text_muted": (106, 122, 146),
    "accent_cyan": (56, 189, 248),
    "accent_green": (52, 211, 153),
    "accent_amber": (251, 191, 36),
    "accent_orange": (251, 146, 60),
    "accent_red": (248, 113, 113),
    "accent_blue": (59, 130, 246),
}


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def brighten(color: Tuple[int, int, int], amount: int) -> Tuple[int, int, int]:
    return (
        int(clamp(color[0] + amount, 0, 255)),
        int(clamp(color[1] + amount, 0, 255)),
        int(clamp(color[2] + amount, 0, 255)),
    )


def temperature_color(temp_k: float) -> Tuple[int, int, int]:
    if temp_k >= 420:
        return (248, 102, 72)
    if temp_k >= 340:
        return (251, 168, 60)
    if temp_k <= 220:
        return (56, 189, 248)
    if temp_k <= 275:
        return (110, 210, 255)
    return (148, 210, 178)


def draw_soft_glow(
    screen: pygame.Surface,
    center: Tuple[int, int],
    radius_x: int,
    radius_y: int,
    color: Tuple[int, int, int],
    intensity: float,
    layers: int = 6,
) -> None:
    """Draw a smooth multi-layered radial light bloom with no hard edges."""
    if intensity <= 0.01 or radius_x <= 2 or radius_y <= 2:
        return
    surf = pygame.Surface((radius_x * 2, radius_y * 2), pygame.SRCALPHA)
    for i in range(layers):
        frac = 1.0 - (i / layers)
        rx = max(2, int(radius_x * frac))
        ry = max(2, int(radius_y * frac))
        # Soft additive falloff across concentric shells
        alpha = max(1, int(intensity * 26 * (1.0 - frac * 0.55)))
        pygame.draw.ellipse(
            surf,
            (*color, alpha),
            (radius_x - rx, radius_y - ry, rx * 2, ry * 2),
        )
    screen.blit(surf, (center[0] - radius_x, center[1] - radius_y))


# ---------------------------------------------------------------------------
# Font & Sprite Caches
# ---------------------------------------------------------------------------


class FontBank:
    """Caches pygame fonts once so none are recreated per frame."""

    def __init__(self) -> None:
        preferred = ["DejaVu Sans", "Segoe UI", "Arial", "Liberation Sans"]
        self.title = pygame.font.SysFont(preferred, 20, bold=True)
        self.heading = pygame.font.SysFont(preferred, 16, bold=True)
        self.body = pygame.font.SysFont(preferred, 14)
        self.body_bold = pygame.font.SysFont(preferred, 14, bold=True)
        self.small = pygame.font.SysFont(preferred, 12)
        self.small_bold = pygame.font.SysFont(preferred, 12, bold=True)
        self.tiny = pygame.font.SysFont(preferred, 11, bold=True)
        self.mono = pygame.font.SysFont(["DejaVu Sans Mono", "Consolas", "monospace"], 14, bold=True)
        self.floating = pygame.font.SysFont(preferred, 17, bold=True)
        self.stencil = pygame.font.SysFont(["DejaVu Sans Mono", "monospace"], 13, bold=True)


class SpriteBank:
    """Loads and pixel-scales PNG assets from assets/graphics."""

    def __init__(self) -> None:
        self._raw: Dict[str, pygame.Surface] = {}
        self._scaled: Dict[Tuple[str, int, int], pygame.Surface] = {}

    def load_raw(self, filename: str) -> Optional[pygame.Surface]:
        if filename not in self._raw:
            path = GRAPHICS_DIR / filename
            try:
                surf = pygame.image.load(str(path)).convert_alpha()
                self._raw[filename] = surf
            except Exception as exc:
                print(f"[WARN] Could not load sprite {path}: {exc}")
                return None
        return self._raw[filename]

    def get(self, filename: str, width: int, height: int) -> Optional[pygame.Surface]:
        key = (filename, width, height)
        if key not in self._scaled:
            raw = self.load_raw(filename)
            if raw is None:
                return None
            # Nearest-neighbor scaling keeps pixel art crisp
            self._scaled[key] = pygame.transform.scale(raw, (width, height))
        return self._scaled[key]


# ---------------------------------------------------------------------------
# Particles & Floating Notifications
# ---------------------------------------------------------------------------


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    color: Tuple[int, int, int]
    life: float
    max_life: float
    gravity: float = 0.0

    def update(self, dt: float) -> bool:
        self.life -= dt
        if self.life <= 0:
            return False
        self.vy += self.gravity * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        return True

    def draw(self, screen: pygame.Surface) -> None:
        ratio = clamp(self.life / self.max_life, 0.0, 1.0)
        alpha = int(225 * ratio)
        rad = max(1, int(self.radius * (0.45 + 0.55 * ratio)))
        surf = pygame.Surface((rad * 2 + 2, rad * 2 + 2), pygame.SRCALPHA)
        pygame.draw.circle(surf, (*self.color, alpha), (rad + 1, rad + 1), rad)
        screen.blit(surf, (int(self.x) - rad - 1, int(self.y) - rad - 1))


@dataclass
class FloatingText:
    text: str
    x: float
    y: float
    color: Tuple[int, int, int]
    life: float = 1.6
    max_life: float = 1.6
    vy: float = -34.0

    def update(self, dt: float) -> bool:
        self.life -= dt
        self.y += self.vy * dt
        self.vy *= 0.96
        return self.life > 0

    def draw(self, screen: pygame.Surface, font: pygame.font.Font) -> None:
        ratio = clamp(self.life / self.max_life, 0.0, 1.0)
        alpha = int(255 * min(1.0, ratio * 1.4))
        shadow = font.render(self.text, True, (8, 12, 18))
        label = font.render(self.text, True, self.color)
        shadow.set_alpha(alpha)
        label.set_alpha(alpha)
        rect = label.get_rect(center=(int(self.x), int(self.y)))
        screen.blit(shadow, (rect.x + 1, rect.y + 2))
        screen.blit(label, rect)


# ---------------------------------------------------------------------------
# Procedural Background Renderer
# ---------------------------------------------------------------------------


class LabBackdrop:
    """Pre-renders the SS14-inspired laboratory wall and steel workbench."""

    def __init__(self) -> None:
        self._surface: Optional[pygame.Surface] = None
        self._size: Tuple[int, int] = (0, 0)

    def get_surface(self, width: int, height: int, fonts: FontBank) -> pygame.Surface:
        if self._surface is not None and self._size == (width, height):
            return self._surface

        surf = pygame.Surface((width, height))
        play_x = SIDEBAR_WIDTH
        bench_y = height - WORKBENCH_HEIGHT

        # 1. Vertical gradient wall
        top = THEME["bg_top"]
        bot = THEME["bg_bottom"]
        for y in range(height):
            t = y / max(1, height - 1)
            r = int(top[0] + (bot[0] - top[0]) * t)
            g = int(top[1] + (bot[1] - top[1]) * t)
            b = int(top[2] + (bot[2] - top[2]) * t)
            pygame.draw.line(surf, (r, g, b), (0, y), (width, y))

        # 2. Subtle overhead fluorescent lab lighting cone
        glow = pygame.Surface((width - play_x, bench_y), pygame.SRCALPHA)
        cx = (width - play_x) // 2
        for i in range(6):
            rx = int((width - play_x) * (0.28 + i * 0.11))
            ry = int(bench_y * (0.22 + i * 0.12))
            alpha = max(3, 18 - i * 3)
            pygame.draw.ellipse(
                glow, (120, 185, 255, alpha), (cx - rx, -ry // 2, rx * 2, ry * 2)
            )
        surf.blit(glow, (play_x, 0))

        # 3. Sci-fi modular wall panel grid
        tile = 64
        for x in range(play_x, width, tile):
            pygame.draw.line(surf, THEME["grid_line"], (x, TOPBAR_HEIGHT), (x, bench_y), 1)
        for y in range(TOPBAR_HEIGHT, bench_y, tile):
            pygame.draw.line(surf, THEME["grid_line"], (play_x, y), (width, y), 1)

        # Horizontal utility conduit band across the lower back wall
        band_y = bench_y - 126
        pygame.draw.rect(surf, (22, 30, 42), (play_x, band_y, width - play_x, 22))
        pygame.draw.line(surf, (42, 56, 78), (play_x, band_y), (width, band_y), 1)
        pygame.draw.line(surf, (15, 21, 30), (play_x, band_y + 22), (width, band_y + 22), 1)

        # Subtle lab sector stencil on the back wall (clear of dispenser nozzle)
        stencil = fonts.stencil.render("NT-CHEM // LAB BAY 04", True, (52, 68, 92))
        surf.blit(stencil, (play_x + 84, TOPBAR_HEIGHT + 22))

        # Subtle wall hazard accent line just above workbench
        stripe_y = bench_y - 10
        pygame.draw.rect(surf, (24, 31, 44), (play_x, stripe_y, width - play_x, 10))
        for sx in range(play_x - 20, width + 20, 28):
            pts = [
                (sx, stripe_y + 10),
                (sx + 10, stripe_y),
                (sx + 20, stripe_y),
                (sx + 10, stripe_y + 10),
            ]
            pygame.draw.polygon(surf, (48, 56, 68), pts)

        # 4. Brushed steel laboratory workbench
        pygame.draw.rect(surf, THEME["bench_top"], (play_x, bench_y, width - play_x, 14))
        pygame.draw.line(surf, THEME["bench_edge"], (play_x, bench_y), (width, bench_y), 2)
        pygame.draw.rect(
            surf, THEME["bench_front"], (play_x, bench_y + 14, width - play_x, WORKBENCH_HEIGHT - 14)
        )
        pygame.draw.line(
            surf, THEME["bench_shadow"], (play_x, bench_y + 14), (width, bench_y + 14), 2
        )

        # Subtle riveted metallic seams along workbench front
        for sx in range(play_x + 120, width, 240):
            pygame.draw.line(
                surf, (24, 31, 43), (sx, bench_y + 16), (sx, height - 26), 1
            )

        # Bottom controls hint bar
        pygame.draw.rect(surf, (14, 19, 28), (play_x, height - 24, width - play_x, 24))
        pygame.draw.line(surf, (32, 44, 62), (play_x, height - 24), (width, height - 24), 1)
        hint_text = (
            "DRAG: Move Beaker   •   CLICK / SHIFT+CLICK Reagent: +1u / +5u   •   "
            "R: Recipe Book   •   F11: Fullscreen   •   ESC: Close / Quit"
        )
        hint_surf = fonts.small.render(hint_text, True, THEME["text_muted"])
        surf.blit(hint_surf, hint_surf.get_rect(center=(play_x + (width - play_x) // 2, height - 12)))

        self._surface = surf
        self._size = (width, height)
        return surf


# ---------------------------------------------------------------------------
# Physics Lab Objects: Beakers & Stations
# ---------------------------------------------------------------------------


class Beaker:
    """A physical glass beaker that holds chemicals, mixes colors, and reacts."""

    BODY_SIZE = (56, 74)
    SPRITE_SIZE = (68, 88)  # preserves 236x306 pixel-art aspect ratio

    def __init__(self, space: pymunk.Space, position: Tuple[float, float], sprites: SpriteBank) -> None:
        mass = 1.2
        moment = pymunk.moment_for_box(mass, self.BODY_SIZE)
        self.body = pymunk.Body(mass, moment)
        self.body.position = position
        self.shape = pymunk.Poly.create_box(self.body, self.BODY_SIZE)
        self.shape.friction = 0.95
        self.shape.elasticity = 0.12
        space.add(self.body, self.shape)

        self.sprites = sprites
        self.contents: Dict[str, int] = {}
        self.temperature: float = ROOM_TEMP_K
        self.reaction_flash: float = 0.0
        self.bubble_phase: float = random.uniform(0, 6.28)
        self.bubbles: List[List[float]] = [
            [random.uniform(0.26, 0.84), random.uniform(0.0, 1.0), random.uniform(1.5, 3.0)]
            for _ in range(7)
        ]

    @property
    def total_volume(self) -> int:
        return sum(v for v in self.contents.values() if v > 0)

    @property
    def mixture_color(self) -> Optional[Tuple[int, int, int]]:
        return chemistry.get_mixture_color(self.contents)

    def add_chemical(self, name: str, amount: int = 1) -> Tuple[int, List[Tuple[str, int]]]:
        """Add up to `amount` units of `name` respecting capacity, then run reactions."""
        space_left = MAX_BEAKER_CAPACITY - self.total_volume
        added = min(amount, max(0, space_left))
        if added <= 0:
            return 0, []

        self.contents[name] = self.contents.get(name, 0) + added
        # Fresh room-temperature reagent gently nudges temperature back toward room temp
        if self.temperature > ROOM_TEMP_K:
            self.temperature = max(ROOM_TEMP_K, self.temperature - 3.0 * added)
        elif self.temperature < ROOM_TEMP_K:
            self.temperature = min(ROOM_TEMP_K, self.temperature + 2.0 * added)

        reactions = self.run_reactions()
        return added, reactions

    def run_reactions(self) -> List[Tuple[str, int]]:
        produced = chemistry.react(self.contents, self.temperature)
        if produced:
            self.reaction_flash = 0.55
        return produced

    def update(self, dt: float) -> None:
        if self.reaction_flash > 0:
            self.reaction_flash = max(0.0, self.reaction_flash - dt)
        self.bubble_phase += dt * 3.5

        # Animate internal bubbles when warm or freshly reacting
        speed = 0.0
        if self.temperature > 335:
            speed = 0.35 + (self.temperature - 335) / 260.0
        elif self.reaction_flash > 0:
            speed = 0.9

        if speed > 0:
            for b in self.bubbles:
                b[1] += dt * speed * (0.7 + 0.3 * b[2] / 3.0)
                if b[1] > 1.0:
                    b[1] = 0.0
                    b[0] = random.uniform(0.27, 0.84)

    def draw(self, screen: pygame.Surface, is_selected: bool) -> None:
        x, y = self.body.position
        angle_deg = -math.degrees(self.body.angle)

        sw, sh = self.SPRITE_SIZE
        surf = pygame.Surface((sw, sh), pygame.SRCALPHA)

        # 1. Liquid cavity aligned cleanly inside beaker_empty.png walls
        liquid_color = self.mixture_color
        total = self.total_volume
        if liquid_color and total > 0:
            fill_ratio = clamp(total / MAX_BEAKER_CAPACITY, 0.08, 1.0)
            inner_left = int(sw * 0.21)
            inner_right = int(sw * 0.91)
            inner_bottom = int(sh * 0.92)
            inner_top_max = int(sh * 0.25)
            max_h = inner_bottom - inner_top_max
            fill_h = max(4, int(max_h * fill_ratio))
            liquid_top = inner_bottom - fill_h
            liquid_w = inner_right - inner_left

            # Main liquid body (slightly translucent for glassy feel)
            pygame.draw.rect(
                surf,
                (*liquid_color, 215),
                (inner_left, liquid_top, liquid_w, fill_h),
                border_bottom_left_radius=4,
                border_bottom_right_radius=4,
            )

            # Subtle deeper shade near the bottom
            shade_h = max(2, fill_h // 3)
            darker = brighten(liquid_color, -35)
            pygame.draw.rect(
                surf,
                (*darker, 95),
                (inner_left, inner_bottom - shade_h, liquid_w, shade_h),
                border_bottom_left_radius=4,
                border_bottom_right_radius=4,
            )

            # Meniscus highlight line at the liquid surface
            meniscus = brighten(liquid_color, 65)
            pygame.draw.rect(surf, (*meniscus, 235), (inner_left + 1, liquid_top, liquid_w - 2, 3))

            # Animated boiling / reaction bubbles inside the liquid
            if (self.temperature > 335 or self.reaction_flash > 0) and fill_h >= 8:
                bubble_col = brighten(liquid_color, 110)
                for bx_frac, by_frac, brad in self.bubbles:
                    bx = int(sw * bx_frac)
                    by = int(inner_bottom - 3 - by_frac * (fill_h - 5))
                    if inner_left + 2 <= bx <= inner_right - 2 and liquid_top + 2 <= by <= inner_bottom - 2:
                        pygame.draw.circle(surf, (*bubble_col, 210), (bx, by), max(1, int(brad)))

            # Brief reaction flash shimmer
            if self.reaction_flash > 0:
                flash_alpha = int(130 * (self.reaction_flash / 0.55))
                pygame.draw.rect(
                    surf,
                    (255, 255, 255, flash_alpha),
                    (inner_left, liquid_top, liquid_w, fill_h),
                )

        # 2. Pixel-art glass beaker drawn on top so highlights & outline frame the liquid
        beaker_sprite = self.sprites.get("beaker_empty.png", sw, sh)
        if beaker_sprite:
            surf.blit(beaker_sprite, (0, 0))
        else:
            pygame.draw.rect(surf, (200, 225, 255), (8, 8, sw - 16, sh - 16), 2)

        rotated = pygame.transform.rotate(surf, angle_deg)
        rect = rotated.get_rect(center=(int(x), int(y)))

        # 3. Soft thermal bloom when very hot or cryo-chilled
        if self.temperature > 350 or self.temperature < 250:
            aura_col = (255, 120, 45) if self.temperature > 350 else (56, 196, 255)
            intensity = (
                clamp((self.temperature - 350) / 260, 0.2, 0.85)
                if self.temperature > 350
                else clamp((250 - self.temperature) / 140, 0.2, 0.85)
            )
            draw_soft_glow(
                screen,
                rect.center,
                rect.width // 2 + 24,
                rect.height // 2 + 24,
                aura_col,
                intensity * 0.7,
            )

        screen.blit(rotated, rect)

        # 4. Crisp cyan selection corner brackets
        if is_selected:
            pad = 6
            bx1, by1 = rect.left - pad, rect.top - pad
            bx2, by2 = rect.right + pad, rect.bottom + pad
            corner = 10
            col = THEME["accent_cyan"]
            # Top-left
            pygame.draw.line(screen, col, (bx1, by1), (bx1 + corner, by1), 2)
            pygame.draw.line(screen, col, (bx1, by1), (bx1, by1 + corner), 2)
            # Top-right
            pygame.draw.line(screen, col, (bx2, by1), (bx2 - corner, by1), 2)
            pygame.draw.line(screen, col, (bx2, by1), (bx2, by1 + corner), 2)
            # Bottom-left
            pygame.draw.line(screen, col, (bx1, by2), (bx1 + corner, by2), 2)
            pygame.draw.line(screen, col, (bx1, by2), (bx1, by2 - corner), 2)
            # Bottom-right
            pygame.draw.line(screen, col, (bx2, by2), (bx2 - corner, by2), 2)
            pygame.draw.line(screen, col, (bx2, by2), (bx2, by2 - corner), 2)


class LabStation:
    """Workbench equipment piece with physics hitbox, aligned sprite, and nameplate."""

    def __init__(
        self,
        space: pymunk.Space,
        name: str,
        subtitle: str,
        accent: Tuple[int, int, int],
        hitbox_size: Tuple[int, int],
        sprite_size: Tuple[int, int],
        sprite_name: str,
        sprites: SpriteBank,
    ) -> None:
        self.space = space
        self.name = name
        self.subtitle = subtitle
        self.accent = accent
        self.hitbox_w, self.hitbox_h = hitbox_size
        self.sprite_w, self.sprite_h = sprite_size
        self.sprite_name = sprite_name
        self.sprites = sprites
        self.active = False

        self.body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
        self.shape = pymunk.Poly.create_box(self.body, hitbox_size)
        self.shape.friction = 1.0
        space.add(self.body, self.shape)

    def place_on_bench(self, center_x: float, bench_y: float) -> None:
        self.body.position = (center_x, bench_y - self.hitbox_h / 2)
        self.space.reindex_shapes_for_body(self.body)

    def get_touched_beakers(self, beakers: List[Beaker]) -> List[Beaker]:
        """Return all beakers touching or resting just above this station."""
        beaker_by_body = {b.body: b for b in beakers}
        touched: List[Beaker] = []
        for info in self.space.shape_query(self.shape):
            beaker = beaker_by_body.get(info.shape.body)
            if beaker and beaker not in touched:
                touched.append(beaker)
        return touched

    def current_sprite_name(self, time_sec: float) -> str:
        return self.sprite_name

    def draw(
        self,
        screen: pygame.Surface,
        bench_y: float,
        fonts: FontBank,
        time_sec: float,
        glow_strength: float = 0.0,
    ) -> None:
        cx = int(self.body.position.x)
        sprite_left = cx - self.sprite_w // 2
        sprite_top = int(bench_y) - self.sprite_h + 4  # sits grounded on bench surface

        # Soft diffused ambient bloom behind/above active station
        if glow_strength > 0.01:
            draw_soft_glow(
                screen,
                (cx, int(bench_y) - self.sprite_h // 2 - 4),
                self.sprite_w // 2 + 48,
                self.sprite_h // 2 + 38,
                self.accent,
                clamp(glow_strength, 0.0, 1.0),
            )

        sprite = self.sprites.get(self.current_sprite_name(time_sec), self.sprite_w, self.sprite_h)
        if sprite:
            screen.blit(sprite, (sprite_left, sprite_top))
        else:
            pygame.draw.rect(
                screen, self.accent, (cx - self.hitbox_w // 2, bench_y - self.hitbox_h, self.hitbox_w, self.hitbox_h), 2
            )

        # Crisp mounted nameplate on the front bezel of the workbench
        plate_w = max(116, min(160, self.sprite_w + 6))
        plate_h = 34
        plate_rect = pygame.Rect(cx - plate_w // 2, int(bench_y) + 18, plate_w, plate_h)
        pygame.draw.rect(screen, THEME["panel_bg"], plate_rect, border_radius=6)
        border_col = self.accent if (self.active or glow_strength > 0.35) else THEME["panel_border"]
        pygame.draw.rect(screen, border_col, plate_rect, 1, border_radius=6)

        # Tiny status LED dot
        led_col = self.accent if (self.active or glow_strength > 0.35) else (70, 84, 104)
        pygame.draw.circle(screen, led_col, (plate_rect.x + 11, plate_rect.centery), 3)

        title = fonts.tiny.render(self.name, True, THEME["text_primary"])
        screen.blit(title, (plate_rect.x + 21, plate_rect.y + 4))
        sub = fonts.small.render(self.subtitle, True, THEME["text_muted"])
        screen.blit(sub, (plate_rect.x + 21, plate_rect.y + 17))


class HeaterStation(LabStation):
    """Animated hotplate burner cycling through all 3 flame frames when heating."""

    ON_FRAMES = ("heateron_frame1.png", "heateron_frame2.png", "heateron_frame3.png")

    def __init__(self, space: pymunk.Space, sprites: SpriteBank) -> None:
        super().__init__(
            space=space,
            name="HEATER",
            subtitle="Up to 723 K",
            accent=THEME["accent_orange"],
            hitbox_size=(96, 62),
            sprite_size=(112, 106),
            sprite_name="heateroff.png",
            sprites=sprites,
        )

    def current_sprite_name(self, time_sec: float) -> str:
        if self.active:
            idx = int(time_sec * 9.0) % len(self.ON_FRAMES)
            return self.ON_FRAMES[idx]
        return "heateroff.png"


# ---------------------------------------------------------------------------
# UI Helpers
# ---------------------------------------------------------------------------


class UIButton:
    def __init__(
        self,
        rect: pygame.Rect,
        label: str,
        bg: Tuple[int, int, int],
        hover_bg: Tuple[int, int, int],
        border: Tuple[int, int, int],
        text_color: Tuple[int, int, int] = THEME["text_primary"],
        disabled: bool = False,
    ) -> None:
        self.rect = rect
        self.label = label
        self.bg = bg
        self.hover_bg = hover_bg
        self.border = border
        self.text_color = text_color
        self.disabled = disabled

    def is_hovered(self, mouse_pos: Tuple[int, int]) -> bool:
        return not self.disabled and self.rect.collidepoint(mouse_pos)

    def draw(
        self,
        screen: pygame.Surface,
        font: pygame.font.Font,
        mouse_pos: Tuple[int, int],
        active: bool = False,
    ) -> None:
        if self.disabled:
            fill = (30, 38, 50)
            border = (48, 58, 74)
            txt_col = THEME["text_muted"]
        elif active:
            fill = brighten(self.hover_bg, 12)
            border = THEME["accent_cyan"]
            txt_col = self.text_color
        elif self.rect.collidepoint(mouse_pos):
            fill = self.hover_bg
            border = brighten(self.border, 28)
            txt_col = self.text_color
        else:
            fill = self.bg
            border = self.border
            txt_col = self.text_color

        pygame.draw.rect(screen, fill, self.rect, border_radius=8)
        pygame.draw.rect(screen, border, self.rect, 1, border_radius=8)
        txt = font.render(self.label, True, txt_col)
        screen.blit(txt, txt.get_rect(center=self.rect.center))


# ---------------------------------------------------------------------------
# Main Game Application
# ---------------------------------------------------------------------------


class ChemLabGame:
    def __init__(self) -> None:
        pygame.init()
        pygame.display.set_caption("Chem-Lab Chaos")

        self.fullscreen = False
        self.windowed_size = (DEFAULT_WIDTH, DEFAULT_HEIGHT)
        self.width, self.height = self._compute_initial_size()
        self.screen = pygame.display.set_mode((self.width, self.height), pygame.RESIZABLE)
        self.clock = pygame.time.Clock()

        self.fonts = FontBank()
        self.sprites = SpriteBank()
        self.backdrop = LabBackdrop()

        # Physics world
        self.space = pymunk.Space()
        self.space.gravity = (0, 920)
        self.space.damping = 0.992
        self.wall_shapes: List[pymunk.Segment] = []

        self.mouse_body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
        self.mouse_joint: Optional[pymunk.PivotJoint] = None
        self.dragged_beaker: Optional[Beaker] = None

        # Stations
        self.bin_station = LabStation(
            self.space,
            name="DISPOSAL",
            subtitle=f"-${DISPOSAL_FEE} reset",
            accent=THEME["accent_red"],
            hitbox_size=(120, 74),
            sprite_size=(134, 86),
            sprite_name="bin.png",
            sprites=self.sprites,
        )
        self.heater_station = HeaterStation(self.space, self.sprites)
        self.cooler_station = LabStation(
            self.space,
            name="CRYO COOLER",
            subtitle="Down to 77 K",
            accent=THEME["accent_cyan"],
            hitbox_size=(132, 70),
            sprite_size=(144, 82),
            sprite_name="coolerplate.png",
            sprites=self.sprites,
        )
        self.sales_station = LabStation(
            self.space,
            name="DELIVERY",
            subtitle="Ship order",
            accent=THEME["accent_green"],
            hitbox_size=(158, 52),
            sprite_size=(182, 80),
            sprite_name="salesplate.png",
            sprites=self.sprites,
        )
        self.stations: List[LabStation] = [
            self.bin_station,
            self.heater_station,
            self.cooler_station,
            self.sales_station,
        ]

        # Game state
        self.beakers: List[Beaker] = []
        self.selected_beaker: Optional[Beaker] = None
        self.money: int = STARTING_MONEY
        self.money_flash_timer: float = 0.0
        self.money_flash_positive: bool = True
        self.orders_completed: int = 0

        self.mission_chem, self.mission_amount, self.mission_payout = chemistry.get_mission()

        # UI state
        self.sidebar_scroll: float = 0.0
        self.recipe_book_open: bool = False
        self.recipe_scroll: float = 0.0
        self.time_sec: float = 0.0

        # Particles & toasts
        self.particles: List[Particle] = []
        self.floating_texts: List[FloatingText] = []
        self._particle_accum: float = 0.0

        # Layout & starter beaker
        self._rebuild_layout()
        self._spawn_beaker(free=True)

    # ------------------------------------------------------------------
    # Window & Layout Management
    # ------------------------------------------------------------------

    def _compute_initial_size(self) -> Tuple[int, int]:
        info = pygame.display.Info()
        if info.current_w >= MIN_WIDTH and info.current_h >= MIN_HEIGHT:
            w = min(DEFAULT_WIDTH, max(MIN_WIDTH, info.current_w - 80))
            h = min(DEFAULT_HEIGHT, max(MIN_HEIGHT, info.current_h - 100))
            return w, h
        return DEFAULT_WIDTH, DEFAULT_HEIGHT

    def toggle_fullscreen(self) -> None:
        self.fullscreen = not self.fullscreen
        if self.fullscreen:
            self.windowed_size = (self.width, self.height)
            self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            self.screen = pygame.display.set_mode(self.windowed_size, pygame.RESIZABLE)
        self.width, self.height = self.screen.get_size()
        self._rebuild_layout()

    def handle_resize(self, new_w: int, new_h: int) -> None:
        if self.fullscreen:
            return
        self.width = max(MIN_WIDTH, new_w)
        self.height = max(MIN_HEIGHT, new_h)
        self.screen = pygame.display.set_mode((self.width, self.height), pygame.RESIZABLE)
        self._rebuild_layout()

    @property
    def bench_y(self) -> int:
        return self.height - WORKBENCH_HEIGHT

    def _rebuild_layout(self) -> None:
        # Rebuild static physics boundaries
        if self.wall_shapes:
            self.space.remove(*self.wall_shapes)
            self.wall_shapes.clear()

        sb = self.space.static_body
        play_left = SIDEBAR_WIDTH
        play_right = self.width
        top_y = TOPBAR_HEIGHT
        floor_y = self.bench_y

        walls = [
            pymunk.Segment(sb, (play_left, floor_y), (play_right, floor_y), 6),
            pymunk.Segment(sb, (play_left, top_y), (play_right, top_y), 6),
            pymunk.Segment(sb, (play_left, top_y), (play_left, floor_y), 6),
            pymunk.Segment(sb, (play_right, top_y), (play_right, floor_y), 6),
        ]
        for w in walls:
            w.friction = 1.0
            w.elasticity = 0.25
        self.space.add(*walls)
        self.wall_shapes = walls

        # Distribute stations cleanly across the workbench (with safe central landing zone)
        play_w = play_right - play_left
        fractions = (0.12, 0.33, 0.63, 0.86)
        for station, frac in zip(self.stations, fractions):
            station.place_on_bench(play_left + play_w * frac, floor_y)

        # Keep existing beakers safely inside bounds after a resize
        for beaker in self.beakers:
            bx, by = beaker.body.position
            bx = clamp(bx, play_left + 40, play_right - 40)
            by = clamp(by, top_y + 45, floor_y - 45)
            beaker.body.position = (bx, by)

        # Build top-right action buttons (compact nicely on narrow windows)
        compact = self.width < 1180
        btn_h = 40
        btn_y = (TOPBAR_HEIGHT - btn_h) // 2
        self.fs_btn = UIButton(
            pygame.Rect(self.width - 52, btn_y, 38, btn_h),
            "FS",
            bg=THEME["panel_elevated"],
            hover_bg=THEME["panel_hover"],
            border=THEME["panel_border"],
        )
        rec_w = 104 if compact else 116
        self.recipes_btn = UIButton(
            pygame.Rect(self.fs_btn.rect.left - rec_w - 8, btn_y, rec_w, btn_h),
            "RECIPES [R]",
            bg=(28, 42, 62),
            hover_bg=(38, 58, 86),
            border=THEME["accent_cyan"],
            text_color=THEME["accent_cyan"],
        )
        beak_w = 138 if compact else 156
        self.new_beaker_btn = UIButton(
            pygame.Rect(self.recipes_btn.rect.left - beak_w - 8, btn_y, beak_w, btn_h),
            f"+ BEAKER (${BEAKER_COST})",
            bg=(24, 62, 118),
            hover_bg=(34, 82, 152),
            border=THEME["accent_blue"],
            text_color=(240, 248, 255),
        )

    # ------------------------------------------------------------------
    # Gameplay Actions & Effects
    # ------------------------------------------------------------------

    def _spawn_particles(
        self,
        x: float,
        y: float,
        color: Tuple[int, int, int],
        count: int,
        speed_range: Tuple[float, float] = (20, 90),
        angle_range: Tuple[float, float] = (0, math.tau),
        radius_range: Tuple[float, float] = (2.0, 4.5),
        life_range: Tuple[float, float] = (0.35, 0.85),
        gravity: float = 0.0,
    ) -> None:
        for _ in range(count):
            ang = random.uniform(*angle_range)
            spd = random.uniform(*speed_range)
            life = random.uniform(*life_range)
            self.particles.append(
                Particle(
                    x=x + random.uniform(-6, 6),
                    y=y + random.uniform(-4, 4),
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd,
                    radius=random.uniform(*radius_range),
                    color=color,
                    life=life,
                    max_life=life,
                    gravity=gravity,
                )
            )

    def _add_toast(self, text: str, x: float, y: float, color: Tuple[int, int, int]) -> None:
        self.floating_texts.append(FloatingText(text=text, x=x, y=y, color=color))

    def _change_money(self, delta: int) -> None:
        self.money += delta
        self.money_flash_timer = 0.45
        self.money_flash_positive = delta >= 0

    def _release_drag(self) -> None:
        if self.mouse_joint is not None:
            if self.mouse_joint in self.space.constraints:
                self.space.remove(self.mouse_joint)
            self.mouse_joint = None
        self.dragged_beaker = None

    def _spawn_beaker(self, free: bool = False) -> Optional[Beaker]:
        if not free and self.money < BEAKER_COST:
            self._add_toast(
                f"Need ${BEAKER_COST} for a new beaker",
                self.new_beaker_btn.rect.centerx,
                TOPBAR_HEIGHT + 28,
                THEME["accent_red"],
            )
            return None

        # Land cleanly in the open workbench gap between Heater (0.33) and Cooler (0.63)
        play_center_x = SIDEBAR_WIDTH + (self.width - SIDEBAR_WIDTH) * 0.48
        spawn_x = play_center_x + random.uniform(-16, 16)
        spawn_y = TOPBAR_HEIGHT + 130
        beaker = Beaker(self.space, (spawn_x, spawn_y), self.sprites)
        self.beakers.append(beaker)
        self.selected_beaker = beaker

        if not free:
            self._change_money(-BEAKER_COST)
            self._add_toast(f"-${BEAKER_COST}", spawn_x, spawn_y - 36, THEME["accent_amber"])

        self._spawn_particles(spawn_x, spawn_y, THEME["accent_cyan"], 10, (25, 75), gravity=60)
        return beaker

    def _dispense_reagent(self, chem_name: str, units: int) -> None:
        if self.selected_beaker is None:
            self._add_toast(
                "Select a beaker first!",
                SIDEBAR_WIDTH + 140,
                TOPBAR_HEIGHT + 60,
                THEME["accent_amber"],
            )
            return

        total_cost = REAGENT_UNIT_COST * units
        if self.money < REAGENT_UNIT_COST:
            self._add_toast(
                "Not enough funds!",
                SIDEBAR_WIDTH + 140,
                TOPBAR_HEIGHT + 60,
                THEME["accent_red"],
            )
            return

        affordable = min(units, self.money // REAGENT_UNIT_COST)
        added, reactions = self.selected_beaker.add_chemical(chem_name, affordable)
        bx, by = self.selected_beaker.body.position

        if added <= 0:
            self._add_toast("Beaker is full!", bx, by - 48, THEME["accent_amber"])
            return

        self._change_money(-added * REAGENT_UNIT_COST)
        chem_col = chemistry.get_chemical_color(chem_name)
        # Droplets from dispenser nozzle & splash inside beaker
        self._spawn_particles(
            SIDEBAR_WIDTH + 54,
            TOPBAR_HEIGHT + 58,
            chem_col,
            min(10, 3 + added * 2),
            speed_range=(25, 75),
            angle_range=(math.pi * 0.35, math.pi * 0.65),
            gravity=320,
        )
        self._spawn_particles(
            bx, by - 28, chem_col, min(12, 4 + added * 2), speed_range=(20, 80), gravity=160
        )

        self._on_reactions(self.selected_beaker, reactions)

    def _on_reactions(self, beaker: Beaker, reactions: List[Tuple[str, int]]) -> None:
        if not reactions:
            return
        bx, by = beaker.body.position
        for idx, (product, amt) in enumerate(reactions):
            pcol = chemistry.get_chemical_color(product)
            self._spawn_particles(
                bx,
                by - 20,
                pcol,
                16,
                speed_range=(40, 145),
                angle_range=(-math.pi, 0),
                radius_range=(2.5, 5.5),
                life_range=(0.45, 0.95),
                gravity=110,
            )
            self._add_toast(f"+{amt}u {product}!", bx, by - 52 - idx * 24, brighten(pcol, 60))

    def _dispose_beaker(self, beaker: Beaker) -> None:
        bx, by = beaker.body.position
        if self.dragged_beaker is beaker:
            self._release_drag()
        if self.selected_beaker is beaker:
            self.selected_beaker = None
        if beaker in self.beakers:
            self.beakers.remove(beaker)
        if beaker.shape in self.space.shapes:
            self.space.remove(beaker.shape)
        if beaker.body in self.space.bodies:
            self.space.remove(beaker.body)

        self._spawn_particles(bx, by, (150, 160, 175), 18, (40, 130), gravity=220)
        fee = min(DISPOSAL_FEE, max(0, self.money))
        if fee > 0:
            self._change_money(-fee)
            self._add_toast(f"Disposed (-${fee})", bx, by - 40, THEME["accent_red"])
        else:
            self._add_toast("Disposed", bx, by - 40, THEME["accent_red"])

        # Always keep at least one beaker available so the player can never soft-lock
        if not self.beakers:
            self._spawn_beaker(free=True)
        elif self.selected_beaker is None:
            self.selected_beaker = self.beakers[-1]

    # ------------------------------------------------------------------
    # Sidebar & Recipe Book Layout Metrics
    # ------------------------------------------------------------------

    def _sidebar_item_rect(self, index: int) -> pygame.Rect:
        item_h = 44
        gap = 6
        start_y = 66
        return pygame.Rect(12, int(start_y + index * (item_h + gap) - self.sidebar_scroll), SIDEBAR_WIDTH - 32, item_h)

    def _sidebar_max_scroll(self) -> float:
        total_h = len(chemistry.BASE_CHEMICAL_NAMES) * 50 + 20
        visible_h = max(1, self.height - 66)
        return max(0.0, float(total_h - visible_h))

    def _recipe_modal_rect(self) -> pygame.Rect:
        mw = min(880, self.width - 120)
        mh = min(640, self.height - 100)
        return pygame.Rect((self.width - mw) // 2, (self.height - mh) // 2, mw, mh)

    # ------------------------------------------------------------------
    # Event Handling
    # ------------------------------------------------------------------

    def handle_events(self) -> bool:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False

            if event.type == pygame.VIDEORESIZE:
                self.handle_resize(event.w, event.h)

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if self.recipe_book_open:
                        self.recipe_book_open = False
                    else:
                        return False
                elif event.key == pygame.K_r:
                    self.recipe_book_open = not self.recipe_book_open
                    self.recipe_scroll = 0.0
                elif event.key == pygame.K_F11:
                    self.toggle_fullscreen()

            elif event.type == pygame.MOUSEWHEEL:
                mx, my = pygame.mouse.get_pos()
                if self.recipe_book_open:
                    self.recipe_scroll = clamp(self.recipe_scroll - event.y * 36, 0.0, 900.0)
                elif mx < SIDEBAR_WIDTH:
                    self.sidebar_scroll = clamp(
                        self.sidebar_scroll - event.y * 38, 0.0, self._sidebar_max_scroll()
                    )

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button in (1, 3):
                self._handle_mouse_down(event.pos, event.button)

            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self._release_drag()

        return True

    def _handle_mouse_down(self, pos: Tuple[int, int], button: int) -> None:
        mx, my = pos

        # 1. Modal recipe book intercepts clicks when open
        if self.recipe_book_open:
            modal = self._recipe_modal_rect()
            close_rect = pygame.Rect(modal.right - 44, modal.y + 12, 30, 30)
            if not modal.collidepoint(pos) or close_rect.collidepoint(pos):
                self.recipe_book_open = False
            return

        # 2. Top bar buttons
        if button == 1:
            if self.fs_btn.rect.collidepoint(pos):
                self.toggle_fullscreen()
                return
            if self.recipes_btn.rect.collidepoint(pos):
                self.recipe_book_open = True
                self.recipe_scroll = 0.0
                return
            if self.new_beaker_btn.rect.collidepoint(pos):
                self._spawn_beaker(free=False)
                return

            # Clicking the mission card opens the Recipe Book straight to the active order
            mission_rect = self._mission_card_rect()
            if mission_rect.collidepoint(pos):
                self.recipe_book_open = True
                self.recipe_scroll = 0.0
                return

        # 3. Reagent sidebar clicks (Left-click = +1u, Right-click or Shift+Click = +5u)
        if mx < SIDEBAR_WIDTH and my >= 60:
            mods = pygame.key.get_mods()
            units = 5 if (button == 3 or (mods & pygame.KMOD_SHIFT)) else 1
            for idx, chem_name in enumerate(chemistry.BASE_CHEMICAL_NAMES):
                rect = self._sidebar_item_rect(idx)
                if rect.bottom >= 60 and rect.top <= self.height and rect.collidepoint(pos):
                    self._dispense_reagent(chem_name, units)
                    return
            return

        # 4. World physics click: select & drag a beaker
        if button == 1 and mx >= SIDEBAR_WIDTH and my >= TOPBAR_HEIGHT:
            hit = self.space.point_query_nearest(pos, 14, pymunk.ShapeFilter())
            if hit and hit.shape and hit.shape.body.body_type == pymunk.Body.DYNAMIC:
                for beaker in self.beakers:
                    if beaker.body == hit.shape.body:
                        self.selected_beaker = beaker
                        self.dragged_beaker = beaker
                        local_anchor = beaker.body.world_to_local(pos)
                        joint = pymunk.PivotJoint(self.mouse_body, beaker.body, (0, 0), local_anchor)
                        joint.max_force = 35000
                        joint.error_bias = (1 - 0.18) ** 60
                        self.space.add(joint)
                        self.mouse_joint = joint
                        break

    # ------------------------------------------------------------------
    # Simulation Update
    # ------------------------------------------------------------------

    def update(self, dt: float) -> None:
        self.time_sec += dt
        if self.money_flash_timer > 0:
            self.money_flash_timer = max(0.0, self.money_flash_timer - dt)

        # Move kinematic mouse body within play area
        mx, my = pygame.mouse.get_pos()
        self.mouse_body.position = (
            clamp(mx, SIDEBAR_WIDTH + 18, self.width - 18),
            clamp(my, TOPBAR_HEIGHT + 18, self.bench_y - 10),
        )

        # Gentle angular stabilization on dragged beaker so it stays pleasant to position
        if self.dragged_beaker is not None:
            b = self.dragged_beaker.body
            b.angular_velocity *= 0.85
            if abs(b.angle) < 0.7:
                b.angular_velocity -= b.angle * 3.5 * dt

        if not self.recipe_book_open:
            # Sub-step physics for crisp, tunnel-free collisions
            for _ in range(2):
                self.space.step(dt / 2.0)

        for beaker in self.beakers:
            beaker.update(dt)

        # Station interactions
        heated = self.heater_station.get_touched_beakers(self.beakers)
        cooled = self.cooler_station.get_touched_beakers(self.beakers)
        sold = self.sales_station.get_touched_beakers(self.beakers)
        disposed = self.bin_station.get_touched_beakers(self.beakers)

        self.heater_station.active = bool(heated)
        self.cooler_station.active = bool(cooled)
        self.sales_station.active = bool(sold)
        self.bin_station.active = bool(disposed)

        self._particle_accum += dt
        emit_ambient = False
        if self._particle_accum >= 0.08:
            self._particle_accum = 0.0
            emit_ambient = True

        # Heating logic (smooth asymptotic approach to MAX_TEMP_K, no division-by-zero!)
        for beaker in heated:
            if beaker.temperature < MAX_TEMP_K:
                rate = 38.0 + (MAX_TEMP_K - beaker.temperature) * 0.14
                beaker.temperature = min(MAX_TEMP_K, beaker.temperature + rate * dt)
            produced = beaker.run_reactions()
            self._on_reactions(beaker, produced)
            if emit_ambient:
                hx, hy = self.heater_station.body.position
                self._spawn_particles(
                    hx + random.uniform(-26, 26),
                    hy - 28,
                    random.choice([(255, 165, 50), (255, 105, 35), (255, 220, 110)]),
                    2,
                    speed_range=(28, 62),
                    angle_range=(-math.pi * 0.65, -math.pi * 0.35),
                    radius_range=(1.8, 3.6),
                    life_range=(0.35, 0.75),
                )

        # Cooling logic (smooth approach to MIN_TEMP_K)
        for beaker in cooled:
            if beaker.temperature > MIN_TEMP_K:
                rate = 32.0 + (beaker.temperature - MIN_TEMP_K) * 0.14
                beaker.temperature = max(MIN_TEMP_K, beaker.temperature - rate * dt)
            produced = beaker.run_reactions()
            self._on_reactions(beaker, produced)
            if emit_ambient:
                cx, cy = self.cooler_station.body.position
                self._spawn_particles(
                    cx + random.uniform(-42, 42),
                    cy - 32,
                    random.choice([(110, 220, 255), (185, 240, 255), (60, 180, 245)]),
                    2,
                    speed_range=(12, 36),
                    angle_range=(-math.pi * 0.75, -math.pi * 0.25),
                    radius_range=(1.5, 3.2),
                    life_range=(0.45, 0.9),
                )

        # Delivery / Sale logic
        for beaker in sold:
            if beaker.contents.get(self.mission_chem, 0) >= self.mission_amount:
                beaker.contents[self.mission_chem] -= self.mission_amount
                if beaker.contents[self.mission_chem] <= 0:
                    del beaker.contents[self.mission_chem]

                payout = self.mission_payout
                self._change_money(payout)
                self.orders_completed += 1

                sx, sy = self.sales_station.body.position
                self._spawn_particles(
                    sx,
                    sy - 40,
                    THEME["accent_green"],
                    22,
                    speed_range=(60, 180),
                    angle_range=(-math.pi * 0.9, -math.pi * 0.1),
                    radius_range=(2.5, 5.5),
                    life_range=(0.55, 1.15),
                    gravity=180,
                )
                self._spawn_particles(
                    sx,
                    sy - 40,
                    THEME["accent_amber"],
                    14,
                    speed_range=(55, 155),
                    angle_range=(-math.pi * 0.85, -math.pi * 0.15),
                    radius_range=(2.0, 4.5),
                    life_range=(0.5, 1.0),
                    gravity=160,
                )
                self._add_toast(f"ORDER COMPLETE! +${payout:,}", sx, sy - 76, THEME["accent_green"])

                self.mission_chem, self.mission_amount, self.mission_payout = chemistry.get_mission(
                    previous=self.mission_chem
                )
                break

        # Disposal logic (only when released OR clearly overlapping the bin)
        for beaker in list(disposed):
            self._dispose_beaker(beaker)

        # Update particles & toasts
        self.particles = [p for p in self.particles if p.update(dt)]
        self.floating_texts = [t for t in self.floating_texts if t.update(dt)]

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _credits_card_rect(self) -> pygame.Rect:
        w = 152 if self.width < 1180 else 172
        return pygame.Rect(SIDEBAR_WIDTH + 12, 10, w, TOPBAR_HEIGHT - 20)

    def _mission_card_rect(self) -> pygame.Rect:
        left_limit = self._credits_card_rect().right + 10
        right_limit = self.new_beaker_btn.rect.left - 10
        avail = max(240, right_limit - left_limit)
        card_w = min(500, avail)
        cx = left_limit + avail // 2
        return pygame.Rect(cx - card_w // 2, 10, card_w, TOPBAR_HEIGHT - 20)

    def draw(self) -> None:
        mouse_pos = pygame.mouse.get_pos()

        # 1. Lab backdrop & steel workbench
        self.screen.blit(self.backdrop.get_surface(self.width, self.height, self.fonts), (0, 0))

        # 2. Mounted reagent dispenser pipe sticking out from sidebar wall
        dispenser_sprite = self.sprites.get("dispenser.png", 68, 50)
        if dispenser_sprite:
            self.screen.blit(dispenser_sprite, (SIDEBAR_WIDTH - 4, TOPBAR_HEIGHT + 16))

        # 3. Lab stations on the workbench
        has_ready_order = any(
            b.contents.get(self.mission_chem, 0) >= self.mission_amount for b in self.beakers
        )
        pulse = 0.55 + 0.45 * math.sin(self.time_sec * 4.5)

        self.bin_station.draw(
            self.screen, self.bench_y, self.fonts, self.time_sec, 0.7 if self.bin_station.active else 0.0
        )
        self.heater_station.draw(
            self.screen,
            self.bench_y,
            self.fonts,
            self.time_sec,
            0.95 if self.heater_station.active else 0.0,
        )
        self.cooler_station.draw(
            self.screen,
            self.bench_y,
            self.fonts,
            self.time_sec,
            0.85 if self.cooler_station.active else 0.18,
        )
        self.sales_station.draw(
            self.screen,
            self.bench_y,
            self.fonts,
            self.time_sec,
            0.9 * pulse if has_ready_order else 0.0,
        )

        # 4. Beakers
        for beaker in self.beakers:
            beaker.draw(self.screen, is_selected=(beaker is self.selected_beaker))

        # 5. Particles
        for p in self.particles:
            p.draw(self.screen)

        # 6. HUD: Left Sidebar, Top Header Bar, and Right Beaker Inspector
        self._draw_sidebar(mouse_pos)
        self._draw_topbar(mouse_pos)
        self._draw_inspector()

        # 7. Floating world notifications (on top of HUD, beneath modal)
        for t in self.floating_texts:
            t.draw(self.screen, self.fonts.floating)

        # 8. Recipe Book modal overlay
        if self.recipe_book_open:
            self._draw_recipe_book(mouse_pos)

        pygame.display.flip()

    def _draw_sidebar(self, mouse_pos: Tuple[int, int]) -> None:
        panel_rect = pygame.Rect(0, 0, SIDEBAR_WIDTH, self.height)
        pygame.draw.rect(self.screen, THEME["panel_bg"], panel_rect)
        pygame.draw.line(
            self.screen, THEME["panel_border"], (SIDEBAR_WIDTH - 1, 0), (SIDEBAR_WIDTH - 1, self.height), 2
        )

        # Scrollable chemical list (clipped below sidebar header)
        list_clip = pygame.Rect(0, 60, SIDEBAR_WIDTH - 2, self.height - 60)
        self.screen.set_clip(list_clip)

        for idx, chem_name in enumerate(chemistry.BASE_CHEMICAL_NAMES):
            rect = self._sidebar_item_rect(idx)
            if rect.bottom < 56 or rect.top > self.height:
                continue

            hovered = (not self.recipe_book_open) and rect.collidepoint(mouse_pos) and mouse_pos[1] >= 60
            bg = THEME["panel_hover"] if hovered else THEME["panel_elevated"]
            border = THEME["accent_cyan"] if hovered else THEME["panel_border"]

            pygame.draw.rect(self.screen, bg, rect, border_radius=7)
            pygame.draw.rect(self.screen, border, rect, 1, border_radius=7)

            # Chemical color pill swatch
            col = chemistry.get_chemical_color(chem_name)
            swatch = pygame.Rect(rect.x + 8, rect.y + 8, 12, rect.height - 16)
            pygame.draw.rect(self.screen, col, swatch, border_radius=4)
            pygame.draw.rect(self.screen, (10, 14, 20), swatch, 1, border_radius=4)

            name_surf = self.fonts.body_bold.render(chem_name, True, THEME["text_primary"])
            type_surf = self.fonts.small.render(
                chemistry.get_chemical_type(chem_name), True, THEME["text_muted"]
            )
            self.screen.blit(name_surf, (rect.x + 28, rect.y + 6))
            self.screen.blit(type_surf, (rect.x + 28, rect.y + 24))

        self.screen.set_clip(None)

        # Scrollbar track & thumb
        max_scroll = self._sidebar_max_scroll()
        if max_scroll > 0:
            track = pygame.Rect(SIDEBAR_WIDTH - 11, 66, 5, self.height - 76)
            pygame.draw.rect(self.screen, (28, 36, 48), track, border_radius=3)
            visible_ratio = (self.height - 66) / ((self.height - 66) + max_scroll)
            thumb_h = max(28, int(track.height * visible_ratio))
            thumb_y = track.y + int((track.height - thumb_h) * (self.sidebar_scroll / max_scroll))
            pygame.draw.rect(
                self.screen, (78, 102, 134), (track.x, thumb_y, track.width, thumb_h), border_radius=3
            )

        # Sidebar header drawn last to cleanly mask scrolling items
        header_rect = pygame.Rect(0, 0, SIDEBAR_WIDTH - 2, 60)
        pygame.draw.rect(self.screen, (16, 22, 32), header_rect)
        pygame.draw.line(self.screen, THEME["panel_border"], (0, 59), (SIDEBAR_WIDTH - 2, 59), 1)
        title = self.fonts.heading.render("REAGENTS", True, THEME["text_primary"])
        sub = self.fonts.small.render(f"${REAGENT_UNIT_COST}/u  •  Shift: +5u", True, THEME["accent_cyan"])
        self.screen.blit(title, (14, 11))
        self.screen.blit(sub, (14, 34))

    def _draw_topbar(self, mouse_pos: Tuple[int, int]) -> None:
        bar_rect = pygame.Rect(SIDEBAR_WIDTH, 0, self.width - SIDEBAR_WIDTH, TOPBAR_HEIGHT)
        pygame.draw.rect(self.screen, (16, 22, 32), bar_rect)
        pygame.draw.line(
            self.screen, THEME["panel_border"], (SIDEBAR_WIDTH, TOPBAR_HEIGHT - 1), (self.width, TOPBAR_HEIGHT - 1), 2
        )

        # Money & orders card on the left of the top bar
        money_rect = self._credits_card_rect()
        money_bg = THEME["panel_elevated"]
        money_border = THEME["panel_border"]
        if self.money_flash_timer > 0:
            money_border = THEME["accent_green"] if self.money_flash_positive else THEME["accent_red"]
        pygame.draw.rect(self.screen, money_bg, money_rect, border_radius=8)
        pygame.draw.rect(self.screen, money_border, money_rect, 1, border_radius=8)

        lbl = self.fonts.tiny.render("CREDITS", True, THEME["text_muted"])
        val = self.fonts.title.render(f"${self.money:,}", True, THEME["accent_green"])
        ord_txt = self.fonts.small.render(f"Orders: {self.orders_completed}", True, THEME["text_secondary"])
        self.screen.blit(lbl, (money_rect.x + 11, money_rect.y + 6))
        self.screen.blit(val, (money_rect.x + 11, money_rect.y + 21))
        self.screen.blit(ord_txt, (money_rect.right - ord_txt.get_width() - 9, money_rect.y + 7))

        # Centered Mission Order Card
        mrect = self._mission_card_rect()
        mhover = (not self.recipe_book_open) and mrect.collidepoint(mouse_pos)
        pygame.draw.rect(
            self.screen,
            THEME["panel_hover"] if mhover else THEME["panel_elevated"],
            mrect,
            border_radius=8,
        )

        current_have = (
            self.selected_beaker.contents.get(self.mission_chem, 0) if self.selected_beaker else 0
        )
        order_ready = current_have >= self.mission_amount
        border_col = THEME["accent_green"] if order_ready else (
            THEME["accent_cyan"] if mhover else THEME["panel_border_hi"]
        )
        pygame.draw.rect(self.screen, border_col, mrect, 1, border_radius=8)

        # Target chemical swatch
        mcol = chemistry.get_chemical_color(self.mission_chem)
        swatch = pygame.Rect(mrect.x + 11, mrect.y + 10, 12, mrect.height - 20)
        pygame.draw.rect(self.screen, mcol, swatch, border_radius=4)
        pygame.draw.rect(self.screen, (10, 14, 20), swatch, 1, border_radius=4)

        # Payout badge on right side of mission card
        pay_surf = self.fonts.body_bold.render(f"+${self.mission_payout:,}", True, THEME["accent_amber"])
        pay_pill = pygame.Rect(
            mrect.right - pay_surf.get_width() - 22, mrect.y + 10, pay_surf.get_width() + 14, 26
        )
        pygame.draw.rect(self.screen, (44, 38, 22), pay_pill, border_radius=6)
        pygame.draw.rect(self.screen, (130, 102, 32), pay_pill, 1, border_radius=6)
        self.screen.blit(pay_surf, pay_surf.get_rect(center=pay_pill.center))

        # Clip text area cleanly to the left of the payout pill so it never overlaps
        text_clip = pygame.Rect(mrect.x + 30, mrect.y + 4, max(40, pay_pill.left - (mrect.x + 36)), mrect.height - 14)
        self.screen.set_clip(text_clip)
        tag_text = "READY — PLACE ON DELIVERY" if order_ready else "ACTIVE ORDER • CLICK FOR RECIPE"
        tag_col = THEME["accent_green"] if order_ready else THEME["text_muted"]
        self.screen.blit(self.fonts.tiny.render(tag_text, True, tag_col), (mrect.x + 30, mrect.y + 6))

        order_title = f"{self.mission_amount}u {self.mission_chem}"
        self.screen.blit(
            self.fonts.heading.render(order_title, True, THEME["text_primary"]),
            (mrect.x + 30, mrect.y + 21),
        )
        self.screen.set_clip(None)

        # Mini progress bar along bottom of mission card
        prog_rect = pygame.Rect(mrect.x + 30, mrect.bottom - 9, mrect.width - 42, 4)
        pygame.draw.rect(self.screen, (18, 24, 34), prog_rect, border_radius=2)
        prog_ratio = clamp(current_have / max(1, self.mission_amount), 0.0, 1.0)
        if prog_ratio > 0:
            fill_w = max(4, int(prog_rect.width * prog_ratio))
            fill_col = THEME["accent_green"] if order_ready else THEME["accent_cyan"]
            pygame.draw.rect(
                self.screen, fill_col, (prog_rect.x, prog_rect.y, fill_w, prog_rect.height), border_radius=2
            )

        # Top-right Action Buttons
        self.new_beaker_btn.disabled = self.money < BEAKER_COST
        self.new_beaker_btn.draw(self.screen, self.fonts.body_bold, mouse_pos)
        self.recipes_btn.draw(self.screen, self.fonts.body_bold, mouse_pos, active=self.recipe_book_open)
        self.fs_btn.draw(self.screen, self.fonts.small_bold, mouse_pos, active=self.fullscreen)

    def _draw_inspector(self) -> None:
        panel_w = 248
        panel_x = self.width - panel_w - 16
        panel_y = TOPBAR_HEIGHT + 16

        if self.selected_beaker is None:
            panel_h = 74
            rect = pygame.Rect(panel_x, panel_y, panel_w, panel_h)
            pygame.draw.rect(self.screen, THEME["panel_bg"], rect, border_radius=10)
            pygame.draw.rect(self.screen, THEME["panel_border"], rect, 1, border_radius=10)
            self.screen.blit(
                self.fonts.small_bold.render("BEAKER INSPECTOR", True, THEME["text_secondary"]),
                (rect.x + 14, rect.y + 12),
            )
            self.screen.blit(
                self.fonts.small.render("Click any beaker to inspect.", True, THEME["text_muted"]),
                (rect.x + 14, rect.y + 38),
            )
            return

        beaker = self.selected_beaker
        items = [(k, v) for k, v in beaker.contents.items() if v > 0]
        visible_items = items[:9]
        extra_count = max(0, len(items) - len(visible_items))
        list_h = max(32, len(visible_items) * 22 + (20 if extra_count else 0))
        panel_h = min(self.bench_y - panel_y - 110, 128 + list_h)

        rect = pygame.Rect(panel_x, panel_y, panel_w, panel_h)
        # Translucent sci-fi inspector card
        card = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
        pygame.draw.rect(card, (*THEME["panel_bg"], 232), card.get_rect(), border_radius=10)
        pygame.draw.rect(card, (*THEME["panel_border_hi"], 255), card.get_rect(), 1, border_radius=10)
        self.screen.blit(card, rect.topleft)

        # Header + Volume readout
        self.screen.blit(
            self.fonts.tiny.render("SELECTED BEAKER", True, THEME["accent_cyan"]),
            (rect.x + 14, rect.y + 10),
        )
        vol = beaker.total_volume
        vol_col = THEME["accent_amber"] if vol >= MAX_BEAKER_CAPACITY else THEME["text_secondary"]
        vol_txt = self.fonts.small_bold.render(f"{vol} / {MAX_BEAKER_CAPACITY} u", True, vol_col)
        self.screen.blit(vol_txt, (rect.right - vol_txt.get_width() - 14, rect.y + 9))

        # Capacity bar
        cap_bar = pygame.Rect(rect.x + 14, rect.y + 28, rect.width - 28, 7)
        pygame.draw.rect(self.screen, (14, 19, 28), cap_bar, border_radius=4)
        cap_ratio = clamp(vol / MAX_BEAKER_CAPACITY, 0.0, 1.0)
        if cap_ratio > 0:
            bar_col = beaker.mixture_color or THEME["accent_cyan"]
            pygame.draw.rect(
                self.screen,
                bar_col,
                (cap_bar.x, cap_bar.y, max(4, int(cap_bar.width * cap_ratio)), cap_bar.height),
                border_radius=4,
            )

        # Temperature section (Kelvin + Celsius)
        temp_k = beaker.temperature
        temp_c = temp_k - 273.15
        t_col = temperature_color(temp_k)
        self.screen.blit(
            self.fonts.small_bold.render("TEMP", True, THEME["text_muted"]),
            (rect.x + 14, rect.y + 44),
        )
        t_readout = self.fonts.mono.render(f"{temp_k:5.1f} K ({temp_c:+.0f}°C)", True, t_col)
        self.screen.blit(t_readout, (rect.right - t_readout.get_width() - 14, rect.y + 42))

        temp_bar = pygame.Rect(rect.x + 14, rect.y + 64, rect.width - 28, 7)
        pygame.draw.rect(self.screen, (14, 19, 28), temp_bar, border_radius=4)
        t_ratio = clamp((temp_k - MIN_TEMP_K) / (MAX_TEMP_K - MIN_TEMP_K), 0.02, 1.0)
        pygame.draw.rect(
            self.screen,
            t_col,
            (temp_bar.x, temp_bar.y, max(4, int(temp_bar.width * t_ratio)), temp_bar.height),
            border_radius=4,
        )
        # Room-temp tick mark on bar
        room_x = temp_bar.x + int(temp_bar.width * ((ROOM_TEMP_K - MIN_TEMP_K) / (MAX_TEMP_K - MIN_TEMP_K)))
        pygame.draw.line(self.screen, (220, 230, 245), (room_x, temp_bar.y - 2), (room_x, temp_bar.bottom + 2), 1)

        # Divider
        pygame.draw.line(
            self.screen, THEME["panel_border"], (rect.x + 12, rect.y + 82), (rect.right - 12, rect.y + 82), 1
        )
        self.screen.blit(
            self.fonts.tiny.render("CONTENTS", True, THEME["text_muted"]),
            (rect.x + 14, rect.y + 88),
        )

        # Reagent rows
        row_y = rect.y + 106
        if not visible_items:
            empty_txt = self.fonts.small.render("Empty — add reagents on left", True, THEME["text_muted"])
            self.screen.blit(empty_txt, (rect.x + 14, row_y))
        else:
            for name, amt in visible_items:
                if row_y + 20 > rect.bottom - 8:
                    break
                is_target = name == self.mission_chem
                if is_target:
                    hi = pygame.Rect(rect.x + 10, row_y - 2, rect.width - 20, 20)
                    pygame.draw.rect(self.screen, (22, 54, 46), hi, border_radius=5)

                col = chemistry.get_chemical_color(name)
                pygame.draw.circle(self.screen, col, (rect.x + 20, row_y + 8), 5)
                pygame.draw.circle(self.screen, (10, 14, 20), (rect.x + 20, row_y + 8), 5, 1)

                n_col = THEME["accent_green"] if is_target else THEME["text_primary"]
                self.screen.blit(self.fonts.body.render(name, True, n_col), (rect.x + 32, row_y))
                amt_str = f"{amt}u" if not is_target else f"{amt}/{self.mission_amount}u"
                a_surf = self.fonts.body_bold.render(amt_str, True, n_col)
                self.screen.blit(a_surf, (rect.right - a_surf.get_width() - 14, row_y))
                row_y += 22

            if extra_count > 0 and row_y + 16 <= rect.bottom - 4:
                more = self.fonts.small.render(f"+ {extra_count} more...", True, THEME["text_muted"])
                self.screen.blit(more, (rect.x + 14, row_y))

    def _draw_recipe_book(self, mouse_pos: Tuple[int, int]) -> None:
        # Dim background
        dim = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        dim.fill((6, 10, 16, 175))
        self.screen.blit(dim, (0, 0))

        modal = self._recipe_modal_rect()
        pygame.draw.rect(self.screen, THEME["panel_bg"], modal, border_radius=12)
        pygame.draw.rect(self.screen, THEME["accent_cyan"], modal, 2, border_radius=12)

        # Header
        self.screen.blit(
            self.fonts.title.render("CHEMISTRY RECIPE MANUAL", True, THEME["text_primary"]),
            (modal.x + 20, modal.y + 14),
        )
        self.screen.blit(
            self.fonts.small.render(
                "Scroll to browse all syntheses  •  Press R or ESC to close", True, THEME["text_muted"]
            ),
            (modal.x + 20, modal.y + 40),
        )

        # Close X button
        close_rect = pygame.Rect(modal.right - 44, modal.y + 12, 30, 30)
        close_hover = close_rect.collidepoint(mouse_pos)
        pygame.draw.rect(
            self.screen,
            (95, 38, 46) if close_hover else THEME["panel_elevated"],
            close_rect,
            border_radius=6,
        )
        pygame.draw.rect(self.screen, THEME["panel_border_hi"], close_rect, 1, border_radius=6)
        x_txt = self.fonts.heading.render("X", True, THEME["text_primary"])
        self.screen.blit(x_txt, x_txt.get_rect(center=close_rect.center))

        pygame.draw.line(
            self.screen, THEME["panel_border"], (modal.x + 16, modal.y + 62), (modal.right - 16, modal.y + 62), 1
        )

        # Order recipes so the active order & its prerequisites are pinned right at the top
        dep_recipes = chemistry.get_dependency_tree(self.mission_chem)
        dep_names = {r.product for r in dep_recipes}
        ordered_recipes = list(reversed(dep_recipes)) + [
            r for r in chemistry.RECIPES if r.product not in dep_names
        ]

        # Clip scrollable grid body (leaving room for right scrollbar)
        content_rect = pygame.Rect(modal.x + 16, modal.y + 72, modal.width - 44, modal.height - 86)
        self.screen.set_clip(content_rect)

        cols = 2
        gap = 12
        card_w = (content_rect.width - gap) // cols
        card_h = 84
        rows = math.ceil(len(ordered_recipes) / cols)
        total_h = rows * (card_h + gap)
        max_scroll = max(0.0, float(total_h - content_rect.height + 12))
        self.recipe_scroll = clamp(self.recipe_scroll, 0.0, max_scroll)

        for idx, rec in enumerate(ordered_recipes):
            col_i = idx % cols
            row_i = idx // cols
            cx = content_rect.x + col_i * (card_w + gap)
            cy = int(content_rect.y + row_i * (card_h + gap) - self.recipe_scroll)
            card = pygame.Rect(cx, cy, card_w, card_h)
            if card.bottom < content_rect.top or card.top > content_rect.bottom:
                continue

            is_mission = rec.product == self.mission_chem
            is_prereq = (not is_mission) and (rec.product in dep_names)

            bg = (24, 46, 44) if is_mission else ((24, 38, 56) if is_prereq else THEME["panel_elevated"])
            border = (
                THEME["accent_green"]
                if is_mission
                else (THEME["accent_cyan"] if is_prereq else THEME["panel_border"])
            )
            pygame.draw.rect(self.screen, bg, card, border_radius=8)
            pygame.draw.rect(self.screen, border, card, 1, border_radius=8)

            # Product color dot + title
            pcol = chemistry.get_chemical_color(rec.product)
            pygame.draw.circle(self.screen, pcol, (card.x + 16, card.y + 19), 6)
            pygame.draw.circle(self.screen, (10, 14, 20), (card.x + 16, card.y + 19), 6, 1)

            title_str = f"{rec.product}  (×{rec.yield_amount})"
            self.screen.blit(
                self.fonts.body_bold.render(title_str, True, THEME["text_primary"]),
                (card.x + 28, card.y + 10),
            )

            # Status / Temperature pill on top-right of card
            if is_mission:
                badge_txt, badge_fg, badge_bg = "ACTIVE ORDER", THEME["accent_green"], (16, 62, 46)
            elif is_prereq:
                badge_txt, badge_fg, badge_bg = "PREREQ STEP", THEME["accent_cyan"], (18, 46, 72)
            elif rec.min_temp is not None:
                badge_txt, badge_fg, badge_bg = f">= {int(rec.min_temp)} K", THEME["accent_orange"], (66, 36, 18)
            else:
                badge_txt, badge_fg, badge_bg = "ROOM TEMP", THEME["text_muted"], (22, 28, 40)

            b_surf = self.fonts.tiny.render(badge_txt, True, badge_fg)
            b_rect = pygame.Rect(
                card.right - b_surf.get_width() - 18, card.y + 9, b_surf.get_width() + 10, 19
            )
            pygame.draw.rect(self.screen, badge_bg, b_rect, border_radius=5)
            self.screen.blit(b_surf, b_surf.get_rect(center=b_rect.center))

            # Ingredients line
            ing_parts = [f"{qty}× {name}" for name, qty in rec.ingredients.items()]
            ing_text = " + ".join(ing_parts)
            self.screen.blit(
                self.fonts.small.render(ing_text, True, THEME["text_secondary"]),
                (card.x + 14, card.y + 38),
            )

            # Secondary temperature line if mission/prereq ALSO needs heat
            if (is_mission or is_prereq) and rec.min_temp is not None:
                t_note = f"Heat required: >= {int(rec.min_temp)} K ({int(rec.min_temp - 273.15)}°C)"
                self.screen.blit(
                    self.fonts.small_bold.render(t_note, True, THEME["accent_orange"]),
                    (card.x + 14, card.y + 58),
                )
            else:
                ptype = chemistry.get_chemical_type(rec.product)
                self.screen.blit(
                    self.fonts.small.render(f"Class: {ptype}", True, THEME["text_muted"]),
                    (card.x + 14, card.y + 58),
                )

        self.screen.set_clip(None)

        # Recipe modal scrollbar indicator
        if max_scroll > 0:
            track = pygame.Rect(modal.right - 18, content_rect.y, 6, content_rect.height)
            pygame.draw.rect(self.screen, (26, 34, 46), track, border_radius=3)
            vis_ratio = content_rect.height / (content_rect.height + max_scroll)
            thumb_h = max(32, int(track.height * vis_ratio))
            thumb_y = track.y + int((track.height - thumb_h) * (self.recipe_scroll / max_scroll))
            pygame.draw.rect(
                self.screen, (78, 102, 134), (track.x, thumb_y, track.width, thumb_h), border_radius=3
            )

    # ------------------------------------------------------------------
    # Main Loop
    # ------------------------------------------------------------------

    def run(self) -> None:
        running = True
        while running:
            dt = min(self.clock.tick(FPS) / 1000.0, 1.0 / 30.0)
            running = self.handle_events()
            if not running:
                break
            self.update(dt)
            self.draw()
        pygame.quit()


def main() -> None:
    game = ChemLabGame()
    game.run()


if __name__ == "__main__":
    main()
