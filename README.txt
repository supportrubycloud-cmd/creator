OrvixNodes User-Only Discord Bot

What it does:
- /create-user opens a form for customer email, panel username, first name, last name and Discord user ID.
- Creates only a Pterodactyl panel user through POST /api/application/users.
- Generates a temporary password.
- DMs the customer the panel URL, username, email and temporary password.
- The DM asks customers who want a server to create a support ticket in your Discord server.
- The DM footer says: Bot Made by Mehedi.

No server, node, allocation, nest or egg API is used.

Setup:
1. Put a newly generated Discord bot token in DISCORD_TOKEN.
2. Put a newly generated Pterodactyl Application API key in PTERO_API_KEY.
3. Keep PTERO_URL and ADMIN_ROLE_ID as supplied, unless your settings differ.
4. Install: pip install -r requirements.txt
5. Startup: python bot.py

The Pterodactyl API key needs permission to create users (POST /api/application/users).
Never share .env or publish it to GitHub.


ACTIVITY COMMAND
- /activity shows node count, total servers, total users, and estimated remaining node disk.
- It uses Application API GET endpoints for nodes, servers and users.
- The disk figure is an estimate (node configured disk capacity minus server disk limits), not live filesystem free space on the VPS.
- The Application API key needs read permissions for Nodes, Servers and Users.
- If this customised panel returns 404 for one of these endpoints, that field will show Unavailable and the error will be shown to the admin.
