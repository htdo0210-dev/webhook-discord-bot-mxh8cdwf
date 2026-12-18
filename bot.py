from collections import defaultdict, deque
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import os
import random
import threading
import time
from typing import Dict, List, Optional, Tuple

import aiohttp
import discord
from discord import app_commands
from google import genai
from gtts import gTTS
from PIL import Image, ImageDraw, ImageFilter, ImageFont

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

GEMINI_API_KEY = (os.environ.get("GEMINI_API_KEY") or "").strip()
ai_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None
ai_enabled_channels = set()

LANGUAGES = {
    "vi": ("Tiếng Việt", "vi"),
    "pt": ("Bồ Đào Nha", "pt"),
    "es": ("Tây Ban Nha", "es"),
    "th": ("Thái", "th"),
    "zh": ("Trung Quốc", "zh-CN"),
    "hi": ("Ấn Độ (Hindi)", "hi"),
    "en": ("Tiếng Anh", "en"),
}

guild_languages = {}

DEFAULT_SPAM_CONFIG = {
    "similarity": 85,
    "rate_count": 5,
    "rate_seconds": 5,
}
guild_spam_config = defaultdict(lambda: DEFAULT_SPAM_CONFIG.copy())
user_message_history = defaultdict(lambda: deque(maxlen=20))

CANDIDATE_FONTS = [
    ".ttf",
    "font.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def _get_lang(guild_id):
    code = guild_languages.get(guild_id, "vi")
    return code, LANGUAGES.get(code, ("Tiếng Việt", "vi"))


def ask_ai(prompt: str, guild_id) -> str:
    if not ai_client:
        return "Chưa cấu hình GEMINI_API_KEY hợp lệ nên tạm chưa gọi được AI."
    _, (lang_name, _) = _get_lang(guild_id)
    full_prompt = f"Hãy luôn trả lời bằng {lang_name}.\n\nNgười dùng: {prompt}"
    try:
        response = ai_client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=full_prompt,
        )
        return (response.text or "")[:2000]
    except Exception as e:
        return f"Lỗi AI: {e}"[:2000]


def _load_font(font_size: int):
    for path in CANDIDATE_FONTS:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, font_size)
            except OSError:
                continue
    return ImageFont.load_default(size=font_size)


def make_gradient_text(
    text: str,
    font_size: int = 120,
    rainbow_colors=(
        (235, 92, 92),
        (245, 145, 85),
        (245, 205, 85),
        (125, 215, 115),
        (95, 200, 175),
    ),
    bg_color=None,
) -> io.BytesIO:
    font = _load_font(font_size)
    temp_img = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    temp_draw = ImageDraw.Draw(temp_img)
    bbox = temp_draw.textbbox((0, 0), text, font=font)
    text_w = max(1, bbox[2] - bbox[0])
    text_h = max(1, bbox[3] - bbox[1])

    pad_x, pad_y = 30, 24
    width = text_w + pad_x * 2
    height = text_h + pad_y * 2

    mask = Image.new("L", (width, height), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.text((pad_x - bbox[0], pad_y - bbox[1]), text, font=font, fill=255)

    grad = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    grad_draw = ImageDraw.Draw(grad)
    num_segments = max(1, len(rainbow_colors) - 1)

    for x in range(width):
        pos = (x / max(1, width - 1)) * num_segments
        idx = min(int(pos), num_segments - 1)
        local_t = pos - idx

        c1 = rainbow_colors[idx]
        c2 = rainbow_colors[idx + 1]
        r = int(c1[0] + (c2[0] - c1[0]) * local_t)
        g = int(c1[1] + (c2[1] - c1[1]) * local_t)
        b = int(c1[2] + (c2[2] - c1[2]) * local_t)
        grad_draw.line([(x, 0), (x, height)], fill=(r, g, b, 255))

    base_fill = (*bg_color, 255) if bg_color else (0, 0, 0, 0)
    out = Image.new("RGBA", (width, height), base_fill)
    out.paste(grad, (0, 0), mask=mask)

    buf = io.BytesIO()
    out.save(buf, format="PNG")
    buf.seek(0)
    return buf


# =====================================================================
# SẢNH BÀI TÂY 52 LÁ + TIẾN LÊN MIỀN NAM
# =====================================================================

SUITS = ["♠", "♣", "♦", "♥"]
RANKS = ["3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A", "2"]
RANK_VAL = {r: i for i, r in enumerate(RANKS)}
SUIT_VAL = {s: i for i, s in enumerate(SUITS)}


def make_deck(shuffled: bool = True) -> List[str]:
    deck = [f"{r}{s}" for r in RANKS for s in SUITS]
    if shuffled:
        random.shuffle(deck)
    return deck


def card_rank(card: str) -> str:
    return card[:-1]


def card_suit(card: str) -> str:
    return card[-1]


def card_score_tlmn(card: str) -> Tuple[int, int]:
    return (RANK_VAL[card_rank(card)], SUIT_VAL[card_suit(card)])


def sort_tlmn_hand(hand: List[str]) -> List[str]:
    return sorted(hand, key=card_score_tlmn)


def classify_tlmn_combo(cards: List[str]) -> Optional[Tuple[str, int, int]]:
    if not cards:
        return None
    ordered = sort_tlmn_hand(cards)
    n = len(ordered)
    ranks = [RANK_VAL[card_rank(c)] for c in ordered]
    top_r, top_s = card_score_tlmn(ordered[-1])

    if n == 1:
        return ("single", top_r, top_s)
    if n == 2 and len(set(ranks)) == 1:
        return ("pair", top_r, top_s)
    if n == 3 and len(set(ranks)) == 1:
        return ("triple", top_r, top_s)
    if n == 4 and len(set(ranks)) == 1:
        return ("four", top_r, top_s)
    if n >= 3 and max(ranks) < RANK_VAL["2"]:
        if all(ranks[i] == ranks[i - 1] + 1 for i in range(1, n)):
            return ("straight", top_r, top_s)
    if n >= 6 and n % 2 == 0 and max(ranks) < RANK_VAL["2"]:
        pairs_ok = all(ranks[i] == ranks[i + 1] for i in range(0, n, 2))
        pair_ranks = [ranks[i] for i in range(0, n, 2)]
        seq_ok = all(
            pair_ranks[i] == pair_ranks[i - 1] + 1
            for i in range(1, len(pair_ranks))
        )
        if pairs_ok and seq_ok:
            return ("seq_pairs", top_r, top_s)
    return None


def can_beat_tlmn(cards: List[str], last_combo: Optional[List[str]]) -> bool:
    combo = classify_tlmn_combo(cards)
    if not combo:
        return False
    if not last_combo:
        return True
    prev = classify_tlmn_combo(last_combo)
    if not prev:
        return True

    ctype, cr, cs = combo
    ptype, pr, ps = prev

    if ptype == "single" and pr == RANK_VAL["2"]:
        if ctype == "four":
            return True
        if ctype == "seq_pairs" and len(cards) >= 6:
            return True
    if ptype == "pair" and pr == RANK_VAL["2"]:
        if ctype == "four":
            return True
        if ctype == "seq_pairs" and len(cards) >= 8:
            return True

    if ctype == ptype and len(cards) == len(last_combo):
        return (cr, cs) > (pr, ps)
    return False


@dataclass
class PlayerSlot:
    user_id: int
    name: str
    avatar_url: str
    coins: int = 1000
    hand: List[str] = field(default_factory=list)
    passed: bool = False


@dataclass
class Lobby:
    guild_id: int
    channel_id: int
    host_id: int
    max_players: int = 6
    min_players: int = 2
    mode: str = "Tiến Lên Miền Nam"
    bet: int = 100
    status: str = "waiting"
    players: Dict[int, PlayerSlot] = field(default_factory=dict)
    deck: List[str] = field(default_factory=list)
    table_cards: List[Tuple[int, str]] = field(default_factory=list)
    tlmn_last_play: List[str] = field(default_factory=list)
    tlmn_last_winner: Optional[int] = None
    turn_order: List[int] = field(default_factory=list)
    turn_idx: int = 0
    message_id: Optional[int] = None


class CardGameStore:
    def __init__(self):
        self.lobbies: Dict[int, Lobby] = {}
        self.wallet: Dict[int, int] = {}
        self.wins: Dict[int, int] = {}
        self.shop_items = [
            ("vien_vang", "Khung Bài Hoàng Gia", 500, "Nâng cấp huy hiệu bàn chơi"),
            ("bo_52_nhung", "Bộ Bài Nhung Đỏ", 800, "Ưu tiên đổi theme bàn VIP"),
            ("bua_may_man", "Bùa Đỏ Tay", 350, "Cộng thêm 50 xu khi thắng ván"),
        ]
        self.owned: Dict[int, List[str]] = {}

    def get_coins(self, user_id: int) -> int:
        return self.wallet.setdefault(user_id, 1000)

    def add_coins(self, user_id: int, amount: int):
        self.wallet[user_id] = max(0, self.get_coins(user_id) + amount)


card_store = CardGameStore()


async def fetch_avatar(
    session: aiohttp.ClientSession, url: str
) -> Optional[Image.Image]:
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=4)) as resp:
            if resp.status == 200:
                data = await resp.read()
                return Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception:
        return None
    return None


def draw_rounded_rect(
    draw: ImageDraw.ImageDraw, xy, radius: int, fill, outline=None, width=1
):
    x0, y0, x1, y1 = xy
    draw.rounded_rectangle(
        [x0, y0, x1, y1], radius=radius, fill=fill, outline=outline, width=width
    )


async def render_lobby_image(lobby: Lobby) -> io.BytesIO:
    W, H = 1120, 560
    img = Image.new("RGBA", (W, H), (14, 24, 21, 255))
    draw = ImageDraw.Draw(img)

    for y in range(H):
        t = y / H
        r = int(12 + 18 * t)
        g = int(42 + 28 * t)
        b = int(34 + 18 * t)
        draw.line([(0, y), (W, y)], fill=(r, g, b, 255))

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse(
        [W // 2 - 420, -180, W // 2 + 420, 260], fill=(212, 168, 72, 48)
    )
    glow = glow.filter(ImageFilter.GaussianBlur(65))
    img = Image.alpha_composite(img, glow)
    draw = ImageDraw.Draw(img)

    draw_rounded_rect(
        draw,
        [18, 18, W - 18, H - 18],
        26,
        fill=(18, 34, 29, 225),
        outline=(214, 175, 86, 255),
        width=3,
    )

    f_title = _load_font(44)
    f_sub = _load_font(22)
    f_badge = _load_font(24)
    f_slot = _load_font(22)
    f_small = _load_font(18)

    title = "SẢNH BÀI TÂY 52 LÁ"
    tb = draw.textbbox((0, 0), title, font=f_title)
    tw = tb[2] - tb[0]
    draw_rounded_rect(
        draw,
        [W // 2 - tw // 2 - 44, 34, W // 2 + tw // 2 + 44, 98],
        18,
        fill=(92, 22, 28, 255),
        outline=(235, 198, 108, 255),
        width=2,
    )
    draw.text(
        (W // 2 - tw // 2, 40), title, font=f_title, fill=(252, 228, 156, 255)
    )

    sub = f"Chế độ: {lobby.mode}  •  Cược: {lobby.bet} xu  •  Bộ bài: 52 lá chuẩn"
    sb = draw.textbbox((0, 0), sub, font=f_sub)
    draw.text(
        (W // 2 - (sb[2] - sb[0]) // 2, 108),
        sub,
        font=f_sub,
        fill=(218, 226, 218, 255),
    )

    count_txt = f"Người Chơi {len(lobby.players)}/{lobby.max_players}"
    cb = draw.textbbox((0, 0), count_txt, font=f_badge)
    cw = cb[2] - cb[0]
    draw_rounded_rect(
        draw,
        [W // 2 - cw // 2 - 28, 146, W // 2 + cw // 2 + 28, 186],
        12,
        fill=(44, 33, 16, 255),
        outline=(214, 175, 86, 255),
        width=2,
    )
    draw.text(
        (W // 2 - cw // 2, 152),
        count_txt,
        font=f_badge,
        fill=(247, 214, 120, 255),
    )

    draw_rounded_rect(
        draw,
        [48, 202, W - 48, 456],
        20,
        fill=(244, 236, 214, 248),
        outline=(145, 112, 48, 255),
        width=3,
    )

    players = list(lobby.players.values())
    cols = 2
    card_w, card_h = 472, 68
    gap_x, gap_y = 28, 12
    start_x = 68
    start_y = 218

    async with aiohttp.ClientSession() as session:
        for i in range(min(6, max(len(players), 4))):
            r = i // cols
            c = i % cols
            x0 = start_x + c * (card_w + gap_x)
            y0 = start_y + r * (card_h + gap_y)
            x1, y1 = x0 + card_w, y0 + card_h

            if i < len(players):
                p = players[i]
                is_host = p.user_id == lobby.host_id
                draw_rounded_rect(
                    draw,
                    [x0, y0, x1, y1],
                    14,
                    fill=(255, 250, 238, 255),
                    outline=(196, 152, 62, 255),
                    width=2,
                )

                av = await fetch_avatar(session, p.avatar_url)
                if av:
                    av = av.resize((48, 48))
                    mask = Image.new("L", (48, 48), 0)
                    ImageDraw.Draw(mask).ellipse([0, 0, 48, 48], fill=255)
                    img.paste(av, (x0 + 10, y0 + 10), mask)
                else:
                    draw.ellipse(
                        [x0 + 10, y0 + 10, x0 + 58, y0 + 58],
                        fill=(70, 90, 82, 255),
                    )

                tag = "👑 " if is_host else ""
                name_short = p.name if len(p.name) <= 18 else p.name[:17] + "…"
                draw.text(
                    (x0 + 70, y0 + 11),
                    f"{i + 1}. {tag}{name_short}",
                    font=f_slot,
                    fill=(32, 26, 20, 255),
                )
                wins = card_store.wins.get(p.user_id, 0)
                if lobby.status == "playing":
                    st = "Bỏ lượt" if p.passed else f"{len(p.hand)} lá"
                    info = f"{p.coins} xu • {wins} thắng • {st}"
                else:
                    role = "Chủ bàn" if is_host else "Sẵn sàng"
                    info = f"{p.coins} xu • {wins} thắng • {role}"
                draw.text(
                    (x0 + 70, y0 + 39),
                    info,
                    font=f_small,
                    fill=(104, 84, 52, 255),
                )
            else:
                draw_rounded_rect(
                    draw,
                    [x0, y0, x1, y1],
                    14,
                    fill=(228, 217, 190, 170),
                    outline=(176, 154, 112, 200),
                    width=1,
                )
                draw.text(
                    (x0 + 22, y0 + 22),
                    f"{i + 1}. Ghế trống",
                    font=f_small,
                    fill=(120, 106, 82, 255),
                )

    if lobby.status == "waiting":
        need = max(0, lobby.min_players - len(lobby.players))
        foot = (
            f"Cần thêm {need} người để bắt đầu (tối thiểu {lobby.min_players})"
            if need > 0
            else "Đủ người! Chủ phòng có thể bấm Bắt Đầu."
        )
    else:
        cur_id = lobby.turn_order[lobby.turn_idx] if lobby.turn_order else None
        cur_name = lobby.players[cur_id].name if cur_id in lobby.players else "—"
        if lobby.mode == "Tiến Lên Miền Nam":
            last_str = (
                " ".join(lobby.tlmn_last_play) if lobby.tlmn_last_play else "Tự do"
            )
            foot = f"TLMN • Lượt: {cur_name} • Bàn: {last_str}"
        else:
            foot = f"Đang đấu bài • Lượt: {cur_name} • Còn {len(lobby.deck)} lá"

    fb = draw.textbbox((0, 0), foot, font=f_sub)
    draw.text(
        (W // 2 - (fb[2] - fb[0]) // 2, 476),
        foot,
        font=f_sub,
        fill=(246, 223, 154, 255),
    )
    draw.text(
        (W // 2 - 220, 512),
        "Bấm [Xem Bài] để xem tay bài • [Đánh Bài] nhập bài (VD: 3♠ hoặc K♥ Q♦)",
        font=f_small,
        fill=(178, 196, 188, 255),
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


class RoomSettingsModal(discord.ui.Modal, title="Cài đặt phòng Bài Tây"):
    mode_input = discord.ui.TextInput(
        label="Chế độ (Tien Len / Rut La Cao)",
        default="Tien Len",
        max_length=20,
    )
    bet_input = discord.ui.TextInput(
        label="Mức cược (xu)", default="100", max_length=6
    )
    max_input = discord.ui.TextInput(
        label="Số người tối đa (2-6)", default="4", max_length=1
    )

    def __init__(
        self, store: CardGameStore, guild_id: int, lobby_message: discord.Message
    ):
        super().__init__()
        self.store = store
        self.guild_id = guild_id
        self.lobby_message = lobby_message

    async def on_submit(self, interaction: discord.Interaction):
        lobby = self.store.lobbies.get(self.guild_id)
        if not lobby:
            return await interaction.response.send_message(
                "Phòng không tồn tại.", ephemeral=True
            )
        try:
            bet = max(10, int(self.bet_input.value))
            max_p = min(6, max(2, int(self.max_input.value)))
        except ValueError:
            return await interaction.response.send_message(
                "Nhập số hợp lệ nhé.", ephemeral=True
            )
        raw_mode = self.mode_input.value.strip().lower()
        lobby.mode = (
            "Rút Lá Cao"
            if ("rut" in raw_mode or "cao" in raw_mode)
            else "Tiến Lên Miền Nam"
        )
        lobby.bet = bet
        lobby.max_players = max_p
        buf = await render_lobby_image(lobby)
        await self.lobby_message.edit(
            attachments=[discord.File(buf, filename="bai_tay_lobby.png")]
        )
        await interaction.response.send_message(
            f"Đã cập nhật: **{lobby.mode}**, cược **{bet} xu**, tối đa **{max_p} người**.",
            ephemeral=True,
        )


class PlayCardsModal(discord.ui.Modal, title="Đánh bài Tiến Lên Miền Nam"):
    cards_input = discord.ui.TextInput(
        label="Nhập lá bài (VD: 3♠ hoặc 10♦ J♥ Q♣ K♠)",
        placeholder="Cách nhau bằng dấu cách",
        max_length=60,
    )

    def __init__(
        self, store: CardGameStore, guild_id: int, lobby_message: discord.Message
    ):
        super().__init__()
        self.store = store
        self.guild_id = guild_id
        self.lobby_message = lobby_message

    async def on_submit(self, interaction: discord.Interaction):
        lobby = self.store.lobbies.get(self.guild_id)
        if not lobby or lobby.status != "playing":
            return await interaction.response.send_message(
                "Ván chưa bắt đầu.", ephemeral=True
            )
        uid = interaction.user.id
        if lobby.turn_order[lobby.turn_idx] != uid:
            return await interaction.response.send_message(
                "Chưa tới lượt bạn.", ephemeral=True
            )
        player = lobby.players[uid]
        chosen = [
            c.strip().upper() for c in self.cards_input.value.split() if c.strip()
        ]
        normalized = []
        for c in chosen:
            if len(c) >= 2 and c[-1] in ("S", "C", "D", "H"):
                suit_map = {"S": "♠", "C": "♣", "D": "♦", "H": "♥"}
                c = c[:-1] + suit_map[c[-1]]
            normalized.append(c)

        hand_copy = list(player.hand)
        for c in normalized:
            if c not in hand_copy:
                return await interaction.response.send_message(
                    f"Bạn không có lá **{c}** trên tay.", ephemeral=True
                )
            hand_copy.remove(c)

        if not can_beat_tlmn(normalized, lobby.tlmn_last_play or None):
            return await interaction.response.send_message(
                "Bộ bài không hợp lệ hoặc không chặt được bài hiện tại.",
                ephemeral=True,
            )

        player.hand = hand_copy
        player.passed = False
        lobby.tlmn_last_play = sort_tlmn_hand(normalized)
        lobby.tlmn_last_winner = uid

        if not player.hand:
            pot = lobby.bet * len(lobby.turn_order)
            bonus = 50 if "bua_may_man" in self.store.owned.get(uid, []) else 0
            self.store.add_coins(uid, pot + bonus)
            self.store.wins[uid] = self.store.wins.get(uid, 0) + 1
            for pl in lobby.players.values():
                pl.coins = self.store.get_coins(pl.user_id)
                pl.hand.clear()
                pl.passed = False
            lobby.status = "waiting"
            lobby.tlmn_last_play.clear()
            buf = await render_lobby_image(lobby)
            await self.lobby_message.edit(
                attachments=[discord.File(buf, filename="bai_tay_lobby.png")]
            )
            await interaction.response.send_message(
                f"🏆 **{player.name}** về nhất Tiến Lên Miền Nam và ăn **{pot + bonus} xu**!"
            )
            return

        total = len(lobby.turn_order)
        for step in range(1, total + 1):
            nxt = (lobby.turn_idx + step) % total
            if not lobby.players[lobby.turn_order[nxt]].passed:
                lobby.turn_idx = nxt
                break

        buf = await render_lobby_image(lobby)
        await self.lobby_message.edit(
            attachments=[discord.File(buf, filename="bai_tay_lobby.png")]
        )
        await interaction.response.send_message(
            f"**{player.name}** đánh: **{' '.join(lobby.tlmn_last_play)}**",
            ephemeral=True,
        )


class LobbyView(discord.ui.View):
    def __init__(
        self, store: CardGameStore, guild_id: int, timeout: Optional[float] = None
    ):
        super().__init__(timeout=timeout)
        self.store = store
        self.guild_id = guild_id

    def _lobby(self) -> Optional[Lobby]:
        return self.store.lobbies.get(self.guild_id)

    async def refresh_message(self, interaction: discord.Interaction):
        lobby = self._lobby()
        if not lobby:
            return
        buf = await render_lobby_image(lobby)
        file = discord.File(buf, filename="bai_tay_lobby.png")
        view = LobbyView(self.store, self.guild_id)
        if interaction.response.is_done():
            await interaction.message.edit(attachments=[file], view=view)
        else:
            await interaction.response.edit_message(attachments=[file], view=view)

    @discord.ui.button(
        label="Tham Gia", style=discord.ButtonStyle.success, emoji="✅", row=0
    )
    async def join_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        lobby = self._lobby()
        if not lobby:
            return await interaction.response.send_message(
                "Phòng không còn tồn tại.", ephemeral=True
            )
        if lobby.status == "playing":
            return await interaction.response.send_message(
                "Ván đang diễn ra, đợi ván sau nhé.", ephemeral=True
            )
        if len(lobby.players) >= lobby.max_players:
            return await interaction.response.send_message(
                "Phòng đã đủ người.", ephemeral=True
            )

        uid = interaction.user.id
        if uid not in lobby.players:
            lobby.players[uid] = PlayerSlot(
                user_id=uid,
                name=interaction.user.display_name,
                avatar_url=interaction.user.display_avatar.url,
                coins=self.store.get_coins(uid),
            )
        await self.refresh_message(interaction)

    @discord.ui.button(
        label="Rời khỏi", style=discord.ButtonStyle.secondary, emoji="✖️", row=0
    )
    async def leave_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        lobby = self._lobby()
        if not lobby:
            return await interaction.response.send_message(
                "Phòng không còn tồn tại.", ephemeral=True
            )
        uid = interaction.user.id
        if uid not in lobby.players:
            return await interaction.response.send_message(
                "Bạn chưa ở trong phòng.", ephemeral=True
            )

        lobby.players.pop(uid)
        if uid in lobby.turn_order:
            lobby.turn_order.remove(uid)
        if not lobby.players:
            self.store.lobbies.pop(self.guild_id, None)
            return await interaction.response.edit_message(
                content="Phòng bài tây đã đóng vì hết người.",
                attachments=[],
                view=None,
            )
        if lobby.host_id == uid:
            lobby.host_id = next(iter(lobby.players.keys()))
        await self.refresh_message(interaction)

    @discord.ui.button(label="Hủy", style=discord.ButtonStyle.danger, row=0)
    async def cancel_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        lobby = self._lobby()
        if not lobby:
            return await interaction.response.send_message(
                "Phòng không còn tồn tại.", ephemeral=True
            )
        if interaction.user.id != lobby.host_id:
            return await interaction.response.send_message(
                "Chỉ chủ phòng mới được hủy.", ephemeral=True
            )
        self.store.lobbies.pop(self.guild_id, None)
        await interaction.response.edit_message(
            content="Chủ phòng đã hủy sảnh bài tây.", attachments=[], view=None
        )

    @discord.ui.button(
        label="Bắt Đầu", style=discord.ButtonStyle.success, emoji="🚀", row=1
    )
    async def start_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        lobby = self._lobby()
        if not lobby:
            return await interaction.response.send_message(
                "Phòng không còn tồn tại.", ephemeral=True
            )
        if interaction.user.id != lobby.host_id:
            return await interaction.response.send_message(
                "Chỉ chủ phòng mới được bắt đầu.", ephemeral=True
            )
        if len(lobby.players) < lobby.min_players:
            return await interaction.response.send_message(
                f"Cần tối thiểu {lobby.min_players} người.", ephemeral=True
            )

        lobby.status = "playing"
        lobby.deck = make_deck(shuffled=True)
        lobby.table_cards.clear()
        lobby.tlmn_last_play.clear()
        lobby.tlmn_last_winner = None
        lobby.turn_order = list(lobby.players.keys())
        lobby.turn_idx = 0

        hand_size = 13 if lobby.mode == "Tiến Lên Miền Nam" else 3
        for p in lobby.players.values():
            p.passed = False
            cards = [
                lobby.deck.pop() for _ in range(min(hand_size, len(lobby.deck)))
            ]
            p.hand = (
                sort_tlmn_hand(cards)
                if lobby.mode == "Tiến Lên Miền Nam"
                else cards
            )
            self.store.add_coins(p.user_id, -lobby.bet)
            p.coins = self.store.get_coins(p.user_id)

        await self.refresh_message(interaction)

    @discord.ui.button(
        label="Xem Bài", style=discord.ButtonStyle.primary, emoji="🃏", row=2
    )
    async def peek_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        lobby = self._lobby()
        p = lobby.players.get(interaction.user.id) if lobby else None
        if not p or not p.hand:
            return await interaction.response.send_message(
                "Chưa có bài trên tay (hãy tham gia và bấm Bắt Đầu).",
                ephemeral=True,
            )
        await interaction.response.send_message(
            f"Bài của bạn ({len(p.hand)} lá): **{'  '.join(p.hand)}**",
            ephemeral=True,
        )

    @discord.ui.button(
        label="Đánh Bài", style=discord.ButtonStyle.primary, emoji="🔥", row=2
    )
    async def play_card_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        lobby = self._lobby()
        if not lobby or lobby.status != "playing":
            return await interaction.response.send_message(
                "Ván chưa bắt đầu.", ephemeral=True
            )
        if lobby.mode == "Tiến Lên Miền Nam":
            return await interaction.response.send_modal(
                PlayCardsModal(self.store, self.guild_id, interaction.message)
            )

        uid = interaction.user.id
        if lobby.turn_order[lobby.turn_idx] != uid:
            return await interaction.response.send_message(
                "Chưa tới lượt bạn.", ephemeral=True
            )
        player = lobby.players[uid]
        card = player.hand.pop(0)
        lobby.table_cards.append((uid, card))
        if len(lobby.table_cards) == len(lobby.turn_order):
            winner_id, win_card = max(
                lobby.table_cards, key=lambda x: card_score_tlmn(x[1])
            )
            pot = lobby.bet * len(lobby.turn_order)
            self.store.add_coins(winner_id, pot)
            self.store.wins[winner_id] = self.store.wins.get(winner_id, 0) + 1
            for pl in lobby.players.values():
                pl.coins = self.store.get_coins(pl.user_id)
                pl.hand.clear()
            lobby.status = "waiting"
            summary = ", ".join(
                f"{lobby.players[i].name}: **{c}**" for i, c in lobby.table_cards
            )
            await interaction.response.defer()
            await self.refresh_message(interaction)
            await interaction.followup.send(
                f"Kết quả: {summary}\n🏆 **{lobby.players[winner_id].name}** ăn **{pot} xu** ({win_card})!"
            )
            return
        lobby.turn_idx = (lobby.turn_idx + 1) % len(lobby.turn_order)
        await self.refresh_message(interaction)

    @discord.ui.button(
        label="Bỏ Lượt", style=discord.ButtonStyle.secondary, emoji="⏭️", row=2
    )
    async def pass_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        lobby = self._lobby()
        if (
            not lobby
            or lobby.status != "playing"
            or lobby.mode != "Tiến Lên Miền Nam"
        ):
            return await interaction.response.send_message(
                "Chỉ dùng khi đang chơi Tiến Lên Miền Nam.", ephemeral=True
            )
        uid = interaction.user.id
        if lobby.turn_order[lobby.turn_idx] != uid:
            return await interaction.response.send_message(
                "Chưa tới lượt bạn.", ephemeral=True
            )
        lobby.players[uid].passed = True
        active = [pid for pid in lobby.turn_order if not lobby.players[pid].passed]
        if len(active) <= 1:
            winner_id = active[0] if active else uid
            lobby.tlmn_last_play.clear()
            for pl in lobby.players.values():
                pl.passed = False
            lobby.turn_idx = lobby.turn_order.index(winner_id)
        else:
            total = len(lobby.turn_order)
            for step in range(1, total + 1):
                nxt = (lobby.turn_idx + step) % total
                if not lobby.players[lobby.turn_order[nxt]].passed:
                    lobby.turn_idx = nxt
                    break
        await self.refresh_message(interaction)

    @discord.ui.button(
        label="Hướng dẫn", style=discord.ButtonStyle.secondary, emoji="📚", row=3
    )
    async def guide_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        txt = (
            "**Luật Bài Tây 52 Lá**\n"
            "• **Tiến Lên Miền Nam:** Chia 13 lá/người. Bấm **Đánh Bài** nhập kiểu `3♠` hoặc `10♦ J♥ Q♣ K♠` (hỗ trợ `S/C/D/H`). Bấm **Bỏ Lượt** khi không chặt được.\n"
            "• **Rút Lá Cao:** Chia 3 lá/người, mỗi lượt đánh 1 lá, cao nhất ăn pot."
        )
        await interaction.response.send_message(txt, ephemeral=True)

    @discord.ui.button(
        label="Cài đặt phòng",
        style=discord.ButtonStyle.secondary,
        emoji="⚙️",
        row=3,
    )
    async def settings_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        lobby = self._lobby()
        if not lobby or interaction.user.id != lobby.host_id:
            return await interaction.response.send_message(
                "Chỉ chủ phòng mới đổi được cài đặt.", ephemeral=True
            )
        await interaction.response.send_modal(
            RoomSettingsModal(self.store, self.guild_id, interaction.message)
        )

    @discord.ui.button(
        label="Quản lý", style=discord.ButtonStyle.secondary, emoji="🚫", row=3
    )
    async def manage_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        lobby = self._lobby()
        if not lobby or interaction.user.id != lobby.host_id:
            return await interaction.response.send_message(
                "Chỉ chủ phòng mới quản lý được.", ephemeral=True
            )
        names = (
            "\n".join(f"• `{uid}` — {p.name}" for uid, p in lobby.players.items())
            or "Trống"
        )
        await interaction.response.send_message(
            f"Dùng `/baitay-kick user_id:<id>` để kick người chơi:\n{names}",
            ephemeral=True,
        )

    @discord.ui.button(
        label="BXH", style=discord.ButtonStyle.secondary, emoji="🏆", row=3
    )
    async def lb_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        top = sorted(
            self.store.wallet.items(), key=lambda x: x[1], reverse=True
        )[:10]
        if not top:
            return await interaction.response.send_message(
                "Chưa có dữ liệu BXH.", ephemeral=True
            )
        lines = [
            f"{idx+1}. <@{uid}> — **{coins} xu** ({self.store.wins.get(uid, 0)} thắng)"
            for idx, (uid, coins) in enumerate(top)
        ]
        await interaction.response.send_message(
            "**🏆 BXH Bài Tây**\n" + "\n".join(lines), ephemeral=True
        )

    @discord.ui.button(
        label="Cửa Hàng", style=discord.ButtonStyle.secondary, emoji="🛒", row=3
    )
    async def shop_btn(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        coins = self.store.get_coins(interaction.user.id)
        lines = [
            f"`{code}` — **{name}** ({price} xu): {desc}"
            for code, name, price, desc in self.store.shop_items
        ]
        await interaction.response.send_message(
            f"Xu hiện có: **{coins}**\n"
            + "\n".join(lines)
            + "\nDùng `/baitay-mua ma:<code>` để mua.",
            ephemeral=True,
        )


@tree.command(name="baitay", description="Mở sảnh phòng chờ Bài Tây 52 lá")
async def baitay_cmd(interaction: discord.Interaction):
    if not interaction.guild_id:
        return await interaction.response.send_message(
            "Chỉ dùng trong server.", ephemeral=True
        )
    uid = interaction.user.id
    lobby = Lobby(
        guild_id=interaction.guild_id,
        channel_id=interaction.channel_id,
        host_id=uid,
        players={
            uid: PlayerSlot(
                user_id=uid,
                name=interaction.user.display_name,
                avatar_url=interaction.user.display_avatar.url,
                coins=card_store.get_coins(uid),
            )
        },
    )
    card_store.lobbies[interaction.guild_id] = lobby
    await interaction.response.defer()
    buf = await render_lobby_image(lobby)
    msg = await interaction.followup.send(
        file=discord.File(buf, filename="bai_tay_lobby.png"),
        view=LobbyView(card_store, interaction.guild_id),
    )
    lobby.message_id = msg.id


@tree.command(name="baitay-mua", description="Mua vật phẩm trong cửa hàng Bài Tây")
async def baitay_buy(interaction: discord.Interaction, ma: str):
    item = next((x for x in card_store.shop_items if x[0] == ma), None)
    if not item:
        return await interaction.response.send_message(
            "Mã vật phẩm không tồn tại.", ephemeral=True
        )
    code, name, price, _ = item
    coins = card_store.get_coins(interaction.user.id)
    if coins < price:
        return await interaction.response.send_message(
            f"Không đủ xu (cần {price}, có {coins}).", ephemeral=True
        )
    card_store.add_coins(interaction.user.id, -price)
    card_store.owned.setdefault(interaction.user.id, []).append(code)
    await interaction.response.send_message(
        f"Đã mua **{name}**!", ephemeral=True
    )


@tree.command(name="baitay-kick", description="Chủ phòng kick người chơi khỏi sảnh Bài Tây")
async def baitay_kick(interaction: discord.Interaction, user_id: str):
    lobby = card_store.lobbies.get(interaction.guild_id or 0)
    if not lobby or interaction.user.id != lobby.host_id:
        return await interaction.response.send_message("Chỉ chủ phòng mới được kick.", ephemeral=True)
    try:
        target = int(user_id)
    except ValueError:
        return await interaction.response.send_message("ID không hợp lệ.", ephemeral=True)
    if target == lobby.host_id:
        return await interaction.response.send_message("Không thể tự kick chủ phòng.", ephemeral=True)
    lobby.players.pop(target, None)
    if target in lobby.turn_order:
        lobby.turn_order.remove(target)
    await interaction.response.send_message(f"Đã mời `{target}` rời phòng.", ephemeral=True)
)
async def baitay_kick(interaction: discord.Interaction, user_id: str):
    lobby = card_store.lobbies.get(interaction.guild_id or 0)
    if not lobby or interaction.user.id != lobby.host_id:
        return await interaction.response.send_message(
            "Chỉ chủ phòng mới được kick.", ephemeral=True
        )
    try:
        target = int(user_id)
    except ValueError:
        return await interaction.response.send_message(
            "ID không hợp lệ.", ephemeral=True
        )
    if target == lobby.host_id:
        return await interaction.response.send_message(
            "Không thể tự kick chủ phòng.", ephemeral=True
        )
    lobby.players.pop(target, None)
    if target in lobby.turn_order:
        lobby.turn_order.remove(target)
    await interaction.response.send_message(
        f"Đã mời `{target}` rời phòng.", ephemeral=True
    )
    if not lobby or interaction.user.id != lobby.host_id:
        return await interaction.response.send_message(
            "Chỉ chủ phòng mới được kick.", ephemeral=True
        )
    try:
        target = int(user_id)
    except ValueError:
        return await interaction.response.send_message(
            "ID không hợp lệ.", ephemeral=True
        )
    if target == lobby.host_id:
        return await interaction.response.send_message(
            "Không thể tự kick chủ phòng.", ephemeral=True
        )
    lobby.players.pop(target, None)
    if target in lobby.turn_order:
        lobby.turn_order.remove(target)
    await interaction.response.send_message(
        f"Đã mời `{target}` rời phòng.", ephemeral=True
    )
        return await interaction.response.send_message(
            "Chỉ chủ phòng mới được kick.", ephemeral=True
        )
    try:
        target = int(user_id)
    except ValueError:
        return await interaction.response.send_message(
            "ID không hợp lệ.", ephemeral=True
        )
    if target == lobby.host_id:
        return await interaction.response.send_message(
            "Không thể tự kick chủ phòng.", ephemeral=True
        )
    lobby.players.pop(target, None)
    if target in lobby.turn_order:
        lobby.turn_order.remove(target)
    await interaction.response.send_message(
        f"Đã mời `{target}` rời phòng.", ephemeral=True
    )
