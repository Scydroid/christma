import asyncio
from datetime import datetime, timezone
import discord
from discord.ext import commands
from config import MAX_TEAM_SIZE

TEAM_PREFIX = "NOEL UNIT"
_ENROL_LOCK = asyncio.Lock()

class EnrolView(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Enrol as Investigator", style=discord.ButtonStyle.success, emoji="🕯️", custom_id="noel:enrol:v1")
    async def enrol(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Role creation takes longer than Discord's 3-second reply window, and two clicks must not race.
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with _ENROL_LOCK:
            await self._enrol(interaction)

    async def _enrol(self, interaction):
        if interaction.user.bot:
            return await interaction.followup.send("Bot accounts cannot enrol.", ephemeral=True)
        if self.bot.test_mode or not self.bot.live_mode:
            return await interaction.followup.send("NOEL is in rehearsal (dry-run) mode. Enrolment is closed.", ephemeral=True)
        db = self.bot.db
        existing = db.one("SELECT team_id FROM participants WHERE user_id=?", (str(interaction.user.id),))
        if existing:
            team = db.one("SELECT name FROM teams WHERE id=?", (existing["team_id"],))
            if not db.one("SELECT 1 FROM team_members WHERE user_id=?", (str(interaction.user.id),)):
                # They left via /team leave: restore the original unit instead of stranding them.
                db.execute("INSERT INTO team_members(team_id,user_id,joined_at) VALUES(?,?,?)", (existing["team_id"], str(interaction.user.id), datetime.now(timezone.utc).isoformat()))
            return await interaction.followup.send(f"You are already enrolled in **{team['name']}**. Your place is secured.", ephemeral=True)
        state = db.one("SELECT status FROM event_state WHERE id=1")
        if not state or state["status"] not in ("active", "paused") or not db.setting("event_started_at"):
            return await interaction.followup.send("Enrolment is not open yet. Watch #noel-announcements.", ephemeral=True)
        # Auto-balance players across teams. New teams are created only when all existing teams reach capacity.
        teams = db.all("SELECT t.id,t.name,COUNT(p.user_id) AS n FROM teams t LEFT JOIN participants p ON p.team_id=t.id WHERE t.name LIKE ? GROUP BY t.id ORDER BY n,t.id", (TEAM_PREFIX+"%",))
        team = next((t for t in teams if t["n"] < MAX_TEAM_SIZE), None)
        if team is None:
            idx = len(teams) + 1
            name = f"{TEAM_PREFIX} {idx:02d}"
            cur = db.execute("INSERT INTO teams(name,owner_id,created_at) VALUES(?,?,?)", (name, str(interaction.user.id), datetime.now(timezone.utc).isoformat()))
            team_id = cur.lastrowid
        else:
            team_id, name = team["id"], team["name"]
        role_name = name
        role = discord.utils.get(interaction.guild.roles, name=role_name)
        try:
            if role is None:
                role = await interaction.guild.create_role(name=role_name, mentionable=False, reason="NOEL automatic team assignment")
            base_roles = [discord.utils.get(interaction.guild.roles, name=n) for n in ("SURVIVOR", "INVESTIGATOR")]
            if any(r is None for r in base_roles):
                return await interaction.followup.send("Event roles are not set up yet. Please alert NOEL staff.", ephemeral=True)
            await interaction.user.add_roles(*base_roles, role, reason="NOEL investigator enrolment")
        except discord.Forbidden:
            return await interaction.followup.send("I cannot assign your team role. Staff must move the bot role above the NOEL participant roles and grant Manage Roles.", ephemeral=True)
        stamp = datetime.now(timezone.utc).isoformat()
        db.execute("INSERT INTO participants(user_id,team_id,joined_at) VALUES(?,?,?)", (str(interaction.user.id), team_id, stamp))
        db.execute("DELETE FROM team_members WHERE user_id=?", (str(interaction.user.id),))
        db.execute("INSERT INTO team_members(team_id,user_id,joined_at) VALUES(?,?,?)", (team_id, str(interaction.user.id), stamp))
        db.audit(interaction.user.id, "participant_enrol", name, "Automatic balanced team assignment")
        await interaction.followup.send(f"**Enrolment confirmed.** You have been assigned to **{name}**. Check #survivors-lounge for your team introduction and briefing.", ephemeral=True)
        lounge = discord.utils.get(interaction.guild.text_channels, name="survivors-lounge")
        if lounge:
            member_rows = db.all("SELECT user_id FROM team_members WHERE team_id=? ORDER BY joined_at", (team_id,))
            roster = []
            for row in member_rows:
                member = interaction.guild.get_member(int(row["user_id"]))
                roster.append(member.mention if member else f"<@{row['user_id']}>")
            embed = discord.Embed(title=f"🕯️ INVESTIGATION UNIT · {name}", description=(f"Welcome {interaction.user.mention}. You have been assigned to **{name}**. Your unit is responsible for comparing evidence, testing theories, and coordinating cooperative missions.\n\n" f"**Current unit roster:**\n" + "\n".join(roster) + "\n\n**First steps:** read #noel-announcements, inspect released evidence, and use `/event progress` to see your objectives."), color=discord.Color.dark_teal())
            embed.set_footer(text="THE NOEL PROTOCOL · Bellwether Investigation")
            await lounge.send(embed=embed, allowed_mentions=discord.AllowedMentions(users=[interaction.user]))

class RegistrationCog(commands.Cog):
    def __init__(self, bot): self.bot=bot

async def setup(bot):
    await bot.add_cog(RegistrationCog(bot))
    bot.add_view(EnrolView(bot))
