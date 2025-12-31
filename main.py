import json
import os
import discord
from discord.ext import commands

TOKEN = os.getenv('TOKEN')
STATIONS_FILE = "stations.json"

# ---------- Intents ----------
intents = discord.Intents.default()
intents.voice_states = True
intents.members = True
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents)


# ---------- Station manager ----------
class StationManager:
    def __init__(self, path: str):
        self.path = path
        self.stations = {}
        self.mtime = 0
        self.load()

    def load(self):
        with open(self.path, "r", encoding="utf-8") as f:
            self.stations = json.load(f)
        self.mtime = os.path.getmtime(self.path)

    def reload_if_changed(self):
        mtime = os.path.getmtime(self.path)
        if mtime != self.mtime:
            self.load()
            return True
        return False


stations = StationManager(STATIONS_FILE)

current_volume = 1.0

# ---------- Audio ----------
def audio_source(url: str):
    source = discord.FFmpegPCMAudio(
        url,
        before_options="-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
        options="-vn"
    )
    return discord.PCMVolumeTransformer(source, volume=current_volume)


# ---------- UI ----------
class RadioView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.build()

    def build(self):
        self.clear_items()
        stations.reload_if_changed()
        for name, url in stations.stations.items():
            self.add_item(RadioButton(name, url))
        self.add_item(StopButton())
        self.add_item(DisconnectButton())
        self.add_item(ReloadButton(self))


class RadioButton(discord.ui.Button):
    def __init__(self, name: str, url: str):
        super().__init__(
            label=name,
            style=discord.ButtonStyle.primary,
            custom_id=f"radio_{name}"
        )
        self.stream_url = url

    async def callback(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client

        if not vc:
            await interaction.response.send_message("Бот не подключён к голосовому каналу", ephemeral=True)
            return

        if vc.is_playing():
            vc.stop()

        vc.play(audio_source(self.stream_url))
        await interaction.response.send_message(
            f"▶️ Включено: **{self.label}** | 🔊 Громкость: {int(current_volume * 100)}%",
            ephemeral=True
        )


class VolumeDownButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="🔉 -10%",
            style=discord.ButtonStyle.secondary,
            custom_id="volume_down"
        )

    async def callback(self, interaction: discord.Interaction):
        global current_volume
        vc = interaction.guild.voice_client

        print(f"=== VOLUME DOWN DEBUG ===")
        print(f"VC exists: {vc is not None}")
        print(f"VC is playing: {vc.is_playing() if vc else False}")
        print(f"VC source: {vc.source if vc else None}")
        print(f"Source type: {type(vc.source) if vc and vc.source else None}")

        if not vc:
            await interaction.response.send_message("Бот не подключён к голосовому каналу", ephemeral=True)
            return

        old_volume = current_volume
        current_volume = max(0.0, current_volume - 0.1)

        print(f"Old volume: {old_volume}")
        print(f"New volume: {current_volume}")

        # Применяем к текущему источнику, если что-то играет
        if vc.source and isinstance(vc.source, discord.PCMVolumeTransformer):
            vc.source.volume = current_volume
            print(f"Applied volume to source: {vc.source.volume}")
        else:
            print("Source is not PCMVolumeTransformer or doesn't exist")

        print(f"========================")

        await interaction.response.send_message(f"🔉 Громкость: {int(current_volume * 100)}%", ephemeral=True)


class VolumeUpButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="🔊 +10%",
            style=discord.ButtonStyle.secondary,
            custom_id="volume_up"
        )

    async def callback(self, interaction: discord.Interaction):
        global current_volume
        vc = interaction.guild.voice_client

        if not vc:
            await interaction.response.send_message("Бот не подключён к голосовому каналу", ephemeral=True)
            return

        current_volume = min(2.0, current_volume + 0.1)  # Максимум 200%

        if vc.source and isinstance(vc.source, discord.PCMVolumeTransformer):
            vc.source.volume = current_volume

        await interaction.response.send_message(f"🔊 Громкость: {int(current_volume * 100)}%", ephemeral=True)


class StopButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="⏹ Stop",
            style=discord.ButtonStyle.danger,
            custom_id="radio_stop"
        )

    async def callback(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client

        if vc and vc.is_playing():
            vc.stop()
            await interaction.response.send_message("⏹ Остановлено", ephemeral=True)
        else:
            await interaction.response.send_message("Сейчас ничего не играет", ephemeral=True)


class DisconnectButton(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="🚪 Disconnect",
            style=discord.ButtonStyle.secondary,
            custom_id="radio_disconnect"
        )

    async def callback(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client

        if vc:
            await vc.disconnect()
            await interaction.response.send_message("👋 Бот отключился от голосового канала", ephemeral=True)
        else:
            await interaction.response.send_message("Бот не подключён к голосовому каналу", ephemeral=True)


class ReloadButton(discord.ui.Button):
    def __init__(self, view: RadioView):
        super().__init__(
            label="🔄 Reload",
            style=discord.ButtonStyle.secondary,
            custom_id="radio_reload"
        )
        self.view_ref = view

    async def callback(self, interaction: discord.Interaction):
        stations.load()
        self.view_ref.build()
        await interaction.message.edit(view=self.view_ref)
        await interaction.response.send_message("♻ Станции обновлены", ephemeral=True)

@bot.tree.command(name="radio")
async def radio(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message("❌ Команда доступна только на сервере", ephemeral=True)
        return

    member = interaction.guild.get_member(interaction.user.id)

    if not member:
        await interaction.response.send_message("❌ Не удалось получить информацию об участнике", ephemeral=True)
        return

    print(f"User: {member.name}, Voice: {member.voice}")

    if not member.voice:
        await interaction.response.send_message("❌ Ты должен быть в голосовом канале", ephemeral=True)
        return

    if not member.voice.channel:
        await interaction.response.send_message("❌ Не удалось определить голосовой канал", ephemeral=True)
        return

    channel = member.voice.channel

    if interaction.guild.voice_client:
        vc = interaction.guild.voice_client
        if vc.channel != channel:
            await vc.move_to(channel)
    else:
        vc = await channel.connect()

    await interaction.response.send_message("🎶 Выбери станцию:", view=RadioView())


# ---------- Events ----------
@bot.event
async def on_ready():
    await bot.tree.sync()
    await bot.change_presence(
        status=discord.Status.online,
        activity=discord.Game(name="Радио")
    )
    print(f"✅ Logged in as {bot.user}")


# ---------- Run ----------
bot.run(TOKEN)
