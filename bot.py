
import discord
from discord.ext import commands, tasks
import json
import os
import asyncio
from datetime import datetime, timedelta, timezone
import sqlite3
import random
import re
import chat_exporter # Make sure to install: pip install py-discord-html-transcripts
import io # Import io module for BytesIO

# --- Konfiguracja bota i Intents ---
intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.guilds = True
intents.invites = True
intents.voice_states = True

bot = commands.Bot(command_prefix='!', intents=intents)

CONFIG_FILE = 'config.json'
DB_NAME = 'invites_data.db'
conn = None

current_session_start_time = datetime.now() 
BOT_OWNER = "iiglobus"
BANNER_GIF_URL = "https://cdn.discordcdn.com/attachments/1404132172389941349/1404149863381209199/baner.gif?ex=689a23f7&is=6898d277&hm=8fb83bcb1c86306f34cea25936d072b22d6d5a224e1412fa6eb51fd5fa812981&"
ANIMATED_GIVEAWAY_BANNER_URL = "https://i.imgur.com/example_giveaway_banner.gif"
BOT_DESCRIPTION = "Jestem botem serwera, który potrafi nadawać role nowym członkom, śledzić zaproszenia oraz dostarczać informacji o sobie." 
SUPPORT_SERVER_INVITE_LINK = "https://discord.gg/XnF3EGsEnp" 

GREETINGS_TRIGGER = [
    "cześć", "witaj", "witam", "dzień dobry", "dobry wieczór", "halo", "hej",
    "siema", "siemka", "siemano", "elo", "eluwina", "yo", "hejka", "hejcia",
    "hejeczka", "witoj", "witojcie", "siemanko", "elo mordeczko", "elo ziomek",
    "siema wariacie", "yoł", "elo elo", "siemson", "siemandero", "siemanderko",
    "witam serdecznie w moich skromnych progach", "dzień dobry, wieczór, w zależności od pory",
    "hej hop siup", "serwusik", "czołem", "czółko", "witajcie ludziska",
    "no witam o witam", "dzień dobry panie", "dzień dobry pani", "halo halo",
    "siema na czacie", "hej hej", "elo na fejsie", "siema to ty"
]

GREETINGS_RESPONSE = [
    "Cześć!", "Witaj!", "Witam!", "Dzień dobry!", "Hej!", "Siema!", "Elo!",
    "Siemka!", "Yo!", "Czołem!", "Serwusik!", "No hej!", "Siemano, miłego dnia!",
    "Witaj serdecznie!", "Cześć, co słychać?", "Hej, jak leci!", "Elo elo!",
    "Siema, miło Cię widzieć!"
]

URL_REGEX = r"(http[s]?://(?:[a-zA-Z]|[0-9]|[$-_@.&+]|[!*\\(\\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+)|(www\.(?:[a-zA-Z]|[0-9]|[$-_@.&+]|[!*\\(\\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+)|(discord\.gg/[\w]+)|([a-zA-Z0-9-]+\.(com|net|org|xyz|io|gg|ly|gl)(?:/[\w.,@?^=%&:/~+#-]*)*)"

WELCOME_CHANNEL_ID_HARDCODED = 1404179360659017949
FAREWELL_CHANNEL_ID_HARDCODED = 1404179483723960391

JOIN_TO_CREATE_CHANNEL_ID = 1404200994195112017
PRIVATE_VOICE_CHANNEL_CATEGORY_ID = 1404200839396200489
user_private_channels = {}

SUGGESTION_CHANNEL_ID = 1404200590011273288 # ZASTĄP TO RZECZYWISTYM ID KANAŁU 『📝』propozycje

# Cache zaproszeń do śledzenia zmian w `on_member_join`
invite_cache_by_guild = {}

# Globalna zmienna na konfiguracje serwerów
guild_configs = {} # Inicjalizacja tutaj, ładowana w on_ready

# --- Plik do przechowywania danych listy i ID wiadomości embed ---
# Zmieniono, aby lista była zarządzana w guild_configs, dla per-serwerowej funkcjonalności
# Globalny słownik list nie jest już potrzebny, bo dane są w guild_configs

# --- Funkcje pomocnicze do zarządzania konfiguracją JSON ---
def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

def save_config(config):
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=4)

# --- Funkcja pomocnicza do parsowania czasu trwania (np. "1h", "30m") ---
def parse_duration(duration_str: str) -> timedelta | None:
    duration_str = duration_str.strip().lower()
    
    amount = 0
    unit = ''
    
    for char in duration_str:
        if char.isdigit():
            amount = amount * 10 + int(char)
        else:
            unit += char
    
    if unit in ['s', 'sec', 'sekunda', 'sekundy', 'sekund']:
        return timedelta(seconds=amount)
    elif unit in ['m', 'min', 'minuta', 'minuty', 'minut']:
        return timedelta(minutes=amount)
    elif unit in ['h', 'godz', 'godzina', 'godziny', 'godzin']:
        return timedelta(hours=amount)
    elif unit in ['d', 'dzien', 'dni']:
        return timedelta(days=amount)
    else:
        return None

# --- Funkcja pomocnicza do formatowania timedelta ---
def format_timedelta(td: timedelta):
    days = td.days
    hours, remainder = divmod(td.seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    
    parts = []
    if days > 0:
        parts.append(f"{days} dni")
    if hours > 0:
        parts.append(f"{hours} godzin")
    if minutes > 0:
        parts.append(f"{minutes} minut")
    if seconds > 0 or not parts:
        parts.append(f"{seconds} sekund")
    
    return ", ".join(parts) if parts else "mniej niż sekunda"

# --- Funkcja do inicjalizacji bazy danych ---
def init_db():
    global conn
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    # Tabela dla śledzenia zaproszeń
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS invited_users (
            member_id INTEGER PRIMARY KEY,
            inviter_id INTEGER NOT NULL,
            guild_id INTEGER NOT NULL,
            joined_at TEXT NOT NULL,
            left_at TEXT NULL
        )
    ''')
    # Tabela dla aktywnych losowań
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS active_giveaways (
            message_id INTEGER PRIMARY KEY,
            channel_id INTEGER NOT NULL,
            guild_id INTEGER NOT NULL,
            end_time TEXT NOT NULL,
            winner_count INTEGER NOT NULL,
            prize TEXT NOT NULL
        )
    ''')
    # NOWA: Tabela dla aktywnych biletów
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS active_tickets (
            channel_id INTEGER PRIMARY KEY,
            guild_id INTEGER NOT NULL,
            opener_id INTEGER NOT NULL,
            opened_at TEXT NOT NULL,
            status TEXT NOT NULL,
            claimed_by INTEGER NULL,
            ticket_type TEXT NULL,
            panel_message_id INTEGER NULL -- Store the ID of the message with the buttons
        )
    ''')
    
    # ADD THIS PART TO ALTER THE TABLE IF THE COLUMN IS MISSING (from previous fix)
    try:
        cursor.execute("SELECT panel_message_id FROM active_tickets LIMIT 1")
    except sqlite3.OperationalError:
        print("Brak kolumny 'panel_message_id' w tabeli active_tickets. Dodaję kolumnę...")
        cursor.execute("ALTER TABLE active_tickets ADD COLUMN panel_message_id INTEGER NULL")
        conn.commit()
        print("Kolumna 'panel_message_id' dodana pomyślnie.")
    # END OF NEW PART

    conn.commit()
    print(f"Baza danych SQLite '{DB_NAME}' zainicjowana.")

# --- Funkcja do zakończenia losowania (WIZUALNIE ULEPSZONA) ---
async def end_giveaway(guild_id: int, channel_id: int, message_id: int, winner_count: int, prize: str):
    guild = bot.get_guild(guild_id)
    if not guild:
        print(f"[Giveaway End] Gildia {guild_id} nie znaleziona przy próbie zakończenia losowania {message_id}.")
        cursor = conn.cursor()
        cursor.execute("DELETE FROM active_giveaways WHERE message_id = ?", (message_id,))
        conn.commit()
        return

    channel = guild.get_channel(channel_id)
    if not channel:
        print(f"[Giveaway End] Kanał {channel_id} nie znaleziony w gildii {guild.name} przy próbie zakończenia losowania {message_id}.")
        cursor = conn.cursor()
        cursor.execute("DELETE FROM active_giveaways WHERE message_id = ?", (message_id,))
        conn.commit()
        return

    try:
        giveaway_message = await channel.fetch_message(message_id)
    except discord.NotFound:
        print(f"[Giveaway End] Wiadomość losowania {message_id} nie znaleziona w kanale {channel.name}. Prawdopodobnie usunięta ręcznie.")
        cursor = conn.cursor()
        cursor.execute("DELETE FROM active_giveaways WHERE message_id = ?", (message_id,))
        conn.commit()
        return
    except discord.Forbidden:
        print(f"[Giveaway End] Brak uprawnień do pobrania wiadomości losowania {message_id} w kanale {channel.name}.")
        return
    except Exception as e:
        print(f"[Giveaway End] Wystąpił błąd podczas pobierania wiadomości losowania {message_id}: {e}")
        return

    participants = set()
    for reaction in giveaway_message.reactions:
        if str(reaction.emoji) == '✅':
            async for user in reaction.users():
                if not user.bot:
                    participants.add(user)
    
    participants_list = list(participants)
    random.shuffle(participants_list)

    winners = []
    if len(participants_list) >= winner_count:
        winners = random.sample(participants_list, winner_count)
    else:
        winners = participants_list
    
    winners_mentions = [winner.mention for winner in winners]

    result_embed = discord.Embed(
        title=f"🎉 **ZAKOŃCZONO LOSOWANIE: {prize.upper()}** 🎉",
        color=discord.Color.red() if not winners else discord.Color.gold()
    )

    if winners:
        result_embed.description = f"🌟 Gratulacje dla naszych szczęśliwych zwycięzców! 🌟\n\n" \
                                   f"{' '.join(winners_mentions)}"
        result_embed.add_field(name="🎁 Wygrana Nagroda", value=f"**{prize}**", inline=False)
        result_embed.set_footer(text=f"Łączna liczba uczestników: {len(participants_list)} | Dołączono przez: ✅ Reakcję")
        
        if ANIMATED_GIVEAWAY_BANNER_URL and ANIMATED_GIVEAWAY_BANNER_URL != "https://i.imgur.com/example_giveaway_banner.gif":
            result_embed.set_image(url=ANIMATED_GIVEAWAY_BANNER_URL)
        elif guild.icon:
            result_embed.set_thumbnail(url=guild.icon.url)

        await channel.send(f"🏆 {', '.join(winners_mentions)} **GRATULUJEMY!** Wygrałeś/aś: **{prize}**!", allowed_mentions=discord.AllowedMentions.all())
    else:
        result_embed.description = "Nikt nie wziął udziału w losowaniu lub nie było wystarczającej liczby uczestników, aby wyłonić zwycięzców."
        result_embed.set_footer(text=f"Łączna liczba uczestników: {len(participants_list)}")
        await channel.send("Losowanie zakończone, ale nie było zwycięzców. Może następnym razem!")

    await channel.send(embed=result_embed)

    cursor = conn.cursor()
    cursor.execute("DELETE FROM active_giveaways WHERE message_id = ?", (message_id,))
    conn.commit()
    print(f"[Giveaway End] Losowanie {message_id} zakończone i usunięte z bazy danych.")

# --- Funkcja do ładowania aktywnych losowań z bazy danych przy starcie bota ---
async def load_active_giveaways():
    cursor = conn.cursor()
    cursor.execute("SELECT message_id, channel_id, guild_id, end_time, winner_count, prize FROM active_giveaways")
    giveaways = cursor.fetchall()
    
    for gw_id, ch_id, g_id, end_time_str, winner_count, prize in giveaways:
        end_time = datetime.fromisoformat(end_time_str)
        
        if end_time < datetime.now(timezone.utc):
            print(f"[Giveaway Load] Zakończono zaległe losowanie: {gw_id} w kanale {ch_id} (natychmiast).")
            bot.loop.create_task(end_giveaway(g_id, ch_id, gw_id, winner_count, prize))
        else:
            remaining_time = end_time - datetime.now(timezone.utc)
            print(f"[Giveaway Load] Wznowiono losowanie {gw_id} w kanale {ch_id}. Pozostało: {format_timedelta(remaining_time)}")
            async def schedule_end():
                await asyncio.sleep(remaining_time.total_seconds())
                await end_giveaway(g_id, ch_id, gw_id, winner_count, prize)
            bot.loop.create_task(schedule_end())

# --- NOWE: Views dla systemu biletowego ---

class TicketPanelButtonsView(discord.ui.View):
    def __init__(self, bot_instance, guild_id):
        super().__init__(timeout=None) # Timeout=None makes the view persistent
        self.bot = bot_instance
        self.guild_id = guild_id # Store guild_id if needed in callback

    @discord.ui.button(label="Otwórz Ticket", custom_id="open_ticket_global", style=discord.ButtonStyle.blurple, emoji="📩")
    async def open_ticket_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild_config = guild_configs.get(str(interaction.guild.id), {})
        ticket_category_id = guild_config.get('ticket_category_id')
        support_role_ids = guild_config.get('support_role_ids', [])
        ticket_log_channel_id = guild_config.get('ticket_log_channel_id')
        
        if not ticket_category_id or not support_role_ids or not ticket_log_channel_id:
            await interaction.response.send_message("System biletowy nie jest poprawnie skonfigurowany. Skontaktuj się z administratorem.", ephemeral=True)
            return

        ticket_category = interaction.guild.get_channel(ticket_category_id)
        if not ticket_category or not isinstance(ticket_category, discord.CategoryChannel):
            await interaction.response.send_message("Kategoria biletów nie została znaleziona lub jest nieprawidłowa. Skontaktuj się z administratorem.", ephemeral=True)
            return

        cursor = conn.cursor()
        cursor.execute("SELECT channel_id FROM active_tickets WHERE opener_id = ? AND guild_id = ? AND status = 'open'", (interaction.user.id, interaction.guild.id))
        existing_ticket = cursor.fetchone()

        if existing_ticket:
            existing_channel = interaction.guild.get_channel(existing_ticket[0])
            if existing_channel:
                await interaction.response.send_message(f"Masz już otwarty ticket w kanale {existing_channel.mention}. Proszę zamknąć poprzedni ticket lub poczekać na odpowiedź.", ephemeral=True)
                return
            else: # If channel exists in DB but not on Discord, clean up DB
                cursor.execute("DELETE FROM active_tickets WHERE channel_id = ?", (existing_ticket[0],))
                conn.commit()

        # Get current ticket counter
        ticket_counter = guild_config.get('ticket_counter', 0)
        new_ticket_number = ticket_counter + 1
        guild_config['ticket_counter'] = new_ticket_number
        save_config(guild_configs)

        ticket_name = f"ticket-{interaction.user.name.lower().replace(' ', '-')}-{new_ticket_number}"
        
        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, attach_files=True, embed_links=True)
        }

        for role_id in support_role_ids:
            role = interaction.guild.get_role(role_id)
            if role:
                overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)
        
        # Add bot's own permissions
        bot_member = interaction.guild.me
        overwrites[bot_member] = discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True, read_message_history=True)

        try:
            ticket_channel = await interaction.guild.create_text_channel(
                ticket_name,
                category=ticket_category,
                overwrites=overwrites,
                reason=f"Ticket otwarty przez {interaction.user.display_name}"
            )

            ticket_welcome_embed = discord.Embed(
                title=f"📩 Witaj w Twoim Ticketcie, {interaction.user.display_name}!",
                description=f"Dziękujemy za skontaktowanie się z nami. Proszę opisz swój problem, a nasz zespół wsparciu wkrótce się z Tobą skontaktuje.\n\n"
                            f"Aby zamknąć ticket, kliknij przycisk `Zamknij Ticket`.",
                color=discord.Color.blue()
            )
            ticket_welcome_embed.add_field(name="Numer Ticketu", value=f"#{new_ticket_number}", inline=True)
            ticket_welcome_embed.set_footer(text=f"Ticket otwarty: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")

            ticket_management_view = TicketManagementView(self.bot)
            # Store the message ID where the view is sent
            ticket_message = await ticket_channel.send(interaction.user.mention, embed=ticket_welcome_embed, view=ticket_management_view)
            
            # Store ticket in database with the panel_message_id
            cursor.execute(
                "INSERT INTO active_tickets (channel_id, guild_id, opener_id, opened_at, status, ticket_type, panel_message_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (ticket_channel.id, interaction.guild.id, interaction.user.id, datetime.now(timezone.utc).isoformat(), 'open', 'general', ticket_message.id)
            )
            conn.commit()

            await interaction.response.send_message(f"Twój ticket został otwarty w kanale {ticket_channel.mention}!", ephemeral=True)
            print(f"[Ticket System] Użytkownik {interaction.user.display_name} otworzył ticket {ticket_channel.name}.")

        except discord.Forbidden:
            await interaction.response.send_message("Bot nie ma uprawnień do tworzenia kanałów lub ustawiania uprawnień. Skontaktuj się z administratorem.", ephemeral=True)
            print(f"[Ticket System Error] Brak uprawnień do tworzenia kanału w gildii {interaction.guild.name}.")
        except Exception as e:
            await interaction.response.send_message(f"Wystąpił błąd podczas otwierania ticketu: {e}", ephemeral=True)
            print(f"[Ticket System Error] Błąd podczas otwierania ticketu przez {interaction.user.display_name}: {e}")

class TicketManagementView(discord.ui.View):
    def __init__(self, bot_instance):
        super().__init__(timeout=None)
        self.bot = bot_instance

    @discord.ui.button(label="Zamknij Ticket", custom_id="close_ticket", style=discord.ButtonStyle.red, emoji="🔒")
    async def close_ticket_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        cursor = conn.cursor()
        cursor.execute("SELECT opener_id, guild_id, panel_message_id FROM active_tickets WHERE channel_id = ? AND status = 'open'", (interaction.channel.id,))
        ticket_info = cursor.fetchone()

        if not ticket_info:
            await interaction.response.send_message("Ten kanał nie jest aktywnym ticketem.", ephemeral=True)
            return

        opener_id, guild_id, panel_message_id = ticket_info
        guild_config = guild_configs.get(str(guild_id), {})
        support_role_ids = guild_config.get('support_role_ids', [])
        log_channel_id = guild_config.get('ticket_log_channel_id')

        is_staff = any(role.id in support_role_ids for role in interaction.user.roles)
        is_opener = interaction.user.id == opener_id

        if not is_staff and not is_opener:
            await interaction.response.send_message("Tylko otwierający ticket lub personel wsparcia może zamknąć ten ticket.", ephemeral=True)
            return
        
        await interaction.response.defer(ephemeral=True) # Defer the interaction

        try:
            transcript_content = await chat_exporter.export(
                interaction.channel,
                limit=None,
                bot=self.bot
            )
            
            if transcript_content:
                # Use io.BytesIO to create an in-memory binary file
                transcript_file = discord.File(
                    io.BytesIO(transcript_content.encode('utf-8')), # Encode the string to bytes
                    filename=f"ticket-{interaction.channel.name}-transcript.html"
                )
                
                log_channel = interaction.guild.get_channel(log_channel_id)
                if log_channel and isinstance(log_channel, discord.TextChannel):
                    log_embed = discord.Embed(
                        title=f"Ticket Zamknięty: {interaction.channel.name}",
                        description=f"Ticket otwarty przez: <@{opener_id}>\n"
                                    f"Zamknięty przez: {interaction.user.mention}\n"
                                    f"Czas zamknięcia: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
                        color=discord.Color.red()
                    )
                    log_embed.set_footer(text=f"ID kanału: {interaction.channel.id} | ID otwierającego: {opener_id}")
                    await log_channel.send(embed=log_embed, file=transcript_file)
                    print(f"[Ticket System] Przesłano transkrypt ticketu {interaction.channel.name} do kanału logów.")
                else:
                    print(f"[Ticket System Warning] Nie znaleziono kanału logów ticketów lub jest nieprawidłowy (ID: {log_channel_id}). Transkrypt nie został przesłany.")
            else:
                print(f"[Ticket System Warning] Nie udało się wygenerować transkryptu dla ticketu {interaction.channel.name}.")
                await interaction.followup.send("Nie udało się wygenerować transkryptu dla tego ticketu.", ephemeral=True)


            await interaction.channel.delete(reason=f"Ticket zamknięty przez {interaction.user.display_name}")
            cursor.execute("DELETE FROM active_tickets WHERE channel_id = ?", (interaction.channel.id,))
            conn.commit()
            print(f"[Ticket System] Ticket {interaction.channel.name} został zamknięty i usunięty z bazy danych.")

        except discord.Forbidden:
            await interaction.followup.send("Bot nie ma uprawnień do usuwania kanałów lub wysyłania plików. Skontaktuj się z administratorem.", ephemeral=True)
            print(f"[Ticket System Error] Brak uprawnień do usunięcia kanału {interaction.channel.name}.")
        except Exception as e:
            # THIS IS THE PART THAT WAS CAUSING THE SECOND ERROR
            # You should not include the full exception object in the message directly,
            # as it can exceed Discord's character limit.
            # Instead, just provide a generic error message or a truncated version of 'e'.
            error_message = f"Wystąpił błąd podczas zamykania ticketu: {e}"
            if len(error_message) > 2000:
                error_message = error_message[:1990] + "..." # Truncate if too long
            await interaction.followup.send(error_message, ephemeral=True)
            print(f"[Ticket System Error] Błąd podczas zamykania ticketu {interaction.channel.name}: {e}")

    @discord.ui.button(label="Odbierz Ticket", custom_id="claim_ticket", style=discord.ButtonStyle.green, emoji="🙋")
    async def claim_ticket_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        cursor = conn.cursor()
        cursor.execute("SELECT opener_id, claimed_by FROM active_tickets WHERE channel_id = ? AND status = 'open'", (interaction.channel.id,))
        ticket_info = cursor.fetchone()

        if not ticket_info:
            await interaction.response.send_message("Ten kanał nie jest aktywnym ticketem.", ephemeral=True)
            return
        
        opener_id, current_claimed_by = ticket_info
        
        guild_config = guild_configs.get(str(interaction.guild.id), {})
        support_role_ids = guild_config.get('support_role_ids', [])
        is_staff = any(role.id in support_role_ids for role in interaction.user.roles)

        if not is_staff:
            await interaction.response.send_message("Tylko personel wsparcia może odebrać ten ticket.", ephemeral=True)
            return
        
        if current_claimed_by:
            await interaction.response.send_message(f"Ten ticket został już odebrany przez <@{current_claimed_by}>.", ephemeral=True)
            return

        try:
            cursor.execute("UPDATE active_tickets SET claimed_by = ? WHERE channel_id = ?", (interaction.user.id, interaction.channel.id))
            conn.commit()
            
            await interaction.response.send_message(f"Ticket został odebrany przez {interaction.user.mention}.")
            await interaction.channel.edit(topic=f"Ticket # {interaction.channel.name.split('-')[-1]} | Odebrany przez: {interaction.user.display_name}")
            print(f"[Ticket System] Ticket {interaction.channel.name} odebrany przez {interaction.user.display_name}.")
        except Exception as e:
            await interaction.response.send_message(f"Wystąpił błąd podczas odbierania ticketu: {e}", ephemeral=True)
            print(f"[Ticket System Error] Błąd podczas odbierania ticketu {interaction.channel.name} przez {interaction.user.display_name}: {e}")


# --- Event: Bot gotowy (ZMODYFIKOWANY, aby ładować giveawaya i startować autobump) ---
@bot.event
async def on_ready():
    print(f'Zalogowano jako: {bot.user.name} ({bot.user.id})')
    print('------')
    global guild_configs
    guild_configs = load_config()
    global current_session_start_time
    current_session_start_time = datetime.now()
    
    init_db() # Inicjuj bazę danych SQLite
    await load_active_giveaways() # Wczytaj i zaplanuj aktywne losowania z bazy

    # NOWE: Load persistent TicketPanelButtonsView
    # Rejestrujemy klasę widoku, która zawiera buttony z unikalnymi custom_id
    # Discord.py automatycznie znajdzie odpowiednią instancję widoku (jeśli button.custom_id pasuje do @button.custom_id)
    bot.add_view(TicketPanelButtonsView(bot, 0)) # guild_id nie ma znaczenia dla custom_id w dekoratorze
    print(f"[Ticket System] Re-registered persistent TicketPanelButtonsView.")

    # NOWE: Load persistent TicketManagementView for active tickets
    # Iterate through active tickets and re-add the view for each message
    cursor = conn.cursor()
    cursor.execute("SELECT channel_id, panel_message_id FROM active_tickets WHERE status = 'open'")
    open_tickets_data = cursor.fetchall()

    for (ticket_channel_id, panel_message_id) in open_tickets_data:
        try:
            # Fetch the channel and the message
            channel = bot.get_channel(ticket_channel_id)
            if not channel:
                print(f"[Ticket System Warning] Ticket channel {ticket_channel_id} not found on Discord. Skipping view re-registration.")
                continue
            
            # Skip if panel_message_id is None, meaning it's an old ticket without this feature
            if panel_message_id is None:
                print(f"[Ticket System Warning] Skipping re-registration for ticket channel {ticket_channel_id} (no panel_message_id).")
                continue

            message = await channel.fetch_message(panel_message_id)
            
            # Re-add the view to the specific message. This is crucial for persistence.
            # You pass the *same* instance of the view class that was used to create the message.
            # discord.py will automatically match the custom_ids.
            bot.add_view(TicketManagementView(bot), message=message) # Pass the message object!
            print(f"[Ticket System] Re-registered TicketManagementView for ticket channel ID: {ticket_channel_id}, message ID: {panel_message_id}")
        except discord.NotFound:
            print(f"[Ticket System Warning] Ticket message {panel_message_id} not found in channel {ticket_channel_id}. Removing from DB.")
            cursor.execute("DELETE FROM active_tickets WHERE channel_id = ?", (ticket_channel_id,))
            conn.commit()
        except Exception as e:
            print(f"[Ticket System Error] Failed to re-register TicketManagementView for channel {ticket_channel_id}, message {panel_message_id}: {e}")

    # Initialize shared list data for the guild
    for guild in bot.guilds:
        guild_id_str = str(guild.id)
        if guild_id_str not in guild_configs:
            guild_configs[guild_id_str] = {}
        if 'shared_list' not in guild_configs[guild_id_str]:
            guild_configs[guild_id_str]['shared_list'] = {"items": [], "message_id": None, "channel_id": None}
            save_config(guild_configs) # Save initial structure

        # Attempt to update/send the list embed for each guild
        # Only do this if a LIST_CHANNEL_ID is set in guild_configs
        if guild_configs[guild_id_str]['shared_list'].get('channel_id'):
            await update_list_embed(guild_id_str)

    print('------')

# --- Event: Nowy członek dołącza do serwera (ZMODYFIKOWANY) ---
@bot.event
async def on_member_join(member):
    # 1. Logika nadawania roli (bez zmian)
    guild_id = str(member.guild.id)
    if guild_id in guild_configs and 'default_role_id' in guild_configs[guild_id]:
        role_id = guild_configs[guild_id]['default_role_id']
        role = member.guild.get_role(role_id)
        if role:
            try:
                await member.add_roles(role)
                print(f'[Member Join] Nadano rolę "{role.name}" użytkownikowi {member.display_name} na serwerze {member.guild.name}.')
            except discord.Forbidden:
                print(f'[Member Join] Brak uprawnień do nadania roli "{role.name}" użytkownikowi {member.display_name}. Sprawdź uprawnienia bota.')
            except Exception as e:
                print(f'[Member Join] Wystąpił błąd podczas nadawania roli użytkownikowi {member.display_name}: {e}')
        else:
            print(f'[Member Join] Skonfigurowana rola o ID {role_id} nie została znaleziona na serwerze {member.guild.name}.')
    else:
        print(f'[Member Join] Brak skonfigurowanej domyślnej roli dla serwera {member.guild.name}.')

    # 2. Logika śledzenia zaproszeń z bazą danych (Ulepszona)
    inviter = None
    if member.guild.id in invite_cache_by_guild:
        old_invites = invite_cache_by_guild[member.guild.id]
        
        try:
            new_invites = await member.guild.invites()
            current_invites_map = {invite.code: invite.uses for invite in new_invites}

            for invite in new_invites:
                if invite.code in old_invites and invite.uses > old_invites[invite.code]:
                    inviter = invite.inviter
                    break
            
            invite_cache_by_guild[member.guild.id] = current_invites_map

        except discord.Forbidden:
            print(f"[Member Join] Brak uprawnień do pobrania zaproszeń podczas dołączania użytkownika {member.display_name}.")
        except Exception as e:
            print(f"[Member Join] Błąd podczas śledzenia zaproszeń dla {member.display_name}: {e}")
    
    if inviter:
        print(f"[Member Join] Użytkownik {member.display_name} dołączył przez zaproszenie od {inviter.display_name}.")
        try:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO invited_users (member_id, inviter_id, guild_id, joined_at, left_at) VALUES (?, ?, ?, ?, NULL)",
                (member.id, inviter.id, member.guild.id, datetime.now(timezone.utc).isoformat())
            )
            conn.commit()
            print(f"[Member Join] Zapisano dołączenie {member.display_name} (zaproszony przez {inviter.display_name}) do bazy danych.")
        except sqlite3.IntegrityError:
            print(f"[Member Join] Użytkownik {member.display_name} już istnieje w bazie danych zaproszeń. Prawdopodobnie błąd synchronizacji.")
        except Exception as e:
            print(f"[Member Join] Błąd podczas zapisywania danych o zaproszeniu do bazy dla {member.display_name}: {e}")
    else:
        print(f"[Member Join] Użytkownik {member.display_name} dołączył, ale nie udało się zidentyfikować zapraszającego lub użył nieśledzonego linku.")

    # 3. Logika wysyłania prywatnej wiadomości powitalnej (bez zmian)
    try:
        dm_channel = await member.create_dm()
        welcome_embed = discord.Embed(
            title=f"Witaj na serwerze {member.guild.name}! 👋",
            description="Witamy serdecznie na naszym serwerze! Mamy nadzieję, że spodoba Ci się tutaj. Pamiętaj, aby zapoznać się z zasadami serwera. Jeśli masz pytania, skontaktuj się z administracją. Życzymy miłej zabawy!",
            color=discord.Color.green()
        )
        welcome_embed.add_field(name="Właściciel Serwera", value=member.guild.owner.display_name, inline=False)
        welcome_embed.set_thumbnail(url=member.guild.icon.url if member.guild.icon else discord.Embed.Empty)
        welcome_embed.set_footer(text=f"Dołączyłeś do {member.guild.name}")
        await dm_channel.send(embed=welcome_embed)
        print(f"[Member Join] Wysłano prywatną wiadomość powitalną do {member.display_name}.")
    except discord.Forbidden:
        print(f"[Member Join] Nie można wysłać prywatnej wiadomości do {member.display_name}. Użytkownik prawdopodobnie zablokował DM-y od botów.")
    except Exception as e:
        print(f"[Member Join] Wystąpił błąd podczas wysyłania prywatnej wiadomości do {member.display_name}: {e}")

    # 4. Logika wysyłania wiadomości powitalnej na kanał "przyloty" (ZMODYFIKOWANE)
    welcome_channel = member.guild.get_channel(WELCOME_CHANNEL_ID_HARDCODED)
    if welcome_channel and isinstance(welcome_channel, discord.TextChannel):
        try:
            # Wiadomość powitalna na kanale publicznym
            public_welcome_embed = discord.Embed(
                title=f"🎉 Witamy na {member.guild.name}! 🎉",
                description=f"Cześć {member.mention}! Witaj na naszym serwerze. Mamy nadzieję, że miło spędzisz z nami czas. ✨",
                color=discord.Color.blue()
            )
            public_welcome_embed.set_thumbnail(url=member.avatar.url if member.avatar else discord.Embed.Empty)
            public_welcome_embed.set_footer(text=f"Mamy już {len(member.guild.members)} członków!")
            await welcome_channel.send(embed=public_welcome_embed)
            print(f"[Member Join] Wysłano powitanie dla {member.display_name} do kanału {welcome_channel.name}.")
        except discord.Forbidden:
            print(f"[Member Join] Brak uprawnień do wysłania wiadomości powitalnej w kanale {welcome_channel.name} ({welcome_channel.id}).")
        except Exception as e:
            print(f"[Member Join] Wystąpił błąd podczas wysyłania publicznej wiadomości powitalnej do {member.display_name}: {e}")
    else:
        print(f"[Member Join] Skonfigurowany kanał powitań o ID {WELCOME_CHANNEL_ID_HARDCODED} nie jest kanałem tekstowym lub nie istnieje.")


# --- Event: Użytkownik opuszcza serwer (ZMODYFIKOWANY) ---
@bot.event
async def on_member_remove(member):
    print(f"[Member Remove] Użytkownik {member.display_name} ({member.id}) opuścił serwer {member.guild.name}.")
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE invited_users SET left_at = ? WHERE member_id = ? AND guild_id = ? AND left_at IS NULL",
            (datetime.now(timezone.utc).isoformat(), member.id, member.guild.id)
        )
        conn.commit()
        if cursor.rowcount > 0:
            print(f"[Member Remove] Zaktualizowano status opuszczenia dla użytkownika {member.display_name} w bazie danych.")
        else:
            print(f"[Member Remove] Nie znaleziono rekordu do zaktualizowania dla użytkownika {member.display_name}.")
    except Exception as e:
        print(f"[Member Remove] Błąd podczas aktualizacji statusu opuszczenia w bazie danych dla {member.display_name}: {e}")

    # Logika wysyłania wiadomości pożegnalnej na kanał "wyloty" (ZMODYFIKOWANE)
    farewell_channel = member.guild.get_channel(FAREWELL_CHANNEL_ID_HARDCODED)
    if farewell_channel and isinstance(farewell_channel, discord.TextChannel):
        try:
            # Wiadomość pożegnalna na kanale publicznym
            farewell_embed = discord.Embed(
                title=f"👋 Do Zobaczenia!",
                description=f"**{member.display_name}** ({member.name}#{member.discriminator}) opuścił serwer. Będziemy tęsknić!",
                color=discord.Color.dark_red()
            )
            farewell_embed.set_thumbnail(url=member.avatar.url if member.avatar else discord.Embed.Empty)
            farewell_embed.set_footer(text=f"Pozostało nam {len(member.guild.members)} członków.")
            await farewell_channel.send(embed=farewell_embed)
            print(f"[Member Remove] Wysłano pożegnanie dla {member.display_name} do kanału {farewell_channel.name}.")
        except discord.Forbidden:
            print(f"[Member Remove] Brak uprawnień do wysłania wiadomości pożegnalnej w kanale {farewell_channel.name} ({farewell_channel.id}).")
        except Exception as e:
            print(f"[Member Remove] Wystąpił błąd podczas wysyłania publicznej wiadomości pożegnalnej do {member.display_name}: {e}")
    else:
        print(f"[Member Remove] Skonfigurowany kanał pożegnań o ID {FAREWELL_CHANNEL_ID_HARDCODED} nie jest kanałem tekstowym lub nie istnieje.")


# --- Logika dynamicznych kanałów głosowych (NOWE) ---
@bot.event
async def on_voice_state_update(member, before, after):
    # Sprawdź, czy użytkownik dołączył do kanału "join-to-create"
    if after.channel and after.channel.id == JOIN_TO_CREATE_CHANNEL_ID:
        # Sprawdź, czy użytkownik już ma swój prywatny kanał
        if member.id in user_private_channels:
            existing_private_channel_id = user_private_channels[member.id]
            existing_private_channel = member.guild.get_channel(existing_private_channel_id)
            if existing_private_channel and existing_private_channel != after.channel:
                try:
                    await member.move_to(existing_private_channel)
                    print(f"[Dynamic Channel] Przeniesiono {member.display_name} do istniejącego kanału prywatnego: {existing_private_channel.name}.")
                    return
                except discord.Forbidden:
                    print(f"[Dynamic Channel Error] Brak uprawnień do przeniesienia {member.display_name} do kanału {existing_private_channel.name}.")
                except Exception as e:
                    print(f"[Dynamic Channel Error] Wystąpił błąd podczas przenoszenia {member.display_name}: {e}")
                    return
        
        # Jeśli nie ma, utwórz nowy kanał prywatny
        category = member.guild.get_channel(PRIVATE_VOICE_CHANNEL_CATEGORY_ID)
        if not category or not isinstance(category, discord.CategoryChannel):
            print(f"[Dynamic Channel Error] Nie znaleziono kategorii o ID {PRIVATE_VOICE_CHANNEL_CATEGORY_ID} lub nie jest to kategoria.")
            # Jeśli kategoria nie istnieje lub jest niepoprawna, spróbuj stworzyć kanał bez kategorii
            category = None

        overwrites = {
            member.guild.default_role: discord.PermissionOverwrite(connect=True), # ZMIANA: @everyone MOŻE się po połączyć
            member: discord.PermissionOverwrite(connect=True, manage_channels=True, view_channel=True) # Właściciel może się po połączyć i zarządzać
        }

        try:
            new_channel_name = f"{member.display_name}" # Nazwa kanału to tylko nick użytkownika
            new_channel = await member.guild.create_voice_channel(
                new_channel_name,
                category=category,
                overwrites=overwrites
            )
            user_private_channels[member.id] = new_channel.id
            print(f"[Dynamic Channel] Utworzono kanał głosowy: {new_channel.name} dla {member.display_name}.")

            await member.move_to(new_channel)
            print(f"[Dynamic Channel] Przeniesiono {member.display_name} do nowo utworzonego kanału: {new_channel.name}.")

            # NOWY KOD: Wysyłanie instrukcji do użytkownika poprzez DM
            try:
                dm_channel = await member.create_dm()
                welcome_private_channel_embed = discord.Embed(
                    title="🎉 Twój Prywatny Kanał Głosowy Został Utworzony! 🎉",
                    description=f"Witaj w Twoim nowym prywatnym kanale głosowym: **{new_channel.name}**!\n\n"
                                f"**Stan Kanału:** Kanał jest domyślnie **odblokowany** (`@everyone` może dołączyć).\n"
                                f"Jeśli chcesz zablokować kanał, aby tylko wybrane osoby mogły dołączyć, użyj komendy `!lock` na **dowolnym kanale tekstowym serwera**, będąc na tym kanale głosowym.\n\n"
                                f"**Dostępne Komendy do Zarządzania Kanałem (użyj na kanale tekstowym, będąc w tym kanale):**\n"
                                f"• `!unlock` - Odblokowuje kanał, jeśli wcześniej został zablokowany.\n"
                                f"• `!lock` - Blokuje kanał, uniemożliwiając innym dołączenie.\n"
                                f"• `!mute @użytkownik` - Wycisza wybranego użytkownika na Twoim kanale głosowym.\n"
                                f"• `!unmute @użytkownik` - Przywraca głos wybranemu użytkownikowi.\n"
                                f"• `!kick @użytkownik` - Wyrzuca wybranego użytkownika z Twojego kanału głosowego.\n\n"
                                f"Ciesz się swoim prywatnym miejscem!",
                    color=discord.Color.blue()
                )
                welcome_private_channel_embed.set_footer(text="Pamiętaj, aby używać komend na kanałach tekstowych serwera.")
                await dm_channel.send(embed=welcome_private_channel_embed)
                print(f"[Dynamic Channel] Wysłano instrukcje do {member.display_name} via DM.")
            except discord.Forbidden:
                print(f"[Dynamic Channel Error] Nie można wysłać DM z instrukcjami do {member.display_name}. Użytkownik prawdopodobnie zablokował DM-y od botów.")
            except Exception as e:
                print(f"[Dynamic Channel Error] Wystąpił błąd podczas wysyłania DM z instrukcjami: {e}")

        except discord.Forbidden:
            print(f"[Dynamic Channel Error] Brak uprawnień do tworzenia kanałów głosowych lub przenoszenia członków.")
            await member.send("Nie mogę stworzyć dla Ciebie prywatnego kanału głosowego ani Cię przenieść. Upewnij się, że bot ma odpowiednie uprawnienia na serwerze.")
        except Exception as e:
            print(f"[Dynamic Channel Error] Wystąpił błąd podczas tworzenia/przenoszenia kanału dla {member.display_name}: {e}")
            await member.send(f"Wystąpił błąd podczas tworzenia prywatnego kanału głosowego: {e}")

    # Sprawdź, czy użytkownik opuścił kanał, którego jest właścicielem
    if before.channel and before.channel.id in user_private_channels.values():
        if before.channel.id == user_private_channels.get(member.id): # Sprawdź, czy to kanał należący do tego użytkownika
            # Użytkownik opuścił swój własny kanał prywatny
            # Sprawdź, czy kanał jest teraz pusty
            await asyncio.sleep(1) # Poczekaj chwilę, aby upewnić się, że stan głosu się zaktualizował
            if not before.channel.members: # Jeśli kanał jest pusty
                try:
                    del user_private_channels[member.id] # Usuń z mapowania
                    await before.channel.delete()
                    print(f"[Dynamic Channel] Usunięto pusty kanał głosowy: {before.channel.name}.")
                except discord.Forbidden:
                    print(f"[Dynamic Channel Error] Brak uprawnień do usunięcia kanału głosowego: {before.channel.name}.")
                except Exception as e:
                    print(f"[Dynamic Channel Error] Wystąpił błąd podczas usuwania kanału: {e}")
    
    # Dodatkowa logika: usuwanie kanału, jeśli jakikolwiek użytkownik opuścił kanał i stał się on pusty
    # Dotyczy to wszystkich kanałów stworzonych przez bota, nie tylko tych, których użytkownik jest "właścicielem"
    if before.channel and before.channel.id in user_private_channels.values():
        # Sprawdź, czy kanał, który opuścił użytkownik, jest teraz pusty
        await asyncio.sleep(1) # Daj Discordowi czas na aktualizację stanu członków
        if not before.channel.members:
            for owner_id, channel_id in list(user_private_channels.items()):
                if channel_id == before.channel.id:
                    try:
                        del user_private_channels[owner_id]
                        await before.channel.delete()
                        print(f"[Dynamic Channel] Usunięto pusty kanał głosowy: {before.channel.name}.")
                        break # Przerwij po usunięciu
                    except discord.Forbidden:
                        print(f"[Dynamic Channel Error] Brak uprawnień do usunięcia kanału głosowego: {before.channel.name}.")
                    except Exception as e:
                        print(f"[Dynamic Channel Error] Wystąpił błąd podczas usuwania kanału: {e}")


# --- Komenda: !rola ---
@bot.command(name='rola', description="Ustawia domyślną rolę dla nowych członków serwera. Wymaga uprawnień 'Zarządzanie rolami'.")
@commands.has_permissions(manage_roles=True)
async def set_default_role(ctx):
    await ctx.send("Podaj **ID roli**, którą chcesz ustawić jako domyślną dla nowych członków serwera. Masz 60 sekund. (Aby uzyskać ID roli, włącz Tryb Deweloperski w Ustawieniach Discorda, kliknij prawym przyciskiem myszy na rolę i wybierz 'Kopiuj ID').")
    def check(m): return m.author == ctx.author and m.channel == ctx.channel
    try:
        msg = await bot.wait_for('message', check=check, timeout=60.0)
        role_id_str = msg.content.strip()
        try:
            role_id = int(role_id_str)
        except ValueError:
            await ctx.send("Wprowadzona wartość nie jest prawidłowym ID roli (musi być liczbą). Spróbuj ponownie.", ephemeral=True); return
        guild = ctx.guild
        role = guild.get_role(role_id)
        if role:
            global guild_configs
            if str(guild.id) not in guild_configs: guild_configs[str(guild.id)] = {}
            guild_configs[str(guild.id)]['default_role_id'] = role.id
            save_config(guild_configs)
            await ctx.send(f"Pomyślnie ustawiono domyślną rolę dla nowych członków na: **{role.name}**.", ephemeral=True)
        else: await ctx.send(f"Nie znaleziono roli o ID: `{role_id_str}` na tym serwerze. Upewnij się, że ID jest poprawne.", ephemeral=True)
    except asyncio.TimeoutError: await ctx.send("Czas na odpowiedź minął. Komenda została anulowana.", ephemeral=True)
    except Exception as e: await ctx.send(f"Wystąpił nieoczekiwany błąd: {e}", ephemeral=True)
@set_default_role.error
async def set_default_role_error(ctx, error):
    if isinstance(error, commands.MissingPermissions): await ctx.send("Nie masz wymaganych uprawnień (`Zarządzanie rolami`), aby użyć tej komendy.", ephemeral=True)
    else: await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)

# --- Komenda: !ustawkanal (UWAGA: TA KOMENDA BĘDZIE MIAŁA OGRANICZONE DZIAŁANIE) ---
@bot.command(name='ustawkanal', aliases=['setchannel'], description="Ustawia kanał dla powitań/pożegnań.")
@commands.has_permissions(manage_guild=True) # Tylko administratorzy serwera mogą ustawiać kanały
async def set_channel(ctx, channel_type: str, channel_param: str):
    await ctx.send("Uwaga: Kanały powitań i pożegnań są obecnie hardcode'owane w kodzie bota. Ta komenda nie ma wpływu na ich działanie.", ephemeral=True)
    channel_type = channel_type.lower()
    guild_id = str(ctx.guild.id)

    if channel_type not in ['powitania', 'pożegnania', 'wyloty', 'welcome', 'farewell']:
        await ctx.send("Niepoprawny typ kanału. Użyj `powitania` (lub `welcome`) albo `pożegnania` (lub `farewell`/`wyloty`).", ephemeral=True)
        return
    
    config_key = ''
    if channel_type in ['powitania', 'welcome']:
        config_key = 'welcome_channel_id'
    elif channel_type in ['pożegnania', 'wyloty', 'farewell']:
        config_key = 'farewell_channel_id'
    
    if channel_param.lower() == 'reset':
        if guild_id in guild_configs and config_key in guild_configs[guild_id]:
            del guild_configs[guild_id][config_key]
            save_config(guild_configs)
            await ctx.send(f"Pomyślnie zresetowano kanał dla **{channel_type}** w konfiguracji (ale pamiętaj, że dla powitań/pożegnań używane są wartości hardcode'owane).", ephemeral=True)
        else:
            await ctx.send(f"Kanał dla **{channel_type}** nie był wcześniej ustawiony w konfiguracji.", ephemeral=True)
        return

    target_channel = None
    try:
        if channel_param.startswith('<#') and channel_param.endswith('>'):
            channel_id = int(channel_param[2:-1])
            target_channel = ctx.guild.get_channel(channel_id)
        else:
            channel_id = int(channel_param)
            target_channel = ctx.guild.get_channel(channel_id)

        if not target_channel or not isinstance(target_channel, discord.TextChannel):
            await ctx.send("Niepoprawny kanał. Upewnij się, że podałeś poprawną wzmiankę kanału (np. `#ogłoszenia`) lub jego ID, i że jest to kanał tekstowy.", ephemeral=True)
            return

        if guild_id not in guild_configs:
            guild_configs[guild_id] = {}
        
        guild_configs[guild_id][config_key] = target_channel.id
        save_config(guild_configs)
        await ctx.send(f"Pomyślnie ustawiono kanał **{channel_type}** na {target_channel.mention} w konfiguracji (ale pamiętaj, że dla powitań/pożegnań używane są wartości hardcode'owane).")

    except ValueError:
        await ctx.send("Niepoprawny format ID kanału. Upewnij się, że podałeś liczbę lub wzmiankę kanału.", ephemeral=True)
    except Exception as e:
        await ctx.send(f"Wystąpił błąd podczas ustawiania kanału: {e}", ephemeral=True)
        print(f"Błąd w ustaw_kanału: {e}")

@set_channel.error
async def set_channel_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Nie masz wymaganych uprawnień (`Zarządzaj serwerem`), aby ustawić kanały powitalne/pożegnalne.", ephemeral=True)
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("Brakuje argumentów. Użycie: `!ustawkanal <powitania/pożegnania> <#kanał/ID_kanału/reset>`", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)


# --- KOMENDA: !bot --- (bez zmian)
@bot.command(name='bot', description="Wyświetla informacje o bocie.")
async def bot_info(ctx):
    creator = BOT_OWNER; creation_date_formatted = bot.user.created_at.strftime("%Y-%m-%d %H:%M:%S UTC")
    time_since_creation_duration = datetime.now(timezone.utc) - bot.user.created_at
    uptime_duration = datetime.now() - current_session_start_time
    time_since_creation_string = format_timedelta(uptime_duration)
    uptime_string = format_timedelta(uptime_duration)
    embed = discord.Embed(title="✨ Informacje o Bocie ✨", description=BOT_DESCRIPTION, color=discord.Color.blue())
    embed.add_field(name="Twórca", value=creator, inline=True) 
    embed.add_field(name="🗓️ Data Stworzenia (Aplikacji Discord)", value=creation_date_formatted, inline=False)
    embed.add_field(name="⏳ Od Stworzenia (całkowity wiek)", value=time_since_creation_string, inline=False)
    embed.add_field(name="⏱️ Czas Działania (obecna sesja)", value=uptime_string, inline=False)
    embed.add_field(name="🔗 Serwer Wsparcia", value=f"[Dołącz tutaj!]({SUPPORT_SERVER_INVITE_LINK})", inline=False)
    embed.set_image(url=BANNER_GIF_URL)
    embed.set_footer(text=f"ID Bota: {bot.user.id} | Polecenia: !rola, !bot, !zaproszenia, !zaproreset, !g, !ustawkanal") 
    await ctx.send(embed=embed)

# --- KOMENDA: !zaproszenia ---
@bot.command(name='zaproszenia', aliases=['zapro'], description="Pokazuje statystyki zaproszeń (łącznie, aktywni, opuszczeni).")
@commands.has_permissions(manage_guild=True)
async def check_invites(ctx, member: discord.Member = None):
    target_user = member or ctx.author
    try:
        cursor = conn.cursor()
        
        total_invited = cursor.execute(
            "SELECT COUNT(*) FROM invited_users WHERE inviter_id = ? AND guild_id = ?",
            (target_user.id, ctx.guild.id)
        ).fetchone()[0]

        still_on_server = cursor.execute(
            "SELECT COUNT(*) FROM invited_users WHERE inviter_id = ? AND guild_id = ? AND left_at IS NULL",
            (target_user.id, ctx.guild.id)
        ).fetchone()[0]

        left_server = cursor.execute(
            "SELECT COUNT(*) FROM invited_users WHERE inviter_id = ? AND guild_id = ? AND left_at IS NOT NULL",
            (target_user.id, ctx.guild.id)
        ).fetchone()[0]

        embed = discord.Embed(color=discord.Color.green())
        if target_user == ctx.author: embed.title = "Twoje Statystyki Zaproszeń 📈"; embed.description = f"Oto Twoje szczegółowe statystyki zaproszeń na serwerze {ctx.guild.name}:"
        else: embed.title = f"Statystyki Zaproszeń dla {target_user.display_name} 📈"; embed.description = f"Oto szczegółowe statystyki zaproszeń użytkownika {target_user.display_name} na serwerze {ctx.guild.name}:"
        embed.add_field(name="Zaproszone osoby (łącznie)", value=f"{total_invited}", inline=False)
        embed.add_field(name="Nadal na serwerze", value=f"{still_on_server}", inline=False)
        embed.add_field(name="Opuszczone osoby", value=f"{left_server}", inline=False)
        embed.set_thumbnail(url=target_user.avatar.url if target_user.avatar else discord.Embed.Empty)
        embed.set_footer(text="Statystyki zaproszeń na serwerze")
        await ctx.send(embed=embed)
    except Exception as e:
        await ctx.send(f"Wystąpił błąd podczas pobierania statystyk zaproszeń: {e}", ephemeral=True)
        print(f"[Zaproszenia Error] Błąd: {type(e).__name__}: {e}")

@check_invites.error
async def check_invites_error(ctx, error):
    if isinstance(error, commands.BadArgument): await ctx.send("Niepoprawny argument. Użyj `!zaproszenia` lub `!zaproszenia @użytkownik`.", ephemeral=True)
    else: await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)

# --- KOMENDA: !zaproreset ---
@bot.command(name='zaproreset', aliases=['resetzapro'], description="Resetuje statystyki zaproszeń dla wybranego użytkownika.")
@commands.has_permissions(manage_guild=True)
async def reset_invites(ctx, member: discord.Member = None):
    target_user = member or ctx.author
    try:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM invited_users WHERE inviter_id = ? AND guild_id = ?",
            (target_user.id, ctx.guild.id)
        )
        conn.commit()
        if cursor.rowcount > 0: await ctx.send(f"Pomyślnie zresetowano statystyki zaproszeń dla użytkownika **{target_user.display_name}** na tym serwerze. Usunięto **{cursor.rowcount}** rekordów.")
        else: await ctx.send(f"Nie znaleziono żadnych statystyk zaproszeń do zresetowania dla użytkownika **{target_user.display_name}** na tym serwerze.")
    except Exception as e:
        await ctx.send(f"Wystąpił błąd podczas resetowania statystyk zaproszeń: {e}", ephemeral=True)
        print(f"[ZaproReset Error] Błąd: {type(e).__name__}: {e}")
@reset_invites.error
async def reset_invites_error(ctx, error):
    if isinstance(error, commands.MissingPermissions): await ctx.send("Nie masz wymaganych uprawnień (`Zarządzaj serwerem`), aby użyć tej komendy.", ephemeral=True)
    elif isinstance(error, commands.BadArgument): await ctx.send("Niepoprawny argument. Użyj `!zaproreset` lub `!zaproreset @użytkownik`.", ephemeral=True)
    else: await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)

    # --- Komendy dla właścicieli dynamicznych kanałów głosowych (NOWE) ---
# Upewnij się, że bot ma uprawnienia 'Wyciszaj członków', 'Przenoś członków', 'Zarządzaj uprawnieniami' na serwerze.

async def is_private_channel_owner(ctx):
    """Sprawdza, czy autor komendy jest właścicielem kanału głosowego, w którym się znajduje."""
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Musisz być na kanale głosowym, aby użyć tej komendy.", ephemeral=True)
        return False

    channel_id = ctx.author.voice.channel.id
    owner_id = ctx.author.id

    # Sprawdź, czy kanał należy do użytkownika
    if user_private_channels.get(owner_id) == channel_id:
        return True
    
    await ctx.send("Nie jesteś właścicielem tego kanału prywatnego lub nie znajdujesz się w takim kanale.", ephemeral=True)
    return False

@bot.command(name='mute', description="Wycisza wybranego użytkownika w prywatnym kanale głosowym.")
@commands.check(is_private_channel_owner)
async def mute_user(ctx, member_to_mute: discord.Member):
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Musisz być na kanale głosowym, aby użyć tej komendy.", ephemeral=True)
        return

    private_channel = ctx.author.voice.channel
    
    if member_to_mute.voice and member_to_mute.voice.channel == private_channel:
        try:
            await member_to_mute.edit(mute=True)
            await ctx.send(f"Użytkownik {member_to_mute.mention} został wyciszony na kanale **{private_channel.name}**.")
            print(f"[Private Channel Cmd] {ctx.author.display_name} wyciszył {member_to_mute.display_name} w kanale {private_channel.name}.")
        except discord.Forbidden:
            await ctx.send("Brak uprawnień do wyciszenia tego użytkownika. Upewnij się, że bot ma uprawnienia 'Wyciszaj członków'.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"Wystąpił błąd podczas wyciszania użytkownika: {e}", ephemeral=True)
    else:
        await ctx.send(f"{member_to_mute.display_name} nie znajduje się na Twoim prywatnym kanale głosowym.", ephemeral=True)

@mute_user.error
async def mute_user_error(ctx, error):
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("Użycie: `!mute @użytkownik`", ephemeral=True)
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Niepoprawny argument. Użycie: `!mute @użytkownik`.", ephemeral=True)
    elif isinstance(error, commands.CheckFailure):
        pass # Komunikat jest już obsługiwany przez is_private_channel_owner
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)


@bot.command(name='unmute', description="Przywraca głos wybranemu użytkownikowi w prywatnym kanale głosowym.")
@commands.check(is_private_channel_owner)
async def unmute_user(ctx, member_to_unmute: discord.Member):
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Musisz być na kanale głosowym, aby użyć tej komendy.", ephemeral=True)
        return

    private_channel = ctx.author.voice.channel
    
    if member_to_unmute.voice and member_to_unmute.voice.channel == private_channel:
        try:
            await member_to_unmute.edit(mute=False)
            await ctx.send(f"Użytkownik {member_to_unmute.mention} ma przywrócony głos na kanale **{private_channel.name}**.")
            print(f"[Private Channel Cmd] {ctx.author.display_name} przywrócił głos {member_to_unmute.display_name} w kanale {private_channel.name}.")
        except discord.Forbidden:
            await ctx.send("Brak uprawnień do przywrócenia głosu temu użytkownikowi. Upewnij się, że bot ma uprawnienia 'Wyciszaj członków'.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"Wystąpił błąd podczas przywracania głosu użytkownikowi: {e}", ephemeral=True)
    else:
        await ctx.send(f"{member_to_unmute.display_name} nie znajduje się na Twoim prywatnym kanale głosowym.", ephemeral=True)

@unmute_user.error
async def unmute_user_error(ctx, error):
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("Użycie: `!unmute @użytkownik`", ephemeral=True)
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Niepoprawny argument. Użycie: `!unmute @użytkownik`.", ephemeral=True)
    elif isinstance(error, commands.CheckFailure):
        pass
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)


@bot.command(name='kick', description="Wyrzuca wybranego użytkownika z prywatnego kanału głosowego.")
@commands.check(is_private_channel_owner)
async def kick_user_voice(ctx, member_to_kick: discord.Member):
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Musisz być na kanale głosowym, aby użyć tej komendy.", ephemeral=True)
        return

    private_channel = ctx.author.voice.channel

    if member_to_kick.voice and member_to_kick.voice.channel == private_channel:
        try:
            await member_to_kick.move_to(None) # Przenosi użytkownika z kanału głosowego
            await ctx.send(f"Użytkownik {member_to_kick.mention} został wyrzucony z kanału **{private_channel.name}**.")
            print(f"[Private Channel Cmd] {ctx.author.display_name} wyrzucił {member_to_kick.display_name} z kanału {private_channel.name}.")
        except discord.Forbidden:
            await ctx.send("Brak uprawnień do wyrzucenia tego użytkownika. Upewnij się, że bot ma uprawnienia 'Przenieś członków'.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"Wystąpił błąd podczas wyrzucania użytkownika: {e}", ephemeral=True)
    else:
        await ctx.send(f"{member_to_kick.display_name} nie znajduje się na Twoim prywatnym kanale głosowym.", ephemeral=True)

@kick_user_voice.error
async def kick_user_voice_error(ctx, error):
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("Użycie: `!kick @użytkownik`", ephemeral=True)
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Niepoprawny argument. Użycie: `!kick @użytkownik`.", ephemeral=True)
    elif isinstance(error, commands.CheckFailure):
        pass
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)


@bot.command(name='lock', description="Blokuje prywatny kanał głosowy, aby nikt inny nie mógł do niego dołączyć.")
@commands.check(is_private_channel_owner)
async def lock_private_channel(ctx):
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Musisz być na kanale głosowym, aby użyć tej komendy.", ephemeral=True)
        return

    private_channel = ctx.author.voice.channel

    try:
        # Zablokuj @everyone możliwość łączenia się
        await private_channel.set_permissions(ctx.guild.default_role, connect=False)
        await ctx.send(f"Kanał głosowy **{private_channel.name}** został zablokowany. Nikt inny nie może do niego dołączyć.", ephemeral=True)
        print(f"[Private Channel Cmd] {ctx.author.display_name} zablokował kanał {private_channel.name}.")
    except discord.Forbidden:
        await ctx.send("Brak uprawnień do zablokowania kanału. Upewnij się, że bot ma uprawnienia 'Zarządzaj uprawnieniami'.", ephemeral=True)
    except Exception as e:
        await ctx.send(f"Wystąpił błąd podczas blokowania kanału: {e}", ephemeral=True)

@lock_private_channel.error
async def lock_private_channel_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        pass
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)


@bot.command(name='unlock', description="Odblokowuje prywatny kanał głosowy.")
@commands.check(is_private_channel_owner)
async def unlock_private_channel(ctx):
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Musisz być na kanale głosowym, aby użyć tej komendy.", ephemeral=True)
        return

    private_channel = ctx.author.voice.channel

    try:
        # Odblokuj @everyone możliwość łączenia się
        await private_channel.set_permissions(ctx.guild.default_role, connect=True)
        await ctx.send(f"Kanał głosowy **{private_channel.name}** został odblokowany. Inni mogą do niego dołączyć.", ephemeral=True)
        print(f"[Private Channel Cmd] {ctx.author.display_name} odblokował kanał {private_channel.name}.")
    except discord.Forbidden:
        await ctx.send("Brak uprawnień do odblokowania kanału. Upewnij się, że bot ma uprawnienia 'Zarządzaj uprawnieniami'.", ephemeral=True)
    except Exception as e:
        await ctx.send(f"Wystąpił błąd podczas odblokowywania kanału: {e}", ephemeral=True)

@unlock_private_channel.error
async def unlock_private_channel_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        pass
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)

# --- KOMENDA: !g ---
@bot.command(name='g', aliases=['giveaway'], description="Rozpoczyna nowe losowanie na serwerze.")
@commands.has_permissions(manage_guild=True) # Tylko administratorzy mogą rozpoczynać losowania
async def start_giveaway(ctx):
    def check_author_channel(m):
        return m.author == ctx.author and m.channel == ctx.channel

    prize = None
    duration_td = None
    winner_count = None
    target_channel = ctx.channel # Domyślnie bieżący kanał

    await ctx.send(f"✨ **Krok 1/4: Nazwa Nagrody** ✨\nProszę podaj, co jest do wygrania w losowaniu (np. `Ranga VIP`, `Gra na Steam`). Masz 60 sekund na odpowiedź.", ephemeral=True)
    try:
        msg = await bot.wait_for('message', check=check_author_channel, timeout=60.0)
        prize = msg.content.strip()
        if not prize:
            await ctx.send("Nazwa nagrody nie może być pusta. Losowanie zostało anulowane.", ephemeral=True)
            print("[Giveaway Setup] Nazwa nagrody pusta. Anulowano.")
            return
    except asyncio.TimeoutError:
        await ctx.send("❌ Czas na podanie nazwy nagrody minął. Losowanie zostało anulowane.", ephemeral=True)
        print("[Giveaway Setup] Timeout nazwy nagrody. Anulowano.")
        return

    await ctx.send(f"⏳ **Krok 2/4: Czas Trwania** ⏳\nJak długo ma trwać losowanie? Użyj formatu np. `1h` (1 godzina), `30m` (30 minut), `2d` (2 dni). Masz 60 sekund.", ephemeral=True)
    try:
        msg = await bot.wait_for('message', check=check_author_channel, timeout=60.0)
        duration_str = msg.content.strip()
        duration_td = parse_duration(duration_str)
        if duration_td is None or duration_td.total_seconds() <= 0:
            await ctx.send("❌ Niepoprawny format czasu trwania lub czas jest za krótki. Losowanie zostało anulowane.", ephemeral=True)
            print(f"[Giveaway Setup] Niepoprawny czas trwania: {duration_str}. Anulowano.")
            return
    except asyncio.TimeoutError:
        await ctx.send("❌ Czas na podanie czasu trwania minął. Losowanie zostało anulowane.", ephemeral=True)
        print("[Giveaway Setup] Timeout czasu trwania. Anulowano.")
        return

    await ctx.send(f"🏆 **Krok 3/4: Liczba Zwycięzców** 🏆\nIle osób ma wygrać nagrodę? Podaj liczbę (np. `1`, `3`). Masz 60 sekund.", ephemeral=True)
    try:
        msg = await bot.wait_for('message', check=check_author_channel, timeout=60.0)
        winners_str = msg.content.strip()
        try:
            winner_count = int(winners_str)
            if winner_count <= 0:
                await ctx.send("❌ Liczba zwycięzców musi być liczbą całkowitą większą od zera. Losowanie zostało anulowane.", ephemeral=True)
                print(f"[Giveaway Setup] Niepoprawna liczba zwycięzców: {winners_str}. Anulowano.")
                return
        except ValueError:
            await ctx.send("❌ Liczba zwycięzców musi być poprawną liczbą. Losowanie zostało anulowane.", ephemeral=True)
            print(f"[Giveaway Setup] Niepoprawny format liczby zwycięzców: {winners_str}. Anulowano.")
            return
    except asyncio.TimeoutError:
        await ctx.send("❌ Czas na podanie liczby zwycięzców minął. Losowanie zostało anulowane.", ephemeral=True)
        print("[Giveaway Setup] Timeout liczby zwycięzców. Anulowano.")
        return

    await ctx.send(f"📢 **Krok 4/4: Kanał Ogłoszeniowy** 📢\nPodaj **ID kanału**, na którym ma być ogłoszone losowanie. Jeśli chcesz, aby losowanie zostało ogłoszone tutaj (w `{ctx.channel.name}`), po prostu napisz `tutaj` lub `0`. Masz 60 sekund.")
    try:
        msg = await bot.wait_for('message', check=check_author_channel, timeout=60.0)
        channel_id_str = msg.content.strip().lower()
        if channel_id_str and channel_id_str not in ['tutaj', '0']:
            try:
                channel_id = int(channel_id_str)
                resolved_channel = ctx.guild.get_channel(channel_id)
                if isinstance(resolved_channel, discord.TextChannel):
                    target_channel = resolved_channel
                    await ctx.send(f"✅ Ustawiono kanał losowania na: {target_channel.mention}. Przetwarzam losowanie...", ephemeral=True)
                    print(f"[Giveaway Setup] Kanał ustawiony na: {target_channel.name} ({target_channel.id}).")
                else:
                    await ctx.send("⚠️ Podane ID kanału nie jest poprawnym kanałem tekstowym na tym serwerze. Losowanie zostanie ogłoszone w tym kanale.", ephemeral=True)
                    print(f"[Giveaway Setup] ID kanału ({channel_id_str}) nie jest kanałem tekstowym. Użyto bieżącego kanału.")
            except ValueError:
                await ctx.send("⚠️ Podane ID kanału jest nieprawidłowe (musi być liczbą). Losowanie zostanie ogłoszone w tym kanale.", ephemeral=True)
                print(f"[Giveaway Setup] ID kanału ({channel_id_str}) nie jest liczbą. Użyto bieżącego kanału.")
        else:
            await ctx.send(f"✅ Losowanie zostanie ogłoszone w bieżącym kanale ({ctx.channel.mention}). Przetwarzam...", ephemeral=True)
            print(f"[Giveaway Setup] Użyto bieżącego kanału: {ctx.channel.name} ({ctx.channel.id}).")
    except asyncio.TimeoutError:
        await ctx.send("⚠️ Czas na podanie ID kanału minął. Losowanie zostanie ogłoszone w tym kanale. Przetwarzam...", ephemeral=True)
        print("[Giveaway Setup] Timeout ID kanału. Użyto bieżącego kanału.")
        # Kontynuujemy z domyślnym kanałem (ctx.channel)

    end_time = datetime.now(timezone.utc) + duration_td

    giveaway_embed = discord.Embed(
        title=f"🎉 **LOSOWANIE: {prize.upper()}** 🎉", # Pogrubiony i duży tytuł
        description=f"🎁 Kliknij reakcję ✅ poniżej, aby wziąć udział!\n\n"
                    f"**⏳ Czas Trwania**: **`{format_timedelta(duration_td)}`**\n"
                    f"**🏆 Zwycięzcy**: **`{winner_count}`** osoba/osoby\n\n"
                    f"✨ **Losowanie kończy się**: <t:{int(end_time.timestamp())}:F> (<t:{int(end_time.timestamp())}:R>)\n\n"
                    f"Powodzenia!", # Dodano trochę flairu
        color=discord.Color.gold()
    )
    giveaway_embed.set_thumbnail(url=ctx.guild.icon.url if ctx.guild.icon else discord.Embed.Empty) # Miniaturka to ikona serwera
    giveaway_embed.set_footer(text=f"Losowanie rozpoczęte przez: {ctx.author.display_name} | ID wiadomości: ")
    
    if ANIMATED_GIVEAWAY_BANNER_URL and ANIMATED_GIVEAWAY_BANNER_URL != "https://i.imgur.com/example_giveaway_banner.gif":
        giveaway_embed.set_image(url=ANIMATED_GIVEAWAY_BANNER_URL)

    try:
        final_giveaway_message = await target_channel.send(embed=giveaway_embed)
        await final_giveaway_message.add_reaction('✅')
        
        # Zaktualizuj stopkę z ID wiadomości po jej wysłaniu
        updated_embed = final_giveaway_message.embeds[0]
        updated_embed.set_footer(text=f"Losowanie rozpoczęte przez: {ctx.author.display_name} | ID wiadomości: {final_giveaway_message.id}")
        await final_giveaway_message.edit(embed=updated_embed)


        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO active_giveaways (message_id, channel_id, guild_id, end_time, winner_count, prize) VALUES (?, ?, ?, ?, ?, ?)",
            (final_giveaway_message.id, target_channel.id, ctx.guild.id, end_time.isoformat(), winner_count, prize)
        )
        conn.commit()
        print(f"[Giveaway Setup] Zapisano losowanie {final_giveaway_message.id} do bazy danych.")

        async def schedule_giveaway_end():
            await asyncio.sleep(duration_td.total_seconds())
            await end_giveaway(ctx.guild.id, target_channel.id, final_giveaway_message.id, winner_count, prize)
        bot.loop.create_task(schedule_giveaway_end())

    except discord.Forbidden:
        await ctx.send(f"❌ Brak uprawnień do wysłania wiadomości lub dodania reakcji w kanale {target_channel.mention}. Upewnij się, że bot ma odpowiednie uprawnienia. Losowanie anulowano.", ephemeral=True)
        print(f"[Giveaway Setup] Błąd: Brak uprawnień w kanale {target_channel.name} dla losowania.")
    except Exception as e:
        await ctx.send(f"❌ Wystąpił błąd podczas tworzenia losowania: {e}. Losowanie anulowano.", ephemeral=True)
        print(f"[Giveaway Setup] Błąd tworzenia losowania: {type(e).__name__}: {e}")

@start_giveaway.error
async def start_giveaway_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("🚫 Nie masz wymaganych uprawnień (`Zarządzaj serwerem`), aby rozpocząć losowanie.", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił nieoczekiwany błąd: {error}", ephemeral=True)
        print(f"[Command Error] Błąd w komendzie !g: {type(error).__name__}: {error}")


# --- NOWE ZDARZENIE: on_message (automatyczne odpowiadanie na powitania i blokowanie linków) ---
@bot.event
async def on_message(message):
    # Ignoruj wiadomości od samego bota, aby uniknąć pętli
    if message.author == bot.user or message.author.bot:
        # Bardzo ważne, aby bot nie reagował na własne wiadomości
        # W przeciwnym razie wejdzie w nieskończoną pętlę.
        return

    # --- Logika dla kanału propozycji/sugestii ---
    # Ta logika zostanie przeniesiona na początek i rozszerzona
    if message.channel.id == SUGGESTION_CHANNEL_ID:
        try:
            # Sprawdź, czy to komenda. Jeśli tak, pozwól commands.Bot ją przetworzyć i nie traktuj jako sugestii.
            if message.content.startswith(bot.command_prefix):
                await bot.process_commands(message)
                return

            # Usuń oryginalną wiadomość użytkownika
            await message.delete()

            # Stwórz embed z propozycją
            suggestion_embed = discord.Embed(
                title="✨ Nowa Propozycja / Pomysł ✨", # Bardziej atrakcyjny tytuł
                color=discord.Color.blurple() # Profesjonalny kolor
            )
            # Ustaw autora, używając nazwy wyświetlanej i awatara użytkownika
            suggestion_embed.set_author(
                name=f"Propozycja od {message.author.display_name}",
                icon_url=message.author.avatar.url if message.author.avatar else discord.Embed.Empty
            )
            # Dodaj pole dla treści propozycji, zapewniając pełną szerokość
            suggestion_embed.add_field(
                name="📝 Treść Propozycji:",
                value=message.content,
                inline=False # Upewnij się, że treść zajmuje całą szerokość
            )
            # Ulepszona stopka z jasnymi instrukcjami do głosowania
            suggestion_embed.set_footer(
                text="Głosuj reakcjami ✅ (za) lub ❌ (przeciw)" # Dodano emotki i klarowne instrukcje
            )
            # Ustaw timestamp na aktualny czas UTC
            suggestion_embed.timestamp = datetime.now(timezone.utc)

            # Wyślij embed i dodaj reakcje
            sent_suggestion = await message.channel.send(embed=suggestion_embed)
            await sent_suggestion.add_reaction('✅')
            await sent_suggestion.add_reaction('❌')
            print(f"[Suggestion System] Przetworzono propozycję od {message.author.display_name} w kanale {message.channel.name}.")
            # Zwróć, aby uniknąć dalszego przetwarzania wiadomości w innych modułach,
            # jeśli została ona już obsłużona przez system sugestii.
            return 
        except discord.Forbidden:
            print(f"[Suggestion System Error] Brak uprawnień do usunięcia wiadomości lub wysłania/reagowania w kanale {message.channel.name}.")
            # Możesz wysłać DM do użytkownika, jeśli nie możesz usunąć/odpowiedzieć w kanale
            try:
                await message.author.send("Nie mogłem przetworzyć Twojej propozycji w kanale sugestii z powodu braku uprawnień bota. Upewnij się, że bot ma uprawnienia do zarządzania wiadomościami i dodawania reakcji w tym kanale.")
            except discord.Forbidden:
                pass # Użytkownik ma zablokowane DM-y
        except Exception as e:
            print(f"[Suggestion System Error] Wystąpił błąd podczas przetwarzania propozycji: {e}")
            return # Zakończ przetwarzanie


    # --- Logika dla dynamicznie aktualizowanej listy ---
    guild_id_str = str(message.guild.id)
    guild_config = guild_configs.get(guild_id_str)

    if guild_config and 'shared_list' in guild_config:
        list_channel_id = guild_config['shared_list'].get('channel_id')

        if message.channel.id == list_channel_id:
            # Sprawdź, czy wiadomość jest komendą, aby jej nie dodawać do listy
            if message.content.startswith(bot.command_prefix):
                # Jeśli to komenda, pozwól commands.Bot ją przetworzyć
                await bot.process_commands(message) 
                return # Zakończ przetwarzanie, aby nie dodać komendy do listy
            
            # Sprawdź czy wiadomość nie jest pusta
            if not message.content.strip():
                try:
                    await message.delete()
                    print(f"[Lista Automatyczna] Usunięto pustą wiadomość w kanale listy.")
                except discord.Forbidden:
                    print(f"[Lista Automatyczna] Brak uprawnień do usunięcia pustej wiadomości w kanale listy.")
                except Exception as e:
                    print(f"[Lista Automatyczna] Błąd podczas usuwania pustej wiadomości: {e}")
                return # Nie dodawaj pustej wiadomości do listy

            # Dodaj wiadomość do listy
            list_items = guild_config['shared_list'].get('items', [])
            
            # Sprawdź dla duplikatów (ignorując wielkość liter dla tego konkretnego przypadku)
            message_content_lower = message.content.strip().lower()
            if any(item.lower() == message_content_lower for item in list_items):
                try:
                    await message.delete()
                    await message.channel.send(f"{message.author.mention}, ten element już znajduje się na liście.", delete_after=5)
                    print(f"[Lista Automatyczna] Usunięto duplikat od {message.author.display_name} w kanale listy.")
                except discord.Forbidden:
                    print(f"[Lista Automatyczna] Brak uprawnień do usunięcia duplikatu/wysłania wiadomości w kanale listy.")
                except Exception as e:
                    print(f"[Lista Automatyczna] Błąd podczas usuwania duplikatu/wysłania wiadomości: {e}")
                return

            list_items.append(message.content.strip()) # Dodaj czysty tekst
            guild_config['shared_list']['items'] = list_items
            save_config(guild_configs)
            
            try:
                await message.delete() # Usuń oryginalną wiadomość użytkownika
            except discord.Forbidden:
                print(f"[Lista Automatyczna] Brak uprawnień do usunięcia wiadomości użytkownika w kanale listy.")
            except Exception as e:
                print(f"[Lista Automatyczna] Błąd podczas usuwania wiadomości użytkownika: {e}")

            await update_list_embed(guild_id_str) # Zaktualizuj embed
            print(f"[Lista Automatyczna] Dodano '{message.content.strip()}' do listy przez {message.author.display_name}.")
            return # Zakończ przetwarzanie, wiadomość została obsłużona


    # --- Logika blokowania linków (poza logiką listy) ---
    if guild_config and guild_config.get('block_links', False):
        # Link blocking is enabled for this guild
        if re.search(URL_REGEX, message.content, re.IGNORECASE):
            try:
                await message.delete()
                await message.channel.send(f"{message.author.mention}, wysyłanie linków jest obecnie zablokowane na tym serwerze.", delete_after=5)
                print(f"[Link Blocker] Usunięto link od {message.author.display_name} w kanale {message.channel.name}.")
                return # Stop processing this message further, as it's been handled
            except discord.Forbidden:
                print(f"[Link Blocker Error] Brak uprawnień do usunięcia wiadomości w kanale {message.channel.name} ({message.channel.id}).")
                # Bot can't delete, so just inform the user if possible
                try:
                    await message.channel.send(f"{message.author.mention}, nie mogę usunąć tej wiadomości, ale wysyłanie linków jest zablokowane.", delete_after=10)
                except discord.Forbidden:
                    pass # Cannot send message either
            except Exception as e:
                print(f"[Link Blocker Error] Błąd podczas usuwania linku od {message.author.display_name}: {e}")

    # --- Logika automatycznego odpowiadania na powitania ---
    message_content_lower = message.content.lower()
    for greeting_trigger in GREETINGS_TRIGGER:
        if greeting_trigger in message_content_lower:
            # Losowo wybierz powitanie z listy odpowiedzi
            response_greeting = random.choice(GREETINGS_RESPONSE)
            try:
                await message.channel.send(response_greeting)
                print(f"[Greetings] Bot odpowiedział na powitanie od {message.author.display_name} w kanale {message.channel.name}.")
            except discord.Forbidden:
                print(f"[Greetings] Brak uprawnień do wysłania odpowiedzi na powitanie w kanalu {message.channel.name}.")
            break # Odpowiedz tylko raz na wiadomość, nawet jeśli zawiera wiele powitań

    # Ważne: Przetwarzaj komendy po zakończeniu logiki on_message, jeśli wiadomość nie została wcześniej obsłużona
    await bot.process_commands(message)

# NOWA KOMENDA: !link
@bot.command(name='link', description="Włącza/wyłącza blokowanie linków na serwerze.")
@commands.has_permissions(manage_guild=True)
async def toggle_link_blocking(ctx):
    guild_id_str = str(ctx.guild.id)
    
    if guild_id_str not in guild_configs:
        guild_configs[guild_id_str] = {}
    
    current_state = guild_configs[guild_id_str].get('block_links', False)
    new_state = not current_state
    guild_configs[guild_id_str]['block_links'] = new_state
    save_config(guild_configs)
    
    status_message = "WŁĄCZONE" if new_state else "WYŁĄCZONE"
    await ctx.send(f"Blokowanie linków na tym serwerze zostało **{status_message}**.", ephemeral=False)
    print(f"[Link Blocker] Blokowanie linków dla serwera {ctx.guild.name} ({ctx.guild.id}) zostało {status_message}.")

@toggle_link_blocking.error
async def toggle_link_blocking_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Nie masz wymaganych uprawnień (`Zarządzaj serwerem`), aby użyć tej komendy.", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił nieoczekiwany błąd: {error}", ephemeral=True)
        print(f"[Command Error] Błąd w komendzie !link: {type(error).__name__}: {e}")


# NOWA KOMENDA: !podmianka
@bot.command(name='podmianka', description="Podmienia tekst w nazwach wszystkich kanałów i kategorii.")
@commands.has_permissions(manage_channels=True)
async def substitute_names(ctx):
    """
    Komenda do podmieniania określonych znaków/tekstu w nazwach
    wszystkich kanałów tekstowych, głosowych i kategorii na serwerze.
    """
    
    def check_author_channel(m):
        # Sprawdza, czy wiadomość pochodzi od autora komendy i z tego samego kanału.
        return m.author == ctx.author and m.channel == ctx.channel

    await ctx.send("Cześć! Rozpoczynam proces podmiany nazw kanałów i kategorii. Odpowiadaj mi na tym kanale.", ephemeral=True)

    # Krok 1: Pytaj o tekst do znalezienia
    await ctx.send("**Krok 1/2:** Podaj tekst (znak, frazę), który chcesz **znaleźć** w nazwach kanałów/kategorii. Masz 60 sekund. (Np. `「`)", ephemeral=False)
    try:
        msg_find = await bot.wait_for('message', check=check_author_channel, timeout=60.0)
        text_to_find = msg.content
        if not text_to_find:
            await ctx.send("Tekst do znalezienia nie może być pusty. Operacja anulowana.", ephemeral=True)
            return
    except asyncio.TimeoutError:
        await ctx.send("Czas na podanie tekstu do znalezienia minął. Operacja anulowana.", ephemeral=True)
        return

    # Krok 2: Pytaj o tekst, na który ma zostać podmieniony
    await ctx.send(f"**Krok 2/2:** Podaj tekst (znak, frazę), na który chcesz **podmienić** znaleziony tekst (`{text_to_find}`). Masz 60 sekund. (Np. `『`). Jeśli chcesz usunąć znaleziony tekst, po prostu wpisz `usuń`.", ephemeral=False)
    try:
        msg_replace = await bot.wait_for('message', check=check_author_channel, timeout=60.0)
        text_to_replace = msg_replace.content
        if text_to_replace.lower() == 'usuń':
            text_to_replace = "" # Podmień na pusty string, aby usunąć
    except asyncio.TimeoutError:
        await ctx.send("Czas na podanie tekstu do podmiany minął. Operacja anulowana.", ephemeral=True)
        return

    # Potwierdzenie operacji
    confirmation_message = (
        f"Potwierdź operację: Czy na pewno chcesz podmienić `{text_to_find}` na `{text_to_replace if text_to_replace != '' else '[nic - usunąć]'}` "
        f"we wszystkich nazwach kanałów i kategorii na tym serwerze? (Tak/Nie)"
    )
    await ctx.send(confirmation_message, ephemeral=False)

    try:
        confirm_msg = await bot.wait_for('message', check=check_author_channel, timeout=30.0)
        if confirm_msg.content.lower() not in ['tak', 'yes']:
            await ctx.send("Operacja anulowana przez użytkownika.", ephemeral=True)
            return
    except asyncio.TimeoutError:
        await ctx.send("Brak potwierdzenia. Operacja anulowana.", ephemeral=True)
        return

    await ctx.send("Rozpoczynam podmienianie... Proszę czekać, to może chwilę potrwać w zależności od liczby kanałów.", ephemeral=True)

    changes_made = 0
    failed_changes = 0
    log_messages = []

    # Iteruj przez kategorie
    for category in ctx.guild.categories:
        original_name = category.name
        if text_to_find in original_name:
            new_name = original_name.replace(text_to_find, text_to_replace)
            try:
                await category.edit(name=new_name)
                log_messages.append(f"Kategoria: `{original_name}` -> `{new_name}` ✅")
                changes_made += 1
            except discord.Forbidden:
                log_messages.append(f"Błąd uprawnień: Nie mogę zmienić nazwy kategorii `{original_name}` ❌ (Brak uprawnień 'Zarządzanie kanałami')")
                failed_changes += 1
            except Exception as e:
                log_messages.append(f"Wystąpił błąd przy zmianie nazwy kategorii `{original_name}`: {e} ❌")
                failed_changes += 1

    # Iteruj przez kanały (tekstowe i głosowe)
    for channel in ctx.guild.channels:
        original_name = channel.name
        if text_to_find in original_name:
            new_name = original_name.replace(text_to_find, text_to_replace)
            try:
                await channel.edit(name=new_name)
                log_messages.append(f"Kanał `{channel.name}` (typ: {channel.type.name}) -> `{new_name}` ✅")
                changes_made += 1
            except discord.Forbidden:
                log_messages.append(f"Błąd uprawnień: Nie mogę zmienić nazwy kanału `{original_name}` ❌ (Brak uprawnień 'Zarządzanie kanałami')")
                failed_changes += 1
            except Exception as e:
                log_messages.append(f"Wystąpił błąd przy zmianie nazwy kanału `{original_name}`: {e} ❌")
                failed_changes += 1
    
    # Podsumowanie
    summary_embed = discord.Embed(
        title="✨ Raport z Podmiany Nazw ✨",
        color=discord.Color.green() if changes_made > 0 and failed_changes == 0 else discord.Color.orange()
    )
    summary_embed.add_field(name="Znaleziono tekst", value=f"`{text_to_find}`", inline=False)
    summary_embed.add_field(name="Zastąpiono na", value=f"`{text_to_replace if text_to_replace != '' else '[nic - usunięto]'}`", inline=False)
    summary_embed.add_field(name="Liczba zmienionych nazw", value=f"{changes_made}", inline=True)
    summary_embed.add_field(name="Liczba nieudanych zmian", value=f"{failed_changes}", inline=True)

    if changes_made == 0 and failed_changes == 0:
        summary_embed.description = "Nie znaleziono żadnych kanałów ani kategorii zawierających podany tekst do zmiany."
        summary_embed.color = discord.Color.blue()
    elif failed_changes > 0:
        summary_embed.description = "Operacja zakończona, ale napotkano błędy. Sprawdź szczegóły poniżej."
        summary_embed.color = discord.Color.red()
    else:
        summary_embed.description = "Wszystkie znalezione nazwy zostały pomyślnie zmienione!"

    # Wysłanie logów w kawałkach, jeśli są zbyt długie
    MAX_CHARS_PER_FIELD = 1024
    if log_messages:
        current_log_chunk = ""
        for i, log_entry in enumerate(log_messages):
            if len(current_log_chunk) + len(log_entry) + 1 > MAX_CHARS_PER_FIELD:
                # Add current_log_chunk as a field
                if current_log_chunk: # Ensure it's not empty
                    field_name = "Szczegóły zmian" if summary_embed.fields == [] else f"Szczegóły zmian (ciąg dalszy {len(summary_embed.fields)}/{(len(log_messages) + MAX_CHARS_PER_FIELD - 1) // MAX_CHARS_PER_FIELD})..."
                    summary_embed.add_field(name=field_name, value=current_log_chunk, inline=False)
                current_log_chunk = log_entry + "\n"
            else:
                current_log_chunk += log_entry + "\n"
        
        if current_log_chunk: # Dodaj ostatni kawałek
            field_name = "Szczegóły zmian" if summary_embed.fields == [] else f"Szczegóły zmian (ciąg dalszy {len(summary_embed.fields)}/{(len(log_messages) + MAX_CHARS_PER_FIELD - 1) // MAX_CHARS_PER_FIELD})..."
            summary_embed.add_field(name=field_name, value=current_log_chunk, inline=False)

    await ctx.send(embed=summary_embed)

@substitute_names.error
async def substitute_names_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Nie masz wymaganych uprawnień (`Zarządzanie kanałami`), aby użyć tej komendy.", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił nieoczekiwany błąd podczas wykonywania komendy: {error}", ephemeral=True)
        print(f"Błąd w komendzie !podmianka: {type(error).__name__}: {error}")


# --- NOWA KOMENDA: !ticket ---
@bot.group(name='ticket', invoke_without_command=True, description="Zarządza systemem biletowym. Użyj `!ticket help` dla podkomend.")
@commands.has_permissions(manage_guild=True)
async def ticket(ctx):
    if ctx.invoked_subcommand is None:
        await ctx.send("Niepoprawne użycie. Użyj `!ticket setup`, `!ticket panel`, `!ticket config`, `!ticket addrole`, `!ticket removerole`, `!ticket reset`, `!ticket help`.", ephemeral=True)

@ticket.command(name='setup', description="Rozpoczyna interaktywną konfigurację systemu biletowego.")
@commands.has_permissions(manage_guild=True)
async def ticket_setup(ctx):
    guild_id_str = str(ctx.guild.id)
    if guild_id_str not in guild_configs:
        guild_configs[guild_id_str] = {}

    def check(m):
        return m.author == ctx.author and m.channel == ctx.channel

    await ctx.send("Rozpoczynam konfigurację systemu biletowego. Odpowiadaj na pytania w tym kanale.\n"
                   "**Krok 1/4:** Wymień kanał, na którym ma zostać wyświetlony panel tworzenia biletów (np. `#support` lub `ID kanału`). Masz 60 sekund.", ephemeral=False)
    
    try:
        msg = await bot.wait_for('message', check=check, timeout=60.0)
        panel_channel = None
        try:
            channel_id = int(msg.content.strip().replace('<#', '').replace('>', ''))
            panel_channel = ctx.guild.get_channel(channel_id)
        except ValueError:
            await ctx.send("Niepoprawne ID kanału. Anuluję konfigurację.", ephemeral=True); return
        
        if not panel_channel or not isinstance(panel_channel, discord.TextChannel):
            await ctx.send("Nie znaleziono kanału tekstowego o podanym ID. Anuluję konfigurację.", ephemeral=True); return
        
        guild_configs[guild_id_str]['ticket_panel_channel_id'] = panel_channel.id
        save_config(guild_configs)
        await ctx.send(f"✅ Kanał panelu biletowego ustawiony na: {panel_channel.mention}")

        await ctx.send("**Krok 2/4:** Wymień kategorię, w której mają być tworzone nowe bilety (np. `KATEGORIA WSPARCIA` lub `ID kategorii`). Masz 60 sekund.", ephemeral=False)
        msg = await bot.wait_for('message', check=check, timeout=60.0)
        ticket_category = None
        try:
            category_id = int(msg.content.strip())
            ticket_category = ctx.guild.get_channel(category_id)
        except ValueError:
            await ctx.send("Niepoprawne ID kategorii. Anuluję konfigurację.", ephemeral=True); return
        
        if not ticket_category or not isinstance(ticket_category, discord.CategoryChannel):
            await ctx.send("Nie znaleziono kategorii o podanym ID. Anuluję konfigurację.", ephemeral=True); return
        
        guild_configs[guild_id_str]['ticket_category_id'] = ticket_category.id
        save_config(guild_configs)
        await ctx.send(f"✅ Kategoria biletów ustawiona na: {ticket_category.name}")

        await ctx.send("**Krok 3/4:** Wymień kanał, do którego mają być wysyłane logi (transkrypty) zamkniętych biletów (np. `#ticket-logi` lub `ID kanału`). Masz 60 sekund.", ephemeral=False)
        msg = await bot.wait_for('message', check=check, timeout=60.0)
        log_channel = None
        try:
            channel_id = int(msg.content.strip().replace('<#', '').replace('>', ''))
            log_channel = ctx.guild.get_channel(channel_id)
        except ValueError:
            await ctx.send("Niepoprawne ID kanału. Anuluję konfigurację.", ephemeral=True); return
        
        if not log_channel or not isinstance(log_channel, discord.TextChannel):
            await ctx.send("Nie znaleziono kanału tekstowego o podanym ID. Anuluję konfigurację.", ephemeral=True); return
        
        guild_configs[guild_id_str]['ticket_log_channel_id'] = log_channel.id
        save_config(guild_configs)
        await ctx.send(f"✅ Kanał logów biletów ustawiony na: {log_channel.mention}")

        await ctx.send("**Krok 4/4:** Wymień role, które mają mieć dostęp do biletów (personel wsparcia). Możesz wymienić wiele ról, oddzielając je przecinkami (np. `@Moderator, @Admin` lub `ID roli1, ID roli2`). Masz 90 sekund.", ephemeral=False)
        msg = await bot.wait_for('message', check=check, timeout=90.0)
        role_mentions = re.findall(r'<@&(\d+)>', msg.content)
        role_ids = []
        for rm in role_mentions:
            role_ids.append(int(rm))
        
        if not role_ids:
            # Try parsing raw IDs if no mentions found
            raw_ids = [int(x.strip()) for x in msg.content.split(',') if x.strip().isdigit()]
            role_ids.extend(raw_ids)

        if not role_ids:
            await ctx.send("Nie podano żadnych prawidłowych ról. Anuluję konfigurację.", ephemeral=True); return

        valid_roles = []
        for r_id in role_ids:
            role = ctx.guild.get_role(r_id)
            if role:
                valid_roles.append(role.id)
        
        if not valid_roles:
            await ctx.send("Żadna z podanych ról nie jest prawidłowa na tym serwerze. Anuluję konfigurację.", ephemeral=True); return

        guild_configs[guild_id_str]['support_role_ids'] = valid_roles
        save_config(guild_configs)
        role_names = [ctx.guild.get_role(r).name for r in valid_roles if ctx.guild.get_role(r)]
        await ctx.send(f"✅ Role wsparcia ustawione na: {', '.join(role_names)}")

        await ctx.send("✅ Konfiguracja systemu biletowego zakończona! Użyj `!ticket panel` aby wysłać panel tworzenia biletów.")

    except asyncio.TimeoutError:
        await ctx.send("Czas na odpowiedź minął. Konfiguracja została anulowana.", ephemeral=True)
    except Exception as e:
        await ctx.send(f"Wystąpił błąd podczas konfiguracji: {e}", ephemeral=True)
        print(f"[Ticket Setup Error] {e}")

@ticket_setup.error
async def ticket_setup_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Nie masz wymaganych uprawnień (`Zarządzaj serwerem`), aby skonfigurować system biletowy.", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)

@ticket.command(name='panel', description="Wysyła panel tworzenia biletów na skonfigurowany kanał.")
@commands.has_permissions(manage_guild=True)
async def ticket_panel(ctx):
    guild_id_str = str(ctx.guild.id)
    guild_config = guild_configs.get(guild_id_str)

    if not guild_config or 'ticket_panel_channel_id' not in guild_config:
        await ctx.send("Kanał panelu biletowego nie jest skonfigurowany. Użyj `!ticket setup`.", ephemeral=True)
        return

    panel_channel_id = guild_config['ticket_panel_channel_id']
    panel_channel = ctx.guild.get_channel(panel_channel_id)

    if not panel_channel or not isinstance(panel_channel, discord.TextChannel):
        await ctx.send("Skonfigurowany kanał panelu biletowego nie istnieje lub nie jest kanałem tekstowym. Użyj `!ticket setup` aby go poprawić.", ephemeral=True)
        return
    
    embed = discord.Embed(
        title="Centrum Wsparcia 📩",
        description="Aby uzyskać pomoc, kliknij przycisk `Otwórz Ticket` poniżej.\n"
                    "Zostanie utworzony prywatny kanał, na którym będziesz mógł porozmawiać z naszym zespołem wsparcia.",
        color=discord.Color.dark_purple()
    )
    embed.set_footer(text="Proszę otwórz tylko jeden ticket naraz.")

    # Przekazujemy bot i guild_id do TicketPanelButtonsView,
    # ale custom_id przycisku jest już zdefiniowany w dekoratorze.
    view = TicketPanelButtonsView(bot, ctx.guild.id)

    try:
        sent_message = await panel_channel.send(embed=embed, view=view)
        # Zapisz ID wiadomości panelu, aby można było ponownie zarejestrować widok
        guild_config['ticket_panel_message_id'] = sent_message.id
        save_config(guild_configs)
        await ctx.send(f"Panel tworzenia biletów został wysłany do {panel_channel.mention}.", ephemeral=True)
        print(f"[Ticket System] Wysłano panel tworzenia biletów do {panel_channel.name}.")
    except discord.Forbidden:
        await ctx.send(f"Nie mam uprawnień do wysyłania wiadomości w kanale {panel_channel.mention}. Upewnij się, że bot ma uprawnienia 'Wyślij wiadomości'.", ephemeral=True)
    except Exception as e:
        await ctx.send(f"Wystąpił błąd podczas wysyłania panelu: {e}", ephemeral=True)
        print(f"[Ticket Panel Error] {e}")

@ticket_panel.error
async def ticket_panel_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Nie masz wymaganych uprawnień (`Zarządzaj serwerem`), aby wysłać panel biletowy.", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)

@ticket.command(name='config', description="Wyświetla aktualną konfigurację systemu biletowego.")
@commands.has_permissions(manage_guild=True)
async def ticket_config(ctx):
    guild_id_str = str(ctx.guild.id)
    guild_config = guild_configs.get(guild_id_str, {})

    embed = discord.Embed(title="⚙️ Konfiguracja Systemu Biletowego ⚙️", color=discord.Color.greyple())

    panel_channel_id = guild_config.get('ticket_panel_channel_id')
    panel_channel_mention = f"<#{panel_channel_id}>" if panel_channel_id else "Nie ustawiono"
    embed.add_field(name="Kanał Panelu Biletowego", value=panel_channel_mention, inline=False)

    ticket_category_id = guild_config.get('ticket_category_id')
    ticket_category_name = ctx.guild.get_channel(ticket_category_id).name if ticket_category_id and ctx.guild.get_channel(ticket_category_id) else "Nie ustawiono"
    embed.add_field(name="Kategoria Biletów", value=ticket_category_name, inline=False)

    ticket_log_channel_id = guild_config.get('ticket_log_channel_id')
    ticket_log_channel_mention = f"<#{ticket_log_channel_id}>" if ticket_log_channel_id else "Nie ustawiono"
    embed.add_field(name="Kanał Logów Biletów", value=ticket_log_channel_mention, inline=False)

    support_role_ids = guild_config.get('support_role_ids', [])
    if support_role_ids:
        support_roles_mentions = [f"<@&{r_id}>" for r_id in support_role_ids if ctx.guild.get_role(r_id)]
        embed.add_field(name="Role Wsparcia", value=", ".join(support_roles_mentions) if support_roles_mentions else "Brak poprawnych ról", inline=False)
    else:
        embed.add_field(name="Role Wsparcia", value="Nie ustawiono", inline=False)
    
    ticket_counter = guild_config.get('ticket_counter', 0)
    embed.add_field(name="Licznik Ticketów", value=str(ticket_counter), inline=False)

    await ctx.send(embed=embed, ephemeral=True)

@ticket_config.error
async def ticket_config_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Nie masz wymaganych uprawnień (`Zarządzaj serwerem`), aby wyświetlić konfigurację biletową.", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)

@ticket.command(name='addrole', description="Dodaje rolę do listy ról wsparcia biletowego.")
@commands.has_permissions(manage_guild=True)
async def ticket_addrole(ctx, *, role: discord.Role):
    guild_id_str = str(ctx.guild.id)
    if guild_id_str not in guild_configs:
        guild_configs[guild_id_str] = {}
    
    if 'support_role_ids' not in guild_configs[guild_id_str]:
        guild_configs[guild_id_str]['support_role_ids'] = []

    if role.id in guild_configs[guild_id_str]['support_role_ids']:
        await ctx.send(f"Rola {role.mention} jest już na liście ról wsparcia.", ephemeral=True)
        return
    
    guild_configs[guild_id_str]['support_role_ids'].append(role.id)
    save_config(guild_configs)
    await ctx.send(f"Dodano rolę {role.mention} do listy ról wsparcia biletowego.", ephemeral=True)
    print(f"[Ticket System] Dodano rolę {role.name} do ról wsparcia dla gildii {ctx.guild.name}.")

@ticket_addrole.error
async def ticket_addrole_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Nie masz wymaganych uprawnień (`Zarządzaj serwerem`), aby zarządzać rolami wsparcia biletowego.", ephemeral=True)
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Niepoprawna rola. Użycie: `!ticket addrole @RolaWsparcia` lub `!ticket addrole <ID_roli>`", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)

@ticket.command(name='removerole', description="Usuwa rolę z listy ról wsparcia biletowego.")
@commands.has_permissions(manage_guild=True)
async def ticket_removerole(ctx, *, role: discord.Role):
    guild_id_str = str(ctx.guild.id)
    if guild_id_str not in guild_configs or 'support_role_ids' not in guild_configs[guild_id_str]:
        await ctx.send("Brak skonfigurowanych ról wsparcia.", ephemeral=True)
        return

    if role.id not in guild_configs[guild_id_str]['support_role_ids']:
        await ctx.send(f"Rola {role.mention} nie znajduje się na liście ról wsparcia.", ephemeral=True)
        return
    
    guild_configs[guild_id_str]['support_role_ids'].remove(role.id)
    save_config(guild_configs)
    await ctx.send(f"Usunięto rolę {role.mention} z listy ról wsparcia biletowego.", ephemeral=True)
    print(f"[Ticket System] Usunięto rolę {role.name} z ról wsparcia dla gildii {ctx.guild.name}.")

@ticket_removerole.error
async def ticket_removerole_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Nie masz wymaganych uprawnień (`Zarządzaj serwerem`), aby zarządzać rolami wsparcia biletowego.", ephemeral=True)
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Niepoprawna rola. Użycie: `!ticket removerole @RolaWsparcia` lub `!ticket removerole <ID_roli>`", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)

@ticket.command(name='reset', description="Resetuje całą konfigurację systemu biletowego dla serwera.")
@commands.has_permissions(administrator=True) # Wymaga uprawnień administratora do pełnego resetu
async def ticket_reset(ctx):
    guild_id_str = str(ctx.guild.id)
    if guild_id_str in guild_configs:
        # Usuń konfigurację ticketów z guild_configs
        if 'ticket_panel_channel_id' in guild_configs[guild_id_str]:
            del guild_configs[guild_id_str]['ticket_panel_channel_id']
        if 'ticket_category_id' in guild_configs[guild_id_str]:
            del guild_configs[guild_id_str]['ticket_category_id']
        if 'ticket_log_channel_id' in guild_configs[guild_id_str]:
            del guild_configs[guild_id_str]['ticket_log_channel_id']
        if 'support_role_ids' in guild_configs[guild_id_str]:
            del guild_configs[guild_id_str]['support_role_ids']
        if 'ticket_panel_message_id' in guild_configs[guild_id_str]:
            del guild_configs[guild_id_str]['ticket_panel_message_id']
        if 'ticket_counter' in guild_configs[guild_id_str]:
            del guild_configs[guild_id_str]['ticket_counter']
        
        # Opcjonalnie: Usuń także konfigurację listy, jeśli jest to reset "całościowy"
        if 'shared_list' in guild_configs[guild_id_str]:
            del guild_configs[guild_id_str]['shared_list']

        save_config(guild_configs)
        
        # Wyczyść aktywne tickety z bazy danych dla tej gildii
        cursor = conn.cursor()
        cursor.execute("DELETE FROM active_tickets WHERE guild_id = ?", (ctx.guild.id,))
        conn.commit()

        await ctx.send("Cała konfiguracja systemu biletowego i aktywne bilety zostały zresetowane dla tego serwera.", ephemeral=True)
        print(f"[Ticket System] Zresetowano konfigurację i aktywne bilety dla gildii {ctx.guild.name}.")
    else:
        await ctx.send("System biletowy nie był skonfigurowany dla tego serwera.", ephemeral=True)

@ticket_reset.error
async def ticket_reset_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Nie masz wymaganych uprawnień (`Administrator`), aby zresetować system biletowy.", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)

@ticket.command(name='help', description="Wyświetla pomoc dla komend biletowych.")
async def ticket_help(ctx):
    help_embed = discord.Embed(
        title="Komendy Systemu Biletowego (`!ticket`)",
        description="Poniżej znajdziesz wszystkie komendy do zarządzania systemem biletowym.",
        color=discord.Color.purple()
    )
    help_embed.add_field(name="`!ticket setup`", value="Rozpoczyna interaktywną konfigurację systemu biletowego (kanał panelu, kategoria biletów, kanał logów, role wsparcia).", inline=False)
    help_embed.add_field(name="`!ticket panel`", value="Wysyła lub re-wysyła panel tworzenia biletów na skonfigurowany kanał.", inline=False)
    help_embed.add_field(name="`!ticket config`", value="Wyświetla aktualną konfigurację systemu biletowego dla tego serwera.", inline=False)
    help_embed.add_field(name="`!ticket addrole <@Rola>`", value="Dodaje określoną rolę do listy ról wsparcia, które mają dostęp do biletów.", inline=False)
    help_embed.add_field(name="`!ticket removerole <@Rola>`", value="Usuwa określoną rolę z listy ról wsparcia biletowego.", inline=False)
    help_embed.add_field(name="`!ticket reset`", value="**Resetuje cały system biletowy i usuwa wszystkie aktywne bilety dla tego serwera.**", inline=False)
    help_embed.add_field(name="Wewnątrz Ticketu (po otwarciu)", value="`🔒 Zamknij Ticket` - Przycisk do zamknięcia ticketu i wygenerowania transkryptu.\n`🙋 Odbierz Ticket` - Przycisk dla personelu wsparcia do odebrania ticketu.", inline=False)
    help_embed.set_footer(text="Wymaga uprawnień 'Zarządzaj serwerem' dla większości komend konfiguracyjnych.")
    await ctx.send(embed=help_embed, ephemeral=True)

# --- DODANY KOD DLA FUNKCJI LISTY ---

# Funkcja do tworzenia/aktualizowania embeda z listą
async def update_list_embed(guild_id_str: str):
    guild = bot.get_guild(int(guild_id_str)) # Pobierz obiekt gildii
    guild_config = guild_configs.get(guild_id_str)

    # Upewnij się, że konfiguracja listy istnieje i jest ustawiony kanał
    if not guild_config or 'shared_list' not in guild_config or 'channel_id' not in guild_config['shared_list'] or not guild_config['shared_list']['channel_id']:
        print(f"Błąd: Brak skonfigurowanego kanału dla listy dla gildii {guild_id_str}. Lista nie będzie aktualizowana.")
        return

    channel_id = guild_config['shared_list']['channel_id']
    message_id = guild_config['shared_list']['message_id']
    items = guild_config['shared_list']['items']

    channel = guild.get_channel(channel_id)
    if not channel:
        print(f"Błąd: Kanał listy o ID {channel_id} nie znaleziony w gildii {guild.name}. Sprawdź konfigurację.")
        return

    embed = discord.Embed(
        title=f"📝 Aktualna Lista na {guild.name} 📝", # Użyj nazwy serwera
        description="Oto Twoja bieżąca lista. Jakieś nowe pomysły, zadania, czy ogłoszenia?\n\n"
                    "**Aby dodać coś do listy**, po prostu napisz wiadomość w tym kanale.\n"
                    "**Aby usunąć element**, użyj komendy `!lista_usun <tekst z tabelki / numer>`.",
        color=discord.Color.blue()
    )

    if items:
        # Tworzymy sformatowany tekst z elementami listy z numeracją
        list_content = "\n".join(
            [f"**{i+1}.** {item}" for i, item in enumerate(items)]
        )
        embed.add_field(name="Elementy na liście:", value=list_content, inline=False)
    else:
        embed.add_field(name="Lista jest pusta!", value="Bądź pierwszą osobą, która coś doda!", inline=False)

    embed.set_footer(text=f"Ostatnia aktualizacja: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    embed.timestamp = datetime.now() # Ostatnia aktualizacja

    try:
        if message_id:
            try:
                message_to_edit = await channel.fetch_message(message_id)
                await message_to_edit.edit(embed=embed)
                print(f"[Lista] Zaktualizowano istniejącą wiadomość embed o ID {message_id} w kanale {channel.name}.")
            except discord.NotFound:
                print(f"[Lista] Wiadomość embed o ID {message_id} nie znaleziona, wysyłam nową w kanale {channel.name}.")
                new_message = await channel.send(embed=embed)
                guild_config['shared_list']['message_id'] = new_message.id
                save_config(guild_configs)
            except discord.Forbidden:
                print(f"[Lista] Brak uprawnień do edycji/wysłania wiadomości w kanale {channel.name}. Sprawdź uprawnienia bota.")
        else:
            new_message = await channel.send(embed=embed)
            guild_config['shared_list']['message_id'] = new_message.id
            save_config(guild_configs)
            print(f"[Lista] Wysłano nową wiadomość embed z listą o ID: {new_message.id} w kanale {channel.name}.")

    except discord.Forbidden:
        print(f"[Lista] Brak uprawnień do wysłania wiadomości w kanale {channel.name}. Sprawdź uprawnienia bota.")
    except Exception as e:
        print(f"[Lista] Wystąpił błąd podczas aktualizacji embeda listy w gildii {guild_id_str}: {e}")

# Komenda do ustawienia kanału listy (wymaga uprawnień administratora)
@bot.command(name='ustaw_liste_kanal', description="Ustawia kanał, w którym będzie wyświetlana automatycznie aktualizowana lista.")
@commands.has_permissions(administrator=True)
async def set_list_channel(ctx, channel: discord.TextChannel):
    guild_id_str = str(ctx.guild.id)
    if guild_id_str not in guild_configs:
        guild_configs[guild_id_str] = {}
    if 'shared_list' not in guild_configs[guild_id_str]:
        guild_configs[guild_id_str]['shared_list'] = {"items": [], "message_id": None, "channel_id": None}

    guild_configs[guild_id_str]['shared_list']['channel_id'] = channel.id
    # Reset message_id so a new message is sent in the new channel
    guild_configs[guild_id_str]['shared_list']['message_id'] = None 
    save_config(guild_configs)
    
    await ctx.send(f"Kanał listy został ustawiony na {channel.mention}. Lista zostanie wysłana/zaktualizowana tam wkrótce.", ephemeral=True)
    await update_list_embed(guild_id_str) # Trigger initial send/update
    await ctx.message.delete()

@set_list_channel.error
async def set_list_channel_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Nie masz wymaganych uprawnień (`Administrator`), aby ustawić kanał listy.", ephemeral=True)
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Niepoprawny kanał. Użycie: `!ustaw_liste_kanal #nazwa-kanalu`", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)

# Komenda do dodawania elementów do listy (zmieniona na automatyczne dodawanie)
# Ta komenda będzie teraz zbędna w przypadku automatycznego dodawania, ale zostawiam jako przykład/alternatywę.
# Możesz ją usunąć, jeśli chcesz tylko automatyczne dodawanie.
@bot.command(name='lista_dodaj_manualnie', description="Manualnie dodaje element do wspólnej listy (jeśli automatyczne dodawanie jest włączone w kanale listy, ta komenda może być zbędna).")
async def lista_add_item_manual(ctx, *, item_text: str):
    guild_id_str = str(ctx.guild.id)
    if guild_id_str not in guild_configs or 'shared_list' not in guild_configs[guild_id_str] or not guild_configs[guild_id_str]['shared_list'].get('channel_id'):
        await ctx.send("Kanał listy nie jest skonfigurowany. Użyj `!ustaw_liste_kanal #nazwa-kanalu`.", ephemeral=True)
        return

    list_items = guild_configs[guild_id_str]['shared_list'].get('items', [])
    
    # Sprawdź dla duplikatów (ignorując wielkość liter)
    message_content_lower = item_text.strip().lower()
    if any(item.lower() == message_content_lower for item in list_items):
        await ctx.send(f"Element '{item_text}' już istnieje na liście.", ephemeral=True, delete_after=5)
        await ctx.message.delete()
        return

    list_items.append(item_text.strip()) # Dodaj czysty tekst
    guild_config['shared_list']['items'] = list_items
    save_config(guild_configs)
    await update_list_embed(guild_id_str)
    await ctx.send(f"'{item_text}' został dodany do listy.", delete_after=5)
    await ctx.message.delete()

@lista_add_item_manual.error
async def lista_add_item_manual_error(ctx, error):
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("Musisz podać tekst, który chcesz dodać do listy. Użycie: `!lista_dodaj_manualnie <Twój tekst>`", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)


# Komenda do usuwania elementów z listy
@bot.command(name='lista_usun', description="Usuwa element z wspólnej listy.")
@commands.has_permissions(administrator=True) # ZMIANA: Tylko Administrator może używać tej komendy
async def lista_remove_item(ctx, *, item_identifier: str):
    guild_id_str = str(ctx.guild.id)
    if guild_id_str not in guild_configs or 'shared_list' not in guild_configs[guild_id_str] or not guild_configs[guild_id_str]['shared_list'].get('channel_id'):
        await ctx.send("Kanał listy nie jest skonfigurowany. Użyj `!ustaw_liste_kanal #nazwa-kanalu`.", ephemeral=True)
        return

    items = guild_configs[guild_id_str]['shared_list']['items']
    
    original_item_count = len(items)

    # Spróbuj usunąć po numerze (indeksie)
    try:
        index_to_remove = int(item_identifier) - 1 # Dostosuj do indeksowania od 0
        if 0 <= index_to_remove < len(items):
            removed_item_text = items.pop(index_to_remove)
            save_config(guild_configs)
            await update_list_embed(guild_id_str)
            await ctx.send(f"'{removed_item_text}' (pozycja {int(item_identifier)}) został usunięty z listy.", delete_after=5)
            await ctx.message.delete()
            return
    except ValueError:
        pass # To nie był numer, kontynuuj próbę usunięcia po tekście

    # Jeśli nie usunięto po numerze, spróbuj po tekście (dokładne dopasowanie)
    if item_identifier in items:
        items.remove(item_identifier)
        save_config(guild_configs)
        await update_list_embed(guild_id_str)
        await ctx.send(f"'{item_identifier}' został usunięty z listy.", delete_after=5)
        await ctx.message.delete()
    else:
        # Fallback do wyszukania bez uwzględniania wielkości liter, ale usunięcie nadal będzie dotyczyć oryginalnego wpisu
        found_case_insensitive = False
        for i, item in enumerate(items):
            if item.lower() == item_identifier.lower():
                removed_item_text = items.pop(i)
                found_case_insensitive = True
                save_config(guild_configs)
                await update_list_embed(guild_id_str)
                await ctx.send(f"Usunięto '{removed_item_text}' (pasujące do '{item_identifier}').", delete_after=5)
                await ctx.message.delete()
                break
        
        if not found_case_insensitive:
            await ctx.send(f"Nie znaleziono '{item_identifier}' na liście. Upewnij się, że tekst jest dokładnie taki sam jak na liście (lub spróbuj podać numer elementu).", ephemeral=True, delete_after=10)
            await ctx.message.delete()

@lista_remove_item.error
async def lista_remove_item_error(ctx, error):
    if isinstance(error, commands.MissingPermissions): # ZMIANA: Dodano obsługę braku uprawnień
        await ctx.send("Nie masz wymaganych uprawnień (`Administrator`), aby usunąć elementy z listy.", ephemeral=True)
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("Musisz podać tekst (lub numer) elementu do usunięcia. Użycie: `!lista_usun <tekst>` lub `!lista_usun <numer>`", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)

# Komenda pomocnicza dla listy
@bot.command(name='lista_pomoc', description="Wyświetla pomoc dotyczącą komend listy.")
async def lista_help(ctx):
    embed = discord.Embed(
        title="Pomoc dla Komend Listy",
        description="Zarządzaj wspólną listą na serwerze:\n\n"
                    "**Automatyczne dodawanie:** Po prostu napisz wiadomość w kanale listy, aby dodać ją do listy!",
        color=discord.Color.teal()
    )
    embed.add_field(name="`!ustaw_liste_kanal <#kanał>`", value="Ustawia kanał, w którym będzie wyświetlana i aktualizowana lista. **Wymaga uprawnień Administratora.**", inline=False)
    embed.add_field(name="`!lista_usun <tekst z tabelki / numer>`", value="Usuwa element z listy. **Tylko Właściciel/Administrator.**", inline=False) # ZMIANA: Zaktualizowano opis uprawnień
    embed.add_field(name="`!lista_dodaj_manualnie <Twój tekst>` (Opcjonalne)", value="Dodaje element do listy manualnie. Przydatne, jeśli automatyczne dodawanie jest wyłączone lub w innym kanale.", inline=False)
    embed.set_footer(text="Komendy listy")
    await ctx.send(embed=embed, ephemeral=True)


# --- KOMENDA: !komendy (Zaktualizowana) ---
@bot.command(name='komendy', description="Wyświetla listę dostępnych komend (tylko dla moderatorów).")
@commands.has_permissions(manage_messages=True) # Wymagane uprawnienie: Zarządzanie Wiadomościami
async def list_commands(ctx):
    embed = discord.Embed(
        title="📋 Dostępne Komendy Bota 📋",
        description="Oto lista komend, które możesz wykorzystać na tym serwerze. Niektóre wymagają specjalnych uprawnień.\n\n"
                    "**Komendy Ogólne:**\n"
                    "`!bot` - Wyświetla informacje o bocie.\n"
                    "``!zaproszenia [użytkownik]`` - Pokazuje statystyki zaproszeń.\n"
                    "`!lista_pomoc` - Wyświetla pomoc dla komend listy.\n"
                    "\n**Komendy dla Właścicieli Kanałów Głosowych (prywatnych):**\n"
                    "*(Dostępne tylko, gdy znajdujesz się na swoim prywatnym kanale głosowym)*\n"
                    "`!lock` - Blokuje Twój prywatny kanał głosowy.\n"
                    "`!unlock` - Odblokowuje Twój prywatny kanał głosowy.\n"
                    "`!mute @użytkownik` - Wycisza użytkownika na Twoim kanale.\n"
                    "`!unmute @użytkownik` - Przywraca głos użytkownikowi na Twoim kanale.\n"
                    "`!kick @użytkownik` - Wyrzuca użytkownika z Twojego kanału głosowego.\n"
                    "\n**Komendy dla Moderatorów/Administratorów:**\n"
                    "*(Wymagane uprawnienia podane w nawiasach)*\n"
                    "`!rola` - Ustawia domyślną rolę dla nowych członków. (`Zarządzanie Rolami`)\n"
                    "`!ustawkanal <typ> <kanał/ID>` - Ustawia kanał dla powitań/pożegnań (UWAGA: Obecnie hardcode'owane w kodzie). (`Zarządzaj Serwerem`)\n"
                    "`!zaproreset [użytkownik]`` - Resetuje statystyki zaproszeń. (`Zarządzaj Serwerem`)\n"
                    "`!g` / `!giveaway` - Rozpoczyna losowanie. (`Zarządzaj Serwerem`)\n"
                    "`!link` - Włącza/wyłącza blokowanie linków na serwerze. (`Zarządzaj Serwerem`)\n"
                    "`!podmianka` - Podmienia tekst w nazwach kanałów/kategorii. (`Zarządzanie Kanałami`)\n"
                    "**System Biletowy (`!ticket`)**\n"
                    "`!ticket setup` - Konfiguruje system biletowy.\n"
                    "`!ticket panel` - Wysyła panel tworzenia biletów.\n"
                    "`!ticket config` - Pokazuje konfigurację biletów.\n"
                    "`!ticket addrole <@rola>` - Dodaje rolę do personelu wsparcia.\n"
                    "`!ticket removerole <@rola>` - Usuwa rolę z personelu wsparcia.\n"
                    "`!ticket reset` - Resetuje cały system biletowy.\n"
                    "`!ticket help` - Wyświetla pomoc dla systemu biletowego.\n"
                    "**System Listy Wspólnej:**\n"
                    "`!ustaw_liste_kanal <#kanał>` - Ustawia kanał dla listy wspólnej. (`Administrator`)\n"
                    "*(Automatyczne dodawanie: Wystarczy napisać w kanale listy!)*\n"
                    "`!lista_usun <tekst/numer>` - Usuwa element z listy. (`Administrator`)\n" # ZMIANA: Zaktualizowano opis uprawnień
                    "`!lista_dodaj_manualnie <tekst>` - Manualne dodawanie elementu (opcjonalne).\n"
                    "`!lista_pomoc` - Wyświetla pomoc dla komend listy.\n"
                    "\n**Inne Funkcje Bota:**\n"
                    f"Nowe kanały głosowe tworzone są automatycznie po wejściu na kanał 'join-to-create' (ID: `{JOIN_TO_CREATE_CHANNEL_ID}`).\n"
                    f"Wiadomości wysłane w kanale sugestii (ID: `{SUGGESTION_CHANNEL_ID}`) są automatycznie formatowane jako propozycje do głosowania."
                    ,
        color=discord.Color.purple()
    )
    await ctx.send(embed=embed)

@list_commands.error
async def list_commands_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.send("Nie masz wymaganych uprawnień (`Zarządzanie Wiadomościami`), aby użyć tej komendy.", ephemeral=True)
    elif isinstance(error, commands.NoPrivateMessage):
        await ctx.send("Tej komendy nie można używać w prywatnych wiadomościach.", ephemeral=True)
    else:
        await ctx.send(f"Wystąpił błąd: {error}", ephemeral=True)
        print(f"[Command Error] Błąd w komendzie !komendy: {type(error).__name__}: {error}")

# --- Uruchomienie bota ---
bot.run('MTQwNDEzNDAyMTk1NjUwNTcxMw.GhB0j-.yoMN4jUhJYjyYa4P0rjn_3XkbqovT4N29ZvMlQ') # PAMIĘTAJ O ZASTĄPIENIU TEGO NA SWÓJ TOKEN BOTa!
