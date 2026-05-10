from __future__ import annotations

import re
import asyncio
import requests
from collections import deque

from discord import Embed, Intents, Activity, Status, Color, ActivityType
from discord import FFmpegOpusAudio, Message, utils
from discord.ext import commands
from yt_dlp import YoutubeDL

from discord import VoiceClient, Member, VoiceState
from typing import TYPE_CHECKING, Union, Optional

if TYPE_CHECKING:
    from discord.ext.commands import Bot

from os import getenv

EMBED_COLOR = 0x000000

bot = commands.Bot(
    command_prefix='!',
    intents=Intents.all(),
    activity=Activity(type=ActivityType.listening, name="Music Bot."),
    status=Status.idle,
    help_command=None
)

ytdl_format_options = {
    'format': 'worstaudio',
    'outtmpl': '%(extractor)s-%(id)s-%(title)s.%(ext)s',
    'restrictfilenames': True,
    'noplaylist': True,
    'nocheckcertificate': True,
    'ignoreerrors': False,
    'logtostderr': False,
    'quiet': True,
    'no_warnings': True,
    'default_search': 'auto',
    'source_address': '0.0.0.0',
    'cookiefile': 'www.youtube.com_cookies.txt',    
}

FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
    'options': '-vn'
}


def is_youtube_link(message_content):
    pattern = [
        r'https?://(?:www\.)?youtu\.be/([^/?]+)',
        r'https?://(?:www\.)?youtube\.com/watch\?v=([^&]+)'
    ]
    for valid_url in pattern:
        if re.match(valid_url, message_content):
            return True
    return False


def is_link_valid(url):
    try:
        response = requests.head(url, allow_redirects=True, timeout=5)
        return response.status_code == 200
    except:
        return False


def get_duration(time):
    if time is None:
        return "LIVE STREAM 🟣"
    hours = int(time // 3600)
    minutes = int((time % 3600) // 60)
    seconds = int(time % 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours > 0 else f"{minutes:02d}:{seconds:02d}"


# ─── FIX 4: كل guild عندها state خاص بها ───────────────────────────────────
class GuildState:
    def __init__(self):
        self.voice_client: Optional[VoiceClient] = None
        self.isloop: bool = False
        self.queue: deque = deque()          # FIX 3: queue ديال الأغاني
        self.current: dict = {}
        self.is_playing: bool = False


class Music(commands.Cog):
    def __init__(self, bot):
        self.bot: Bot = bot
        self.guild_states: dict[int, GuildState] = {}  # FIX 4: state منفصل لكل server

    def get_state(self, guild_id: int) -> GuildState:
        if guild_id not in self.guild_states:
            self.guild_states[guild_id] = GuildState()
        return self.guild_states[guild_id]

    def get_data(self, url: str, ctx: commands.Context) -> dict:
        ytdl = YoutubeDL(ytdl_format_options)
        ytdl_info = ytdl.extract_info(url, download=False)
        return {
            'user': ctx.author,
            'title': ytdl_info.get('title', 'Unknown'),
            'url': ytdl_info.get('url'),
            'original_url': url,
            'duration': ytdl_info.get('duration'),
            'thumbnail': ytdl_info.get('thumbnail')
        }

    # ─── FIX 2: play_next بـ callback بدل while True ──────────────────────
    def play_next(self, ctx: commands.Context, state: GuildState):
        """Callback يتسمى أوتوماتيكياً بعد ما تخلص الأغنية"""
        if state.isloop and state.current:
            # كرر نفس الأغنية
            asyncio.run_coroutine_threadsafe(
                self._play_song(ctx, state, state.current),
                self.bot.loop
            )
        elif state.queue:
            # شغل الأغنية الجاية من القائمة
            next_song = state.queue.popleft()
            asyncio.run_coroutine_threadsafe(
                self._play_song(ctx, state, next_song),
                self.bot.loop
            )
        else:
            state.current = {}
            state.is_playing = False

    async def _play_song(self, ctx: commands.Context, state: GuildState, data: dict):
        """تشغيل أغنية فعلياً"""
        if not state.voice_client or not state.voice_client.is_connected():
            return

        state.current = data
        state.is_playing = True

        # FIX 1 + FIX 2: FFmpegOpusAudio مع reconnect options + callback
        audio = FFmpegOpusAudio(data['url'], **FFMPEG_OPTIONS)
        state.voice_client.play(
            audio,
            after=lambda e: self.play_next(ctx, state)
        )

    @commands.Cog.listener()
    async def on_ready(self):
        print(f"✅ Connected To {self.bot.user.name}")

    # ──────────────────────────────────────────────────────────────────────────
    # !play
    # ──────────────────────────────────────────────────────────────────────────
    @commands.command(name='play', aliases=['p', 'ش'])
    async def play_command(self, ctx: commands.Context, *, message: Optional[str]):
        if ctx.author.voice is None:
            await ctx.reply("**:x: You Need To Be In A Voice Channel**")
            return

        if message is None:
            await ctx.reply(f"**{self.bot.command_prefix}play `<song name || URL>`**")
            return

        state = self.get_state(ctx.guild.id)

        # ─── اتصل بالـ voice channel ───────────────────────────────────────
        if not state.voice_client or not state.voice_client.is_connected():
            # FIX 1: حفظ الـ voice_client صح
            state.voice_client = await ctx.author.voice.channel.connect(self_deaf=True)
        elif state.voice_client.channel != ctx.author.voice.channel:
            await state.voice_client.move_to(ctx.author.voice.channel)

        # ─── ابحث أو تحقق من الرابط ───────────────────────────────────────
        if not is_youtube_link(message):
            try:
                ytdl = YoutubeDL({**ytdl_format_options, 'quiet': True})
                info = ytdl.extract_info(f"ytsearch1:{message}", download=False)
                if not info or not info.get('entries'):
                    await ctx.reply(f"**:x: I Couldn't Find `{message}`**")
                    return
                url = info['entries'][0]['webpage_url']
            except Exception:
                await ctx.reply(f"**:x: Search Failed For `{message}`**")
                return
        else:
            if is_link_valid(message):
                url = message
            else:
                await ctx.reply("**:x: Invalid Link**")
                return

        try:
            data = self.get_data(url=url, ctx=ctx)
        except Exception:
            await ctx.reply("**:x: Cannot Fetch This Song**")
            return

        if data['url'] is None:
            await ctx.reply("**:x: Cannot Fetch This Song**")
            return

        # ─── FIX 3: إذا فيه أغنية تشتغل، زيد للـ queue ──────────────────
        if state.is_playing:
            state.queue.append(data)
            embed = Embed(
                description=f"**:ballot_box_with_check: Added To Queue: [{data['title']}]({url}) - [`{get_duration(data['duration'])}`]**",
                color=EMBED_COLOR
            )
            embed.set_thumbnail(url=data['thumbnail'])
            embed.set_footer(text=f"Position: #{len(state.queue)} | By {ctx.author.name}",
                             icon_url=ctx.author.display_avatar.url)
            await ctx.send(embed=embed)
            return

        # ─── شغل مباشرة ───────────────────────────────────────────────────
        embed = Embed(
            description=f"**:arrow_forward: [{data['title']}]({url}) - [`{get_duration(data['duration'])}`]**",
            color=EMBED_COLOR
        )
        embed.set_thumbnail(url=data['thumbnail'])
        embed.set_footer(text=f"By {ctx.author.name}", icon_url=ctx.author.display_avatar.url)
        embed.set_author(name="Now Playing", icon_url=self.bot.user.display_avatar.url)
        await ctx.send(embed=embed)

        await self._play_song(ctx, state, data)

    # ──────────────────────────────────────────────────────────────────────────
    # !skip
    # ──────────────────────────────────────────────────────────────────────────
    @commands.command(name='skip', aliases=['s'])
    async def skip_command(self, ctx: commands.Context):
        if ctx.author.voice is None:
            return
        state = self.get_state(ctx.guild.id)
        if not state.voice_client or ctx.guild.get_member(self.bot.user.id) not in ctx.author.voice.channel.members:
            return

        if state.voice_client.is_playing() or state.voice_client.is_paused():
            if state.current.get('user') and state.current['user'] != ctx.author \
                    and state.current['user'] in ctx.author.voice.channel.members:
                await ctx.reply(f"**:x: Only ({state.current['user'].mention}) Can Skip**")
                return
            state.isloop = False
            state.voice_client.stop()  # هذا يستدعي play_next أوتوماتيكياً
            await ctx.reply(f":track_next: Skipped **{state.current['title']} (`{get_duration(state.current['duration'])}`)**")
        else:
            await ctx.reply("**:x: No Song Is Playing**")

    # ──────────────────────────────────────────────────────────────────────────
    # !stop
    # ──────────────────────────────────────────────────────────────────────────
    @commands.command(name='stop', aliases=['leave', 'disconnect'])
    async def stop_command(self, ctx: commands.Context):
        if ctx.author.voice is None:
            return
        state = self.get_state(ctx.guild.id)
        if not state.voice_client or ctx.guild.get_member(self.bot.user.id) not in ctx.author.voice.channel.members:
            return

        if state.voice_client.is_playing() or state.voice_client.is_paused():
            if state.current.get('user') and state.current['user'] != ctx.author \
                    and state.current['user'] in ctx.author.voice.channel.members:
                await ctx.reply(f"**:x: Only ({state.current['user'].mention}) Can Stop**")
                return

        state.queue.clear()
        state.isloop = False
        state.is_playing = False
        state.current = {}
        await state.voice_client.disconnect()
        await ctx.reply("**:wave: Bye**")

    # ──────────────────────────────────────────────────────────────────────────
    # !repeat / !loop
    # ──────────────────────────────────────────────────────────────────────────
    @commands.command(name='repeat', aliases=['r', 'loop'])
    async def repeat_command(self, ctx: commands.Context):
        if ctx.author.voice is None:
            return
        state = self.get_state(ctx.guild.id)
        if not state.voice_client or ctx.guild.get_member(self.bot.user.id) not in ctx.author.voice.channel.members:
            return

        if not (state.voice_client.is_playing() or state.voice_client.is_paused()):
            await ctx.reply("**:x: No Song Is Playing**")
            return

        if state.current.get('user') and state.current['user'] != ctx.author:
            await ctx.reply(f"**:x: Only ({state.current['user'].mention}) Can Use This**")
            return

        state.isloop = not state.isloop
        if state.isloop:
            await ctx.reply(f"<:repeat:1279207003172110447> Repeat ON: **{state.current['title']} (`{get_duration(state.current['duration'])}`)**")
        else:
            await ctx.reply(f":arrow_forward: Repeat OFF: **{state.current['title']} (`{get_duration(state.current['duration'])}`)**")

    # ──────────────────────────────────────────────────────────────────────────
    # FIX 3: !queue — عرض قائمة الانتظار
    # ──────────────────────────────────────────────────────────────────────────
    @commands.command(name='queue', aliases=['q'])
    async def queue_command(self, ctx: commands.Context):
        state = self.get_state(ctx.guild.id)

        if not state.current and not state.queue:
            await ctx.reply("**:x: Queue Is Empty**")
            return

        lines = []
        if state.current:
            loop_icon = " 🔁" if state.isloop else ""
            lines.append(f"**▶ Now Playing{loop_icon}:** [{state.current['title']}]({state.current['original_url']}) — `{get_duration(state.current['duration'])}`")

        for i, song in enumerate(state.queue, 1):
            lines.append(f"**{i}.** [{song['title']}]({song['original_url']}) — `{get_duration(song['duration'])}`")

        embed = Embed(
            title="🎵 Queue",
            description="\n".join(lines),
            color=EMBED_COLOR
        )
        embed.set_footer(text=f"{len(state.queue)} song(s) in queue")
        await ctx.send(embed=embed)

    # ──────────────────────────────────────────────────────────────────────────
    # !pause / !resume
    # ──────────────────────────────────────────────────────────────────────────
    @commands.command(name='pause')
    async def pause_command(self, ctx: commands.Context):
        if ctx.author.voice is None:
            return
        state = self.get_state(ctx.guild.id)
        if state.voice_client and state.voice_client.is_playing():
            state.voice_client.pause()
            await ctx.reply("**⏸ Paused**")

    @commands.command(name='resume')
    async def resume_command(self, ctx: commands.Context):
        if ctx.author.voice is None:
            return
        state = self.get_state(ctx.guild.id)
        if state.voice_client and state.voice_client.is_paused():
            state.voice_client.resume()
            await ctx.reply("**▶ Resumed**")

    # ──────────────────────────────────────────────────────────────────────────
    # Voice state listener
    # ──────────────────────────────────────────────────────────────────────────
    @commands.Cog.listener()
    async def on_voice_state_update(self, member: Member, before: VoiceState, after: VoiceState):
        if member.id != self.bot.user.id:
            return

        state = self.get_state(member.guild.id)

        if after.channel is None:
            # FIX 1: البوت خرج → reset state
            state.voice_client = None
            state.current = {}
            state.queue.clear()
            state.isloop = False
            state.is_playing = False
        else:
            state.voice_client = utils.get(self.bot.voice_clients, guild=member.guild)


async def on_setup():
    await bot.add_cog(Music(bot))

bot.setup_hook = on_setup
bot.run(getenv('TOKEN'))