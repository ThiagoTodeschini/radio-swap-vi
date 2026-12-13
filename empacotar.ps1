# Builds dist\RadioSwap (window + mod + ffmpeg). Usage: .\empacotar.ps1 -Python venv\Scripts\python.exe -Ffmpeg ffmpeg.exe -Out dist
param([string]$Python = "python", [Parameter(Mandatory)][string]$Ffmpeg, [string]$Out = "dist")
$ErrorActionPreference = "Stop"
Push-Location "$PSScriptRoot\mod"; cargo build --release --workspace; Pop-Location
Copy-Item "$PSScriptRoot\mod\target\release\RadioSwap.dll" "$PSScriptRoot\radioswap\"
& $Python -m PyInstaller --noconfirm --clean --windowed --name RadioSwap --distpath $Out --workpath "$env:TEMP\radioswap-build" --specpath "$env:TEMP\radioswap-build" `
  --add-data "$PSScriptRoot\radioswap\data;radioswap\data" --add-data "$PSScriptRoot\radioswap\RadioSwap.dll;radioswap" `
  --exclude-module numpy.f2py --exclude-module unittest "$PSScriptRoot\app.py"
if ($LASTEXITCODE) { throw "PyInstaller failed" }
New-Item -ItemType Directory -Force "$Out\RadioSwap\ffmpeg" | Out-Null
Copy-Item $Ffmpeg "$Out\RadioSwap\ffmpeg\ffmpeg.exe"
Copy-Item "$PSScriptRoot\LEIA-ME.txt", "$PSScriptRoot\LICENSE", "$PSScriptRoot\THIRD_PARTY_NOTICES.md" "$Out\RadioSwap\"
# The update file: the program and its own data, without ffmpeg and Python.
$u = "$env:TEMP\radioswap-update"; New-Item -ItemType Directory -Force "$u\_internal" | Out-Null
Copy-Item "$Out\RadioSwap\RadioSwap.exe", "$Out\RadioSwap\LEIA-ME.txt" $u -Force
Copy-Item "$Out\RadioSwap\_internal\radioswap" "$u\_internal\" -Recurse -Force
& $Python -c "import sys,os,zipfile as z; s,o=sys.argv[1:]; f=z.ZipFile(o,'w',z.ZIP_DEFLATED); [f.write(os.path.join(d,n), os.path.relpath(os.path.join(d,n),s).replace(os.sep,'/')) for d,_,ns in os.walk(s) for n in ns]; f.close()" $u "$Out\RadioSwap-update.zip"
