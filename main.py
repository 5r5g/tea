        import discord
        from discord.ext import commands, tasks
        from datetime import datetime, timedelta
        import asyncio
        import sqlite3
        import os
        from typing import Optional, Dict, List, Tuple
        from dataclasses import dataclass
        from enum import Enum
        from keep_alive import keep_alive
        keep_alive()

        # ============================================
        # BOT INITIALIZATION
        # ============================================

        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        bot = commands.Bot(command_prefix='!', intents=intents)

        # ============================================
        # DATABASE SETUP
        # ============================================

        def init_database():
            """Initialize all database tables"""
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()

            # Player statistics table
            c.execute('''CREATE TABLE IF NOT EXISTS player_stats (
                user_id TEXT PRIMARY KEY,
                username TEXT,
                team_name TEXT,
                games_played INTEGER DEFAULT 0,
                total_points INTEGER DEFAULT 0,
                total_rebounds INTEGER DEFAULT 0,
                total_assists INTEGER DEFAULT 0,
                total_steals INTEGER DEFAULT 0,
                total_blocks INTEGER DEFAULT 0,
                wins INTEGER DEFAULT 0,
                losses INTEGER DEFAULT 0,
                mvp_awards INTEGER DEFAULT 0
            )''')

            # MVP voting table
            c.execute('''CREATE TABLE IF NOT EXISTS mvp_votes (
                week_id TEXT,
                voter_id TEXT,
                nominee_id TEXT,
                voted_at TIMESTAMP,
                PRIMARY KEY (week_id, voter_id)
            )''')

            # MVP nominations table
            c.execute('''CREATE TABLE IF NOT EXISTS mvp_nominations (
                week_id TEXT,
                nominee_id TEXT,
                nominator_id TEXT,
                reason TEXT,
                nominated_at TIMESTAMP
            )''')

            # Weekly winners table
            c.execute('''CREATE TABLE IF NOT EXISTS mvp_winners (
                week_id TEXT PRIMARY KEY,
                winner_id TEXT,
                vote_count INTEGER,
                week_start TEXT,
                week_end TEXT
            )''')

            # Active voting session
            c.execute('''CREATE TABLE IF NOT EXISTS active_voting (
                week_id TEXT PRIMARY KEY,
                is_active INTEGER,
                start_time TEXT,
                end_time TEXT
            )''')

            conn.commit()
            conn.close()

        # ============================================
        # TEAM CONFIGURATION
        # ============================================

        @dataclass
        class Team:
            name: str
            role_id: int
            color: int
            abbreviation: str

        TEAMS: Dict[str, Team] = {
            "Philadelphia 76ers": Team("Philadelphia 76ers", 1498422449044193319, 0x006BB6, "PHI"),
            "San Antonio Spurs": Team("San Antonio Spurs", 1498422449044193318, 0xC4CED4, "SAS"),
            "Denver Nuggets": Team("Denver Nuggets", 1498422449044193317, 0xFEC524, "DEN"),
            "Oklahoma City Thunder": Team("Oklahoma City Thunder", 1498422449044193313, 0x007AC1, "OKC"),
            "New York Knicks": Team("New York Knicks", 1498422449044193312, 0xF58426, "NYK")
        }

        FO_ROLE_ID = 1498422449044193320
        ADMIN_PERMISSION = discord.Permissions(administrator=True)

        # ============================================
        # DATA STRUCTURES
        # ============================================

        @dataclass
        class ScheduledGame:
            scheduled_time: datetime
            home_team: str
            away_team: str
            home_role_id: int
            away_role_id: int
            home_score: Optional[int] = None
            away_score: Optional[int] = None
            is_completed: bool = False
            notified_1h: bool = False
            notified_15m: bool = False

        @dataclass
        class PendingTrade:
            user1_id: int
            user2_id: int
            team1: str
            team2: str
            message: str
            initiator_id: int
            accepted_by: List[int]
            status: str

        # Global storage for active data
        scheduled_games: List[ScheduledGame] = []
        pending_trades: Dict[str, PendingTrade] = {}
        current_week_id: str = ""

        # ============================================
        # HELPER FUNCTIONS
        # ============================================

        def get_current_week_id() -> str:
            """Generate a week ID based on current date (YYYY-WW format)"""
            now = datetime.now()
            year, week, _ = now.isocalendar()
            return f"{year}-W{week:02d}"

        def get_user_team(member: discord.Member) -> Tuple[Optional[str], Optional[Team]]:
            """Get the team name and Team object for a given member"""
            for team_name, team in TEAMS.items():
                if team.role_id in [role.id for role in member.roles]:
                    return team_name, team
            return None, None

        def create_embed(
            title: str, 
            description: str, 
            color: int, 
            footer: str = None, 
            author: discord.Member = None,
            thumbnail_url: str = None
        ) -> discord.Embed:
            """Create a standardized, aesthetically pleasing embed"""
            embed = discord.Embed(
                title=title,
                description=description,
                color=color,
                timestamp=datetime.now()
            )

            if footer:
                embed.set_footer(text=f"Lost's Resort • {footer}")
            else:
                embed.set_footer(text="Lost's Resort")

            if author:
                embed.set_author(name=author.display_name, icon_url=author.display_avatar.url)

            if thumbnail_url:
                embed.set_thumbnail(url=thumbnail_url)

            embed.set_footer(text="Lost's Resort • Est. 2024")
            return embed

        def create_error_embed(error_message: str) -> discord.Embed:
            """Create a standardized error embed"""
            return create_embed("Error", error_message, 0xE74C3C)

        def create_success_embed(success_message: str) -> discord.Embed:
            """Create a standardized success embed"""
            return create_embed("Success", success_message, 0x2ECC71)

        # ============================================
        # STATISTICS MANAGEMENT
        # ============================================

        def update_player_stats(
            user_id: str, 
            username: str, 
            team_name: str,
            points: int = 0,
            rebounds: int = 0,
            assists: int = 0,
            steals: int = 0,
            blocks: int = 0,
            is_win: bool = False
        ) -> None:
            """Update a player's statistics in the database"""
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()

            c.execute('''INSERT OR REPLACE INTO player_stats 
                (user_id, username, team_name, games_played, total_points, total_rebounds, 
                 total_assists, total_steals, total_blocks, wins, losses)
                VALUES (
                    ?, ?,
                    ?,
                    COALESCE((SELECT games_played + 1 FROM player_stats WHERE user_id = ?), 1),
                    COALESCE((SELECT total_points + ? FROM player_stats WHERE user_id = ?), ?),
                    COALESCE((SELECT total_rebounds + ? FROM player_stats WHERE user_id = ?), ?),
                    COALESCE((SELECT total_assists + ? FROM player_stats WHERE user_id = ?), ?),
                    COALESCE((SELECT total_steals + ? FROM player_stats WHERE user_id = ?), ?),
                    COALESCE((SELECT total_blocks + ? FROM player_stats WHERE user_id = ?), ?),
                    COALESCE((SELECT wins + 1 FROM player_stats WHERE user_id = ?), 0),
                    COALESCE((SELECT losses + 1 FROM player_stats WHERE user_id = ?), 0)
                )''',
                (user_id, username, team_name, user_id, points, user_id, points,
                 rebounds, user_id, rebounds, assists, user_id, assists,
                 steals, user_id, steals, blocks, user_id, blocks,
                 user_id if is_win else None, user_id if not is_win else None))

            conn.commit()
            conn.close()

        def get_player_stats(user_id: str) -> Optional[Dict]:
            """Retrieve player statistics from database"""
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute("SELECT * FROM player_stats WHERE user_id = ?", (user_id,))
            result = c.fetchone()
            conn.close()

            if not result:
                return None

            return {
                "user_id": result[0],
                "username": result[1],
                "team_name": result[2],
                "games_played": result[3],
                "total_points": result[4],
                "total_rebounds": result[5],
                "total_assists": result[6],
                "total_steals": result[7],
                "total_blocks": result[8],
                "wins": result[9],
                "losses": result[10],
                "mvp_awards": result[11]
            }

        # ============================================
        # MVP VOTING SYSTEM
        # ============================================

        def is_voting_active() -> Tuple[bool, Optional[str]]:
            """Check if MVP voting is currently active"""
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute("SELECT week_id, is_active FROM active_voting WHERE is_active = 1")
            result = c.fetchone()
            conn.close()
            return (result is not None, result[0] if result else None)

        def start_voting_session(week_id: str) -> None:
            """Start a new MVP voting session"""
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute('''INSERT OR REPLACE INTO active_voting 
                (week_id, is_active, start_time, end_time) 
                VALUES (?, 1, ?, ?)''',
                (week_id, datetime.now().isoformat(), 
                 (datetime.now() + timedelta(days=7)).isoformat()))
            conn.commit()
            conn.close()

        def end_voting_session() -> None:
            """End the current MVP voting session"""
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute("UPDATE active_voting SET is_active = 0")
            conn.commit()
            conn.close()

        def has_user_voted(week_id: str, user_id: str) -> bool:
            """Check if a user has already voted this week"""
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute("SELECT 1 FROM mvp_votes WHERE week_id = ? AND voter_id = ?", 
                      (week_id, user_id))
            result = c.fetchone()
            conn.close()
            return result is not None

        def cast_vote(week_id: str, voter_id: str, nominee_id: str) -> None:
            """Record a vote for MVP"""
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute('''INSERT INTO mvp_votes (week_id, voter_id, nominee_id, voted_at) 
                         VALUES (?, ?, ?, ?)''',
                      (week_id, voter_id, nominee_id, datetime.now().isoformat()))
            conn.commit()
            conn.close()

        def get_vote_counts(week_id: str) -> List[Tuple[str, int]]:
            """Get current vote counts for all nominees"""
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute('''SELECT nominee_id, COUNT(*) as vote_count 
                         FROM mvp_votes 
                         WHERE week_id = ? 
                         GROUP BY nominee_id 
                         ORDER BY vote_count DESC''', (week_id,))
            results = c.fetchall()
            conn.close()
            return results

        def nominate_player(week_id: str, nominee_id: str, nominator_id: str, reason: str) -> None:
            """Nominate a player for MVP"""
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute('''INSERT INTO mvp_nominations 
                         (week_id, nominee_id, nominator_id, reason, nominated_at) 
                         VALUES (?, ?, ?, ?, ?)''',
                      (week_id, nominee_id, nominator_id, reason, datetime.now().isoformat()))
            conn.commit()
            conn.close()

        def get_nominations(week_id: str) -> List[Tuple[str, str, str]]:
            """Get all nominations for the current week"""
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute('''SELECT DISTINCT nominee_id, reason 
                         FROM mvp_nominations 
                         WHERE week_id = ?''', (week_id,))
            results = c.fetchall()
            conn.close()
            return results

        # ============================================
        # GAME NOTIFICATION SYSTEM
        # ============================================

        async def notify_team_members(
            bot: commands.Bot, 
            role_id: int, 
            embed: discord.Embed
        ) -> int:
            """Send a DM notification to all members with a specific role"""
            guild = bot.get_guild(int(os.getenv('GUILD_ID', '0')))
            if not guild:
                return 0

            role = guild.get_role(role_id)
            if not role:
                return 0

            success_count = 0
            for member in role.members:
                try:
                    await member.send(embed=embed)
                    success_count += 1
                    await asyncio.sleep(0.1)
                except discord.Forbidden:
                    pass
            return success_count

        async def check_and_notify_games(bot: commands.Bot) -> None:
            """Check all scheduled games and send notifications as needed"""
            now = datetime.now()
            games_to_remove = []

            for game in scheduled_games:
                time_diff_hours = (game.scheduled_time - now).total_seconds() / 3600

                # 1-hour notification
                if 0.9 <= time_diff_hours < 1.1 and not game.notified_1h:
                    embed = create_embed(
                        "Game Alert • 1 Hour Warning",
                        f"**Matchup:** {game.home_team} vs {game.away_team}\n"
                        f"**Time (EST):** {game.scheduled_time.strftime('%B %d at %I:%M %p')}\n\n"
                        "Please prepare for your upcoming match. Ensure your equipment is ready and you are available at game time.",
                        TEAMS.get(game.home_team, Team("", 0, 0x5865F2, "")).color
                    )
                    await notify_team_members(bot, game.home_role_id, embed)
                    await notify_team_members(bot, game.away_role_id, embed)
                    game.notified_1h = True

                # 15-minute notification
                elif 0.23 <= time_diff_hours < 0.27 and not game.notified_15m:
                    embed = create_embed(
                        "Game Alert • 15 Minutes",
                        f"**Matchup:** {game.home_team} vs {game.away_team}\n"
                        f"**Time (EST):** {game.scheduled_time.strftime('%I:%M %p')}\n\n"
                        "The game will begin shortly. Please gather in the designated voice channel.",
                        TEAMS.get(game.home_team, Team("", 0, 0x5865F2, "")).color
                    )
                    await notify_team_members(bot, game.home_role_id, embed)
                    await notify_team_members(bot, game.away_role_id, embed)
                    game.notified_15m = True

                # Game time
                elif time_diff_hours < 0 and not game.is_completed:
                    embed = create_embed(
                        "Game Alert • Starting Now",
                        f"**Matchup:** {game.home_team} vs {game.away_team}\n"
                        f"**Scheduled Time (EST):** {game.scheduled_time.strftime('%I:%M %p')}\n\n"
                        "Your match is starting now! Report to the court immediately.",
                        TEAMS.get(game.home_team, Team("", 0, 0x5865F2, "")).color
                    )
                    await notify_team_members(bot, game.home_role_id, embed)
                    await notify_team_members(bot, game.away_role_id, embed)
                    game.is_completed = True
                    games_to_remove.append(game)

            # Remove completed games
            for game in games_to_remove:
                scheduled_games.remove(game)

        # ============================================
        # BACKGROUND TASKS
        # ============================================

        @tasks.loop(minutes=1.0)
        async def game_notification_loop():
            """Background task to check game notifications every minute"""
            await bot.wait_until_ready()
            await check_and_notify_games(bot)

        @tasks.loop(hours=24.0)
        async def auto_voting_cycle():
            """Automatically start/end voting cycles weekly"""
            current_week = get_current_week_id()
            active, active_week = is_voting_active()

            # Check if we need to end voting (Sunday midnight)
            if datetime.now().weekday() == 6:  # Sunday
                if active:
                    await end_voting_and_announce_winner()

            # Check if we need to start voting (Monday midnight)
            elif datetime.now().weekday() == 0:  # Monday
                if not active:
                    start_voting_session(current_week)

        async def end_voting_and_announce_winner():
            """End voting, determine winner, and announce"""
            active, week_id = is_voting_active()
            if not active:
                return

            vote_counts = get_vote_counts(week_id)
            if not vote_counts:
                return

            winner_id, vote_count = vote_counts[0]
            end_voting_session()

            # Store winner
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute('''INSERT OR REPLACE INTO mvp_winners 
                         (week_id, winner_id, vote_count, week_start, week_end) 
                         VALUES (?, ?, ?, ?, ?)''',
                      (week_id, winner_id, vote_count, 
                       datetime.now().replace(hour=0, minute=0, second=0).isoformat(),
                       datetime.now().isoformat()))
            conn.commit()
            conn.close()

            # Update player's MVP awards count
            winner_stats = get_player_stats(winner_id)
            if winner_stats:
                conn = sqlite3.connect('losts_resort.db')
                c = conn.cursor()
                c.execute('''UPDATE player_stats 
                             SET mvp_awards = mvp_awards + 1 
                             WHERE user_id = ?''', (winner_id,))
                conn.commit()
                conn.close()

            # Announce winner in general channel (you'll need to set up the channel ID)
            # This requires a configured announcement channel ID in secrets

        # ============================================
        # COMMANDS
        # ============================================

        def is_admin():
            """Check if user has administrator permissions"""
            async def predicate(ctx):
                return ctx.author.guild_permissions.administrator
            return commands.check(predicate)

        # ---------- Help Command ----------

        @bot.command(name='lostsresort')
        async def help_command(ctx):
            """Display all available commands"""
            embed = discord.Embed(
                title="Lost's Resort Bot • Command Reference",
                description="A comprehensive bot for managing MyPark basketball competitions.\n\n"
                            "**Legend:** 🔒 = Administrators only | 👥 = All members",
                color=0x5865F2,
                timestamp=datetime.now()
            )

            embed.add_field(
                name="🏀 Game Management",
                value="`!setup [day] [time] [@home] [@away]` 🔒 - Schedule a game\n"
                      "`!games` - View upcoming scheduled games\n"
                      "`!report [home_score] [away_score]` 🔒 - Report game results",
                inline=False
            )

            embed.add_field(
                name="📊 Statistics",
                value="`!stats [@user]` - View player statistics\n"
                      "`!leaderboard [stat]` - View league leaderboards (points/rebounds/assists)",
                inline=False
            )

            embed.add_field(
                name="🏆 MVP Voting",
                value="`!mvp_start` 🔒 - Start weekly MVP voting\n"
                      "`!mvp_end` 🔒 - End voting and announce winner\n"
                      "`!nominate [@player] [reason]` - Nominate a player for MVP\n"
                      "`!vote [@player]` - Cast your MVP vote\n"
                      "`!mvp_status` - View current vote counts\n"
                      "`!mvp_history` - View past MVP winners",
                inline=False
            )

            embed.add_field(
                name="🔄 Trades",
                value="`!trade [@user1] [@user2] [message]` - Propose a trade\n"
                      "`!accept [trade_id]` - Accept a trade (FOs only)\n"
                      "`!decline [trade_id]` - Decline a trade (FOs only)",
                inline=False
            )

            embed.add_field(
                name="📢 Administration",
                value="`!dmall [message]` 🔒 - Announce to all members\n"
                      "`!postpone [game_number] [new_day] [new_time]` 🔒 - Reschedule a game\n"
                      "`!resetstats [@player]` 🔒 - Wipe a player's stats",
                inline=False
            )

            embed.add_field(
                name="ℹ️ Information",
                value="`!lostsresort` - Show this help menu\n"
                      "`!teams` - Display team information\n"
                      "`!ping` - Check bot latency",
                inline=False
            )

            embed.set_footer(text="Lost's Resort • For support, contact an administrator")
            embed.set_thumbnail(url=ctx.guild.icon.url if ctx.guild.icon else None)

            await ctx.send(embed=embed)

        # ---------- Game Setup Command ----------

        @bot.command(name='setup')
        @is_admin()
        async def setup_game(ctx, day: int, time_str: str, home: discord.Role, away: discord.Role):
            """
            Schedule a new game
            Usage: !setup [day number] [HH:MM] [@home_team_role] [@away_team_role]
            Example: !setup 15 19:30 @Philadelphia 76ers @New York Knicks
            """
            # Validate teams
            home_team = None
            away_team = None

            for team_name, team in TEAMS.items():
                if team.role_id == home.id:
                    home_team = team
                if team.role_id == away.id:
                    away_team = team

            if not home_team or not away_team:
                await ctx.send(embed=create_error_embed("Invalid team roles. Please use the correct team role mentions."))
                return

            # Parse time
            try:
                hour, minute = map(int, time_str.split(':'))
                now = datetime.now()
                scheduled_time = datetime(now.year, now.month, day, hour, minute)

                if scheduled_time < now:
                    # Move to next month if time has passed
                    if now.month == 12:
                        scheduled_time = scheduled_time.replace(year=now.year + 1, month=1)
                    else:
                        scheduled_time = scheduled_time.replace(month=now.month + 1)
            except (ValueError, IndexError):
                await ctx.send(embed=create_error_embed("Invalid time format. Please use HH:MM (24-hour format)."))
                return

            # Create and store game
            game = ScheduledGame(
                scheduled_time=scheduled_time,
                home_team=home_team.name,
                away_team=away_team.name,
                home_role_id=home_team.role_id,
                away_role_id=away_team.role_id
            )
            scheduled_games.append(game)

            # Send confirmation embed
            embed = create_embed(
                "Game Scheduled Successfully",
                f"**Matchup:** {home_team.name} vs {away_team.name}\n"
                f"**Date:** {scheduled_time.strftime('%B %d, %Y')}\n"
                f"**Time (EST):** {scheduled_time.strftime('%I:%M %p')}\n\n"
                f"Players will receive notifications 1 hour before, 15 minutes before, and at game time.",
                home_team.color,
                f"Scheduled by {ctx.author.display_name}",
                ctx.author
            )
            await ctx.send(embed=embed)

        # ---------- Games List Command ----------

        @bot.command(name='games')
        async def list_games(ctx):
            """Display all upcoming scheduled games"""
            if not scheduled_games:
                embed = create_embed(
                    "No Upcoming Games",
                    "There are currently no scheduled games. An administrator can schedule games using `!setup`.",
                    0x5865F2
                )
                await ctx.send(embed=embed)
                return

            description = ""
            for idx, game in enumerate(scheduled_games, 1):
                description += f"**{idx}.** {game.home_team} vs {game.away_team}\n"
                description += f"   📅 {game.scheduled_time.strftime('%B %d at %I:%M %p EST')}\n\n"

            embed = create_embed(
                f"Upcoming Games ({len(scheduled_games)})",
                description,
                0x5865F2,
                "All times are Eastern Standard Time (EST)"
            )
            await ctx.send(embed=embed)

        # ---------- Report Game Command ----------

        @bot.command(name='report')
        @is_admin()
        async def report_game(ctx, home_score: int, away_score: int):
            """
            Report results of a completed game
            Usage: !report [home_score] [away_score]
            """
            # Find the most recent incomplete game
            current_game = None
            for game in reversed(scheduled_games):
                if not game.is_completed:
                    current_game = game
                    break

            if not current_game:
                await ctx.send(embed=create_error_embed("No pending games to report. Please schedule a game first with `!setup`."))
                return

            current_game.home_score = home_score
            current_game.away_score = away_score
            current_game.is_completed = True

            # Determine winner
            home_won = home_score > away_score
            winner = current_game.home_team if home_won else current_game.away_team
            loser = current_game.away_team if home_won else current_game.home_team
            winner_score = max(home_score, away_score)
            loser_score = min(home_score, away_score)

            embed = create_embed(
                "Game Result Reported",
                f"**Final Score:**\n"
                f"{current_game.home_team}: {home_score}\n"
                f"{current_game.away_team}: {away_score}\n\n"
                f"**Winner:** {winner} ({winner_score}-{loser_score})\n\n"
                f"Statistics can now be updated using `!addstats`.",
                TEAMS.get(winner, Team("", 0, 0x2ECC71, "")).color,
                f"Reported by {ctx.author.display_name}",
                ctx.author
            )
            await ctx.send(embed=embed)

            # Remove from scheduled games
            scheduled_games.remove(current_game)

        # ---------- Player Stats Command ----------

        @bot.command(name='stats')
        async def show_stats(ctx, member: discord.Member = None):
            """
            Display player statistics
            Usage: !stats [@player] (omit for your own stats)
            """
            target = member or ctx.author
            stats = get_player_stats(str(target.id))

            if not stats or stats["games_played"] == 0:
                embed = create_embed(
                    "No Statistics Available",
                    f"{target.mention} has not played any recorded games yet.\n\n"
                    f"Once games are played and reported, statistics will appear here.",
                    0xFFA500,
                    "Stats require game results to be reported"
                )
                await ctx.send(embed=embed)
                return

            # Calculate averages
            games = stats["games_played"]
            ppg = stats["total_points"] / games if games > 0 else 0
            rpg = stats["total_rebounds"] / games if games > 0 else 0
            apg = stats["total_assists"] / games if games > 0 else 0
            spg = stats["total_steals"] / games if games > 0 else 0
            bpg = stats["total_blocks"] / games if games > 0 else 0
            win_pct = (stats["wins"] / games * 100) if games > 0 else 0

            # Get team color
            team_color = TEAMS.get(stats["team_name"], Team("", 0, 0x5865F2, "")).color

            embed = discord.Embed(
                title=f"Player Statistics • {stats['username']}",
                color=team_color,
                timestamp=datetime.now()
            )

            embed.add_field(
                name="📊 Basic Stats",
                value=f"**Team:** {stats['team_name']}\n"
                      f"**Games Played:** {games}\n"
                      f"**Record:** {stats['wins']}-{stats['losses']}\n"
                      f"**Win %:** {win_pct:.1f}%\n"
                      f"**MVP Awards:** {stats['mvp_awards']}",
                inline=True
            )

            embed.add_field(
                name="🏀 Per Game Averages",
                value=f"**Points:** {ppg:.1f}\n"
                      f"**Rebounds:** {rpg:.1f}\n"
                      f"**Assists:** {apg:.1f}\n"
                      f"**Steals:** {spg:.1f}\n"
                      f"**Blocks:** {bpg:.1f}",
                inline=True
            )

            embed.add_field(
                name="📈 Career Totals",
                value=f"**Total Points:** {stats['total_points']}\n"
                      f"**Total Rebounds:** {stats['total_rebounds']}\n"
                      f"**Total Assists:** {stats['total_assists']}\n"
                      f"**Total Steals:** {stats['total_steals']}\n"
                      f"**Total Blocks:** {stats['total_blocks']}",
                inline=True
            )

            embed.set_footer(text="Lost's Resort • Statistics are updated after each reported game")
            embed.set_thumbnail(url=target.display_avatar.url)
            embed.set_author(name=target.display_name, icon_url=target.display_avatar.url)

            await ctx.send(embed=embed)

        # ---------- Leaderboard Command ----------

        @bot.command(name='leaderboard')
        async def leaderboard(ctx, stat: str = "points"):
            """
            Display league leaderboards
            Usage: !leaderboard [points|rebounds|assists|steals|blocks|mvp]
            """
            valid_stats = {
                "points": "total_points",
                "rebounds": "total_rebounds", 
                "assists": "total_assists",
                "steals": "total_steals",
                "blocks": "total_blocks",
                "mvp": "mvp_awards"
            }

            if stat.lower() not in valid_stats:
                await ctx.send(embed=create_error_embed(
                    f"Invalid statistic. Choose from: {', '.join(valid_stats.keys())}"
                ))
                return

            db_stat = valid_stats[stat.lower()]

            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute(f'''SELECT username, team_name, {db_stat}, games_played 
                          FROM player_stats 
                          WHERE games_played > 0 
                          ORDER BY {db_stat} DESC 
                          LIMIT 10''')
            results = c.fetchall()
            conn.close()

            if not results:
                await ctx.send(embed=create_embed(
                    "No Data Available",
                    "Not enough statistics have been recorded for a leaderboard yet.",
                    0xFFA500
                ))
                return

            description = ""
            medals = ["🥇", "🥈", "🥉"]
            for idx, (username, team_name, total, games) in enumerate(results, 1):
                medal = medals[idx-1] if idx <= 3 else f"{idx}."
                avg = total / games if games > 0 else 0

                if stat.lower() == "points":
                    display = f"{total} total ({(avg):.1f} PPG)"
                elif stat.lower() == "mvp":
                    display = f"{total} award(s)"
                else:
                    display = f"{total} total ({(avg):.1f} per game)"

                description += f"{medal} **{username}** - {team_name}\n"
                description += f"   `{display}`\n\n"

            stat_names = {
                "points": "Points",
                "rebounds": "Rebounds", 
                "assists": "Assists",
                "steals": "Steals",
                "blocks": "Blocks",
                "mvp": "MVP Awards"
            }

            embed = create_embed(
                f"🏆 Leaderboard • {stat_names[stat.lower()]}",
                description,
                0xF1C40F,
                "Top 10 players ranked by total statistics"
            )
            await ctx.send(embed=embed)

        # ---------- MVP: Start Voting ----------

        @bot.command(name='mvp_start')
        @is_admin()
        async def mvp_start(ctx):
            """Start the MVP voting period for the current week"""
            active, week_id = is_voting_active()

            if active:
                await ctx.send(embed=create_error_embed("Voting is already active for this week."))
                return

            week_id = get_current_week_id()
            start_voting_session(week_id)

            embed = create_embed(
                "🏆 MVP Voting • Now Open",
                f"**Week:** {week_id}\n\n"
                f"**How to nominate:** `!nominate @player [reason]`\n"
                f"**How to vote:** `!vote @player`\n"
                f"**Check status:** `!mvp_status`\n\n"
                f"Voting will close automatically on Sunday at midnight EST.\n"
                f"The winner will receive an MVP award on their statistics record.",
                0xF1C40F,
                f"Opened by {ctx.author.display_name}",
                ctx.author
            )
            await ctx.send(embed=embed)

        # ---------- MVP: End Voting ----------

        @bot.command(name='mvp_end')
        @is_admin()
        async def mvp_end(ctx):
            """End MVP voting and announce the winner"""
            active, week_id = is_voting_active()

            if not active:
                await ctx.send(embed=create_error_embed("No active voting session to end."))
                return

            vote_counts = get_vote_counts(week_id)

            if not vote_counts:
                await ctx.send(embed=create_error_embed("No votes were cast this week."))
                end_voting_session()
                return

            winner_id, vote_count = vote_counts[0]
            end_voting_session()

            # Store winner in database
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute('''INSERT OR REPLACE INTO mvp_winners 
                         (week_id, winner_id, vote_count, week_start, week_end) 
                         VALUES (?, ?, ?, ?, ?)''',
                      (week_id, winner_id, vote_count, 
                       datetime.now().replace(hour=0, minute=0, second=0).isoformat(),
                       datetime.now().isoformat()))
            conn.commit()
            conn.close()

            # Update player's MVP awards
            winner_stats = get_player_stats(winner_id)
            if winner_stats:
                conn = sqlite3.connect('losts_resort.db')
                c = conn.cursor()
                c.execute('''UPDATE player_stats 
                             SET mvp_awards = mvp_awards + 1 
                             WHERE user_id = ?''', (winner_id,))
                conn.commit()
                conn.close()

            # Get winner's team color
            winner_member = ctx.guild.get_member(int(winner_id))
            _, winner_team = get_user_team(winner_member) if winner_member else (None, None)
            team_color = winner_team.color if winner_team else 0xF1C40F

            embed = create_embed(
                "🏆 MVP Winner Announced!",
                f"**Week:** {week_id}\n\n"
                f"**Winner:** <@{winner_id}>\n"
                f"**Votes Received:** {vote_count}\n\n"
                f"Congratulations on being named this week's Most Valuable Player!",
                team_color,
                f"Voting closed by {ctx.author.display_name}",
                ctx.author
            )
            await ctx.send(embed=embed)

        # ---------- MVP: Nominate Player ----------

        @bot.command(name='nominate')
        async def nominate_player_cmd(ctx, member: discord.Member, *, reason: str):
            """
            Nominate a player for MVP
            Usage: !nominate @player [reason]
            """
            active, week_id = is_voting_active()

            if not active:
                await ctx.send(embed=create_error_embed("MVP voting is not currently active. An administrator must start it with `!mvp_start`."))
                return

            if member.bot:
                await ctx.send(embed=create_error_embed("Bots cannot be nominated for MVP."))
                return

            # Check if member is on a team
            team, _ = get_user_team(member)
            if not team:
                await ctx.send(embed=create_error_embed("This player is not on a team and cannot be nominated."))
                return

            nominate_player(week_id, str(member.id), str(ctx.author.id), reason)

            embed = create_embed(
                "MVP Nomination Submitted",
                f"**Nominee:** {member.mention}\n"
                f"**Nominated by:** {ctx.author.mention}\n"
                f"**Reason:** {reason}\n\n"
                f"This player has been added to the MVP ballot for this week.",
                TEAMS.get(team, Team("", 0, 0x2ECC71, "")).color,
                f"Week {week_id}",
                ctx.author
            )
            await ctx.send(embed=embed)

        # ---------- MVP: Vote ----------

        @bot.command(name='vote')
        async def vote_command(ctx, member: discord.Member):
            """
            Cast your MVP vote
            Usage: !vote @player
            """
            active, week_id = is_voting_active()

            if not active:
                await ctx.send(embed=create_error_embed("MVP voting is not currently active. An administrator must start it with `!mvp_start`."))
                return

            if member.bot:
                await ctx.send(embed=create_error_embed("You cannot vote for a bot."))
                return

            if member.id == ctx.author.id:
                await ctx.send(embed=create_error_embed("You cannot vote for yourself."))
                return

            if has_user_voted(week_id, str(ctx.author.id)):
                await ctx.send(embed=create_error_embed("You have already voted this week. Each member gets one vote per week."))
                return

            # Check if nominee has been nominated this week
            nominations = get_nominations(week_id)
            if not any(nom[0] == str(member.id) for nom in nominations):
                await ctx.send(embed=create_error_embed("This player has not been nominated for MVP this week. Anyone can nominate them with `!nominate @player [reason]`."))
                return

            cast_vote(week_id, str(ctx.author.id), str(member.id))

            # Get current vote totals
            vote_counts = get_vote_counts(week_id)
            current_leader = None
            if vote_counts:
                current_leader = f"<@{vote_counts[0][0]}> with {vote_counts[0][1]} votes"

            embed = create_embed(
                "Vote Cast Successfully",
                f"You voted for **{member.display_name}** as this week's MVP.\n\n"
                f"**Current Leader:** {current_leader if current_leader else 'No votes yet'}\n\n"
                f"Thank you for participating in the MVP voting process.",
                0x2ECC71,
                f"Week {week_id}",
                ctx.author
            )
            await ctx.send(embed=embed)

        # ---------- MVP: Status ----------

        @bot.command(name='mvp_status')
        async def mvp_status(ctx):
            """Check current MVP voting status"""
            active, week_id = is_voting_active()

            if not active:
                # Check if there's a recent winner
                conn = sqlite3.connect('losts_resort.db')
                c = conn.cursor()
                c.execute('''SELECT week_id, winner_id, vote_count 
                             FROM mvp_winners 
                             ORDER BY week_start DESC LIMIT 1''')
                last_winner = c.fetchone()
                conn.close()

                if last_winner:
                    embed = create_embed(
                        "No Active Voting",
                        f"The last MVP winner was **<@{last_winner[1]}>** for week {last_winner[0]} with {last_winner[2]} votes.\n\n"
                        f"Voting will open again next Monday. An administrator can also start it early with `!mvp_start`.",
                        0x5865F2
                    )
                else:
                    embed = create_embed(
                        "No Active Voting",
                        "MVP voting is not currently active. An administrator can start it with `!mvp_start`.",
                        0x5865F2
                    )
                await ctx.send(embed=embed)
                return

            vote_counts = get_vote_counts(week_id)
            nominations = get_nominations(week_id)

            if not nominations:
                embed = create_embed(
                    "MVP Voting Status • No Nominations Yet",
                    f"**Week:** {week_id}\n\n"
                    f"No players have been nominated yet. Be the first to nominate someone using `!nominate @player [reason]`.\n\n"
                    f"**Total votes cast:** {len(vote_counts)}",
                    0xF1C40F
                )
                await ctx.send(embed=embed)
                return

            # Build nominations list
            nom_list = ""
            for nominee_id, reason in nominations:
                nom_list += f"• <@{nominee_id}> - *{reason[:50]}*\n"

            # Build vote counts
            vote_list = ""
            for nominee_id, count in vote_counts:
                vote_list += f"• <@{nominee_id}>: {count} vote(s)\n"

            embed = discord.Embed(
                title="MVP Voting Status",
                description=f"**Week:** {week_id}\n**Status:** Active\n\n",
                color=0xF1C40F,
                timestamp=datetime.now()
            )

            embed.add_field(
                name="📋 Current Nominees",
                value=nom_list if nom_list else "No nominees yet",
                inline=False
            )

            embed.add_field(
                name="🗳️ Vote Counts",
                value=vote_list if vote_list else "No votes cast yet",
                inline=False
            )

            embed.add_field(
                name="ℹ️ Information",
                value=f"**Total votes cast:** {len(vote_counts)}\n"
                      f"**How to vote:** `!vote @player`\n"
                      f"**How to nominate:** `!nominate @player [reason]`",
                inline=False
            )

            embed.set_footer(text="Voting closes Sunday at midnight EST")
            await ctx.send(embed=embed)

        # ---------- MVP History ----------

        @bot.command(name='mvp_history')
        async def mvp_history(ctx):
            """Display past MVP winners"""
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute('''SELECT week_id, winner_id, vote_count 
                         FROM mvp_winners 
                         ORDER BY week_start DESC 
                         LIMIT 10''')
            winners = c.fetchall()
            conn.close()

            if not winners:
                embed = create_embed(
                    "No MVP History",
                    "No MVP winners have been recorded yet. Start voting with `!mvp_start`!",
                    0x5865F2
                )
                await ctx.send(embed=embed)
                return

            description = ""
            for week_id, winner_id, vote_count in winners:
                description += f"**{week_id}** → <@{winner_id}> ({vote_count} votes)\n"

            embed = create_embed(
                "🏆 MVP History • Past Winners",
                description,
                0xF1C40F,
                "Most recent winners shown first"
            )
            await ctx.send(embed=embed)

        # ---------- Trade Commands ----------

        @bot.command(name='trade')
        async def trade_command(ctx, user1: discord.Member, user2: discord.Member, *, optional_message: str = ""):
            """
            Propose a trade between two players
            Usage: !trade [@player1] [@player2] [optional message]
            """
            team1, team_info1 = get_user_team(user1)
            team2, team_info2 = get_user_team(user2)

            if not team1 or not team2:
                await ctx.send(embed=create_error_embed("Both players must be on teams to be traded."))
                return

            if user1.bot or user2.bot:
                await ctx.send(embed=create_error_embed("Bots cannot be part of trades."))
                return

            # Find FO members to notify
            fo_members = [m for m in ctx.guild.members if FO_ROLE_ID in [r.id for r in m.roles]]

            trade_id = f"{ctx.author.id}_{datetime.now().timestamp()}"
            pending_trades[trade_id] = PendingTrade(
                user1_id=user1.id,
                user2_id=user2.id,
                team1=team1,
                team2=team2,
                message=optional_message,
                initiator_id=ctx.author.id,
                accepted_by=[],
                status="pending"
            )

            # Create trade proposal embed
            embed = create_embed(
                "🔄 Trade Proposal • Awaiting Approval",
                f"**Trade Details:**\n"
                f"• {user1.mention} ←→ {user2.mention}\n"
                f"• {team1} ←→ {team2}\n\n"
                f"**Proposed by:** {ctx.author.mention}\n"
                f"**Message:** {optional_message if optional_message else 'No additional message'}\n\n"
                f"**Action Required:** Both Team Founding Owners must respond with:\n"
                f"`!accept {trade_id[:12]}` or `!decline {trade_id[:12]}`",
                team_info1.color if team_info1 else 0x5865F2,
                f"Trade ID: {trade_id[:12]}"
            )

            # Notify FOs and players
            recipients = fo_members + [user1, user2]
            for recipient in recipients:
                try:
                    await recipient.send(embed=embed)
                except discord.Forbidden:
                    pass

            confirm_embed = create_success_embed(
                f"Trade proposal sent to the FO of {team1} and {team2} for approval.\n"
                f"**Trade ID:** `{trade_id[:12]}`"
            )
            await ctx.send(embed=confirm_embed)

        @bot.command(name='accept')
        async def accept_trade(ctx, trade_id_short: str):
            """
            Accept a trade proposal (Team Founding Owners only)
            Usage: !accept [trade_id]
            """
            # Check if user is an FO
            if FO_ROLE_ID not in [role.id for role in ctx.author.roles]:
                await ctx.send(embed=create_error_embed("Only Team Founding Owners can accept trades."))
                return

            # Find matching trade
            matching_trade = None
            full_trade_id = None
            for tid, trade in pending_trades.items():
                if tid.startswith(trade_id_short):
                    matching_trade = trade
                    full_trade_id = tid
                    break

            if not matching_trade or matching_trade.status != "pending":
                await ctx.send(embed=create_error_embed("Invalid or expired trade ID."))
                return

            # Check if this FO represents one of the teams in the trade
            user_team, _ = get_user_team(ctx.author)
            if user_team not in [matching_trade.team1, matching_trade.team2]:
                await ctx.send(embed=create_error_embed("You can only accept trades that involve your team."))
                return

            # Record acceptance
            if ctx.author.id not in matching_trade.accepted_by:
                matching_trade.accepted_by.append(ctx.author.id)

            # Check if both teams' FOs have accepted
            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute("SELECT user_id FROM player_stats WHERE team_name = ?", (matching_trade.team1,))
            team1_players = [row[0] for row in c.fetchall()]
            c.execute("SELECT user_id FROM player_stats WHERE team_name = ?", (matching_trade.team2,))
            team2_players = [row[0] for row in c.fetchall()]
            conn.close()

            # For simplicity, check if at least one FO from each team accepted
            # In production, you'd track which FO represents which team
            team1_accepted = any(
                any(role.id == FO_ROLE_ID for role in ctx.guild.get_member(fo_id).roles) 
                and get_user_team(ctx.guild.get_member(fo_id))[0] == matching_trade.team1
                for fo_id in matching_trade.accepted_by
            ) if matching_trade.accepted_by else False

            team2_accepted = any(
                any(role.id == FO_ROLE_ID for role in ctx.guild.get_member(fo_id).roles) 
                and get_user_team(ctx.guild.get_member(fo_id))[0] == matching_trade.team2
                for fo_id in matching_trade.accepted_by
            ) if matching_trade.accepted_by else False

            if team1_accepted and team2_accepted:
                # Execute trade
                matching_trade.status = "accepted"

                # Get role objects
                team1_role = ctx.guild.get_role(TEAMS[matching_trade.team1].role_id)
                team2_role = ctx.guild.get_role(TEAMS[matching_trade.team2].role_id)
                user1 = ctx.guild.get_member(matching_trade.user1_id)
                user2 = ctx.guild.get_member(matching_trade.user2_id)

                if user1 and user2 and team1_role and team2_role:
                    await user1.remove_roles(team1_role)
                    await user1.add_roles(team2_role)
                    await user2.remove_roles(team2_role)
                    await user2.add_roles(team1_role)

                    # Update database
                    conn = sqlite3.connect('losts_resort.db')
                    c = conn.cursor()
                    c.execute("UPDATE player_stats SET team_name = ? WHERE user_id = ?", 
                              (matching_trade.team2, str(user1.id)))
                    c.execute("UPDATE player_stats SET team_name = ? WHERE user_id = ?", 
                              (matching_trade.team1, str(user2.id)))
                    conn.commit()
                    conn.close()

                completion_embed = create_embed(
                    "✅ Trade Completed",
                    f"**{user1.display_name if user1 else 'Player'}** has been traded to **{matching_trade.team2}**\n"
                    f"**{user2.display_name if user2 else 'Player'}** has been traded to **{matching_trade.team1}**\n\n"
                    f"Welcome to your new organizations!",
                    0x2ECC71,
                    "Trade finalized"
                )

                # Notify all parties
                for member_id in [matching_trade.user1_id, matching_trade.user2_id] + matching_trade.accepted_by:
                    member = ctx.guild.get_member(member_id)
                    if member:
                        try:
                            await member.send(embed=completion_embed)
                        except:
                            pass

                await ctx.send(embed=completion_embed)
                del pending_trades[full_trade_id]
            else:
                waiting_embed = create_embed(
                    "Trade Acceptance Recorded",
                    f"You have accepted the trade.\n\n"
                    f"**Status:** Waiting for the other team's FO to accept.\n"
                    f"**Trade ID:** `{trade_id_short}`",
                    0xFFA500,
                    f"Accepted by {ctx.author.display_name}"
                )
                await ctx.send(embed=waiting_embed)

        @bot.command(name='decline')
        async def decline_trade(ctx, trade_id_short: str):
            """
            Decline a trade proposal (Team Founding Owners only)
            Usage: !decline [trade_id]
            """
            if FO_ROLE_ID not in [role.id for role in ctx.author.roles]:
                await ctx.send(embed=create_error_embed("Only Team Founding Owners can decline trades."))
                return

            # Find matching trade
            matching_trade = None
            full_trade_id = None
            for tid, trade in pending_trades.items():
                if tid.startswith(trade_id_short):
                    matching_trade = trade
                    full_trade_id = tid
                    break

            if not matching_trade or matching_trade.status != "pending":
                await ctx.send(embed=create_error_embed("Invalid or expired trade ID."))
                return

            user_team, _ = get_user_team(ctx.author)
            if user_team not in [matching_trade.team1, matching_trade.team2]:
                await ctx.send(embed=create_error_embed("You can only decline trades that involve your team."))
                return

            matching_trade.status = "declined"

            decline_embed = create_embed(
                "❌ Trade Declined",
                f"The proposed trade between <@{matching_trade.user1_id}> ({matching_trade.team1}) "
                f"and <@{matching_trade.user2_id}> ({matching_trade.team2}) has been declined.\n\n"
                f**"Declined by:** {ctx.author.mention}",
                0xE74C3C,
                "Trade rejected"
            )

            # Notify both players
            for user_id in [matching_trade.user1_id, matching_trade.user2_id]:
                member = ctx.guild.get_member(user_id)
                if member:
                    try:
                        await member.send(embed=decline_embed)
                    except:
                        pass

            await ctx.send(embed=decline_embed)
            del pending_trades[full_trade_id]

        # ---------- Postpone Game ----------

        @bot.command(name='postpone')
        @is_admin()
        async def postpone_game(ctx, game_number: int, new_day: int, new_time: str):
            """
            Reschedule a postponed game
            Usage: !postpone [game_number] [new_day] [new_time]
            """
            if game_number < 1 or game_number > len(scheduled_games):
                await ctx.send(embed=create_error_embed(f"Invalid game number. Use `!games` to see valid numbers (1-{len(scheduled_games)})."))
                return

            game = scheduled_games[game_number - 1]

            try:
                hour, minute = map(int, new_time.split(':'))
                now = datetime.now()
                new_scheduled_time = datetime(now.year, now.month, new_day, hour, minute)

                if new_scheduled_time < now:
                    if now.month == 12:
                        new_scheduled_time = new_scheduled_time.replace(year=now.year + 1, month=1)
                    else:
                        new_scheduled_time = new_scheduled_time.replace(month=now.month + 1)
            except (ValueError, IndexError):
                await ctx.send(embed=create_error_embed("Invalid time format. Please use HH:MM (24-hour format)."))
                return

            old_time = game.scheduled_time
            game.scheduled_time = new_scheduled_time
            game.notified_1h = False
            game.notified_15m = False

            team_color = TEAMS.get(game.home_team, Team("", 0, 0x5865F2, "")).color

            embed = create_embed(
                "Game Postponed • Rescheduled",
                f"**Matchup:** {game.home_team} vs {game.away_team}\n\n"
                f"**Original Time (EST):** {old_time.strftime('%B %d at %I:%M %p')}\n"
                f"**New Time (EST):** {new_scheduled_time.strftime('%B %d at %I:%M %p')}\n\n"
                f"Please update your schedules accordingly. Notification timers have been reset.",
                team_color,
                f"Rescheduled by {ctx.author.display_name}",
                ctx.author
            )
            await ctx.send(embed=embed)

        # ---------- DM All Command ----------

        @bot.command(name='dmall')
        @is_admin()
        async def dm_all(ctx, *, message: str):
            """
            Send an announcement to all server members
            Usage: !dmall [message]
            """
            embed = create_embed(
                "Server Announcement",
                message,
                0x5865F2,
                "Official Lost's Resort Communication",
                ctx.author
            )
            embed.set_thumbnail(url=ctx.guild.icon.url if ctx.guild.icon else None)

            success_count = 0
            fail_count = 0

            for member in ctx.guild.members:
                if not member.bot:
                    try:
                        await member.send(embed=embed)
                        success_count += 1
                        await asyncio.sleep(0.3)
                    except discord.Forbidden:
                        fail_count += 1

            summary_embed = create_success_embed(
                f"**Announcement Broadcast Complete**\n\n"
                f"✓ Successfully delivered: {success_count} members\n"
                f"✗ Failed to deliver: {fail_count} members (likely DMs disabled)\n\n"
                f"**Message preview:** {message[:100]}..."
            )
            await ctx.send(embed=summary_embed)

        # ---------- Reset Stats Command ----------

        @bot.command(name='resetstats')
        @is_admin()
        async def reset_stats(ctx, member: discord.Member):
            """
            Reset a player's statistics (Admin only)
            Usage: !resetstats [@player]
            """
            stats = get_player_stats(str(member.id))

            if not stats:
                await ctx.send(embed=create_error_embed(f"{member.display_name} has no stats on record."))
                return

            conn = sqlite3.connect('losts_resort.db')
            c = conn.cursor()
            c.execute('''UPDATE player_stats SET
                games_played = 0,
                total_points = 0,
                total_rebounds = 0,
                total_assists = 0,
                total_steals = 0,
                total_blocks = 0,
                wins = 0,
                losses = 0,
                mvp_awards = 0
                WHERE user_id = ?''', (str(member.id),))
            conn.commit()
            conn.close()

            embed = create_embed(
                "Stats Reset",
                f"All statistics for {member.mention} have been wiped.\n\n"
                f"**Games Played:** 0\n"
                f"**Points / Rebounds / Assists / Steals / Blocks:** 0\n"
                f"**Wins / Losses:** 0 / 0\n"
                f"**MVP Awards:** 0",
                0xE74C3C,
                f"Reset by {ctx.author.display_name}",
                ctx.author
            )
            await ctx.send(embed=embed)

        # ---------- Teams Command ----------

        @bot.command(name='teams')
        async def list_teams(ctx):
            """Display all teams in the league"""
            description = ""
            for team_name, team in TEAMS.items():
                role_mention = f"<@&{team.role_id}>"
                description += f"**{team_name}** ({team.abbreviation}) • {role_mention}\n"

            embed = create_embed(
                "🏀 League Teams",
                description,
                0x5865F2,
                f"{len(TEAMS)} teams total"
            )
            await ctx.send(embed=embed)

        # ---------- Ping Command ----------

        @bot.command(name='ping')
        async def ping(ctx):
            """Check bot latency"""
            latency = round(bot.latency * 1000)
            embed = create_embed(
                "Pong! 🏓",
                f"Bot latency: **{latency}ms**\n"
                f"Status: {'🟢 Online' if latency < 200 else '🟡 Degraded' if latency < 500 else '🔴 Slow'}",
                0x2ECC71 if latency < 200 else 0xFFA500 if latency < 500 else 0xE74C3C
            )
            await ctx.send(embed=embed)

        # ============================================
        # BOT STARTUP
        # ============================================

        @bot.event
        async def on_ready():
            """Called when the bot successfully connects to Discord"""
            print(f"✓ Logged in as {bot.user.name}")
            print(f"✓ Bot ID: {bot.user.id}")
            print(f"✓ Connected to {len(bot.guilds)} guild(s)")

            for guild in bot.guilds:
                print(f"  → {guild.name} ({guild.id})")
                os.environ['GUILD_ID'] = str(guild.id)
                break

            init_database()
            print("✓ Database initialized")

            game_notification_loop.start()
            auto_voting_cycle.start()
            print("✓ Background tasks started")

            print("\n" + "="*50)
            print("Lost's Resort Bot is now online and ready!")
            print("="*50 + "\n")

        # ============================================
        # RUN THE BOT
        # ============================================

        if __name__ == "__main__":
            token = os.getenv('DISCORD_TOKEN')
            if not token:
                print("ERROR: DISCORD_TOKEN not found in Secrets!")
                print("Please add your bot token to Secrets in Replit.")
            else:
                bot.run(token)
