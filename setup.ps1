$ErrorActionPreference = 'Stop'
python -m venv "$PSScriptRoot\.venv"
& "$PSScriptRoot\.venv\Scripts\python.exe" -m pip install -r "$PSScriptRoot\requirements.txt"
