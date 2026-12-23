# Downloads the competition data into data/raw/competition and installs our local score readers.
# Needs the Kaggle CLI 2.x (installed as a uv tool: ~/.local/bin/kaggle.exe) and a token in
# %USERPROFILE%\.kaggle\access_token, plus the competition rules accepted on the website.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$kaggle = Join-Path $env:USERPROFILE ".local\bin\kaggle.exe"
$raw = Join-Path $root "data\raw"
& $kaggle competitions download -c generalist-gaming-agent -p $raw
Expand-Archive (Join-Path $raw "generalist-gaming-agent.zip") -DestinationPath (Join-Path $raw "competition") -Force
Write-Host "Extracted. Now run in WSL: bash scripts/setup_wsl.sh  (installs env + local score readers)"
