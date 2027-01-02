# Installs the latest Indoor Trainer on Windows, for the current user only:
#
#   irm https://raw.githubusercontent.com/stepva/indoor-trainer/main/install.ps1 | iex
#
# Downloads the .zip from GitHub, compares its checksum, unpacks it to
# %LOCALAPPDATA%\Programs\Indoor Trainer and adds a Start menu shortcut.
# The app isn't signed. Windows mostly warns about that for browser downloads.
#
# Keep this file plain ASCII and working in Windows PowerShell 5.1. Use throw, not exit:
# exit would close the window of whoever pasted the command.

function Install-IndoorTrainer {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue' # the progress bar makes downloads many times slower
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $name = 'Indoor Trainer'
    $releaseUrl = 'https://api.github.com/repos/stepva/indoor-trainer/releases/latest'
    if ($env:INDOOR_TRAINER_RELEASE_URL) { $releaseUrl = $env:INDOOR_TRAINER_RELEASE_URL }

    try { $release = Invoke-RestMethod -Uri $releaseUrl -UseBasicParsing }
    catch { throw "Couldn't find a release on GitHub. Are you online? ($_)" }
    $asset = $release.assets | Where-Object { $_.name -like '*-windows.zip' } | Select-Object -First 1
    if (-not $asset) { throw 'The latest release has no Windows version yet.' }
    if (-not $asset.digest) { throw "The release has no checksum, so it can't be checked." }

    $programs = Join-Path $env:LOCALAPPDATA 'Programs'
    $app = Join-Path $programs $name
    $exe = Join-Path $app "$name.exe"
    $new = Join-Path $programs ".$name.installing"
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString())
    New-Item -ItemType Directory -Force -Path $programs, $tmp | Out-Null
    try {
        Write-Host "Downloading $name $($release.tag_name)..."
        $zip = Join-Path $tmp 'app.zip'
        Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zip -UseBasicParsing
        $hash = 'sha256:' + (Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash
        if ($hash -ne $asset.digest) { throw 'The download was damaged. Please try again.' }

        if (Get-Process -Name $name -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }) {
            throw "$name is open. Close it and run this again."
        }

        Write-Host "Installing to $app..."
        if (Test-Path -LiteralPath $new) { Remove-Item -LiteralPath $new -Recurse -Force }
        Expand-Archive -LiteralPath $zip -DestinationPath $new
        if (Test-Path -LiteralPath $app) { Remove-Item -LiteralPath $app -Recurse -Force }
        Move-Item -LiteralPath (Join-Path $new $name) -Destination $app

        $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut(
            (Join-Path ([Environment]::GetFolderPath('Programs')) "$name.lnk"))
        $shortcut.TargetPath = $exe
        $shortcut.WorkingDirectory = $env:USERPROFILE # not the app's folder, which updates replace
        $shortcut.Save()
    }
    finally {
        Remove-Item -LiteralPath $tmp, $new -Recurse -Force -ErrorAction SilentlyContinue
    }

    Write-Host "Done. You'll find $name in the Start menu."
    if (-not $env:INDOOR_TRAINER_NO_OPEN) { Start-Process -FilePath $exe -WorkingDirectory $env:USERPROFILE }
}

Install-IndoorTrainer
