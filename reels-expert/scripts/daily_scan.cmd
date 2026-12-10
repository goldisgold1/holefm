@echo off
rem Daily funnel logging — scheduled as Windows task 'reels-daily' (09:00).
rem Runs sources refresh (oopsie + Fanvue tracking-links + Fanvue Insights NET) then the IG cadence
rem and appends today's cumulative snapshot. Logs to logs\daily_scan.log.
set PYTHONUTF8=1
cd /d "%~dp0.."
if not exist logs mkdir logs
echo ===== %date% %time% ===== >> logs\daily_scan.log
python core\funnel_scan.py --daily >> logs\daily_scan.log 2>&1
