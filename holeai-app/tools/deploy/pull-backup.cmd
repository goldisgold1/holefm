@echo off
rem Daily copy of the VPS HoleAI backup to this PC (owner OK 2026-10-13). Scheduled as "HoleAI backup copy", 04:00.
"C:\Program Files\Git\bin\bash.exe" -c "cd '/c/Users/Administrator/Documents/New project/creator-chatbot' && bash tools/deploy/pull-backup.sh >> data/backups/vps/pull.log 2>&1"
