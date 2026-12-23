# Windows shortcut: runs scripts/run_official.sh inside WSL Ubuntu-24.04.
#   .\scripts\official.ps1 agents/random_agent.py off_line 1
#   .\scripts\official.ps1 agents/my_agent.py all
param([Parameter(Mandatory)][string]$Agent, [string]$Game = "official", [string]$Minutes = "")
$root = (Split-Path -Parent $PSScriptRoot) -replace '\\','/'
$wslRoot = "/mnt/" + $root.Substring(0,1).ToLower() + $root.Substring(2)
wsl.exe -d Ubuntu-24.04 -- bash -lc "cd '$wslRoot' && bash scripts/run_official.sh '$Agent' '$Game' '$Minutes'"
