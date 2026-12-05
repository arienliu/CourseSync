# Make data/vault: a clean Obsidian vault that shows the library, the reports, the wiki and my-work (D50, D51).
# The four folders are junctions (Windows "shortcut folders"): no copies, always up to date.
# Safe to run again: it never deletes or overwrites anything; it stops if something unexpected is in the way.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$data = Join-Path $root "data"
$vault = Join-Path $data "vault"

New-Item -ItemType Directory -Force $vault | Out-Null

# The user's assignment work (D51): one folder per course, with the wiki's short course names.
$work = Join-Path $data "my-work"
$wiki = Join-Path $data "wiki"
if (-not (Test-Path $wiki)) { throw "Missing $wiki - run CourseSync once first." }
foreach ($course in Get-ChildItem $wiki -Directory | Where-Object { -not $_.Name.StartsWith(".") }) {
    $folder = Join-Path $work $course.Name
    if (-not (Test-Path $folder)) { New-Item -ItemType Directory -Force $folder | Out-Null; Write-Output "made     data\my-work\$($course.Name)" }
}

# Same names as in data/, so the reports' links (../wiki/..., ../library/...) keep working.
foreach ($name in "library", "reports", "wiki", "my-work") {
    $target = Join-Path $data $name
    $link = Join-Path $vault $name
    if (-not (Test-Path $target)) { throw "Missing $target - run CourseSync once first." }
    $item = Get-Item $link -ErrorAction SilentlyContinue
    if ($null -eq $item) {
        New-Item -ItemType Junction -Path $link -Target $target | Out-Null
        Write-Output "made     vault\$name -> data\$name"
    } elseif ($item.LinkType -eq "Junction" -and (Resolve-Path @($item.Target)[0]).Path -eq (Resolve-Path $target).Path) {
        Write-Output "ok       vault\$name -> data\$name"
    } else {
        throw "vault\$name exists but is not a junction to data\$name - left as it is; please check it."
    }
}

# The user's own notes: the only folder in the vault that CourseSync never writes.
$notes = Join-Path $vault "my-notes"
if (-not (Test-Path $notes)) { New-Item -ItemType Directory $notes | Out-Null; Write-Output "made     vault\my-notes" }
else { Write-Output "ok       vault\my-notes" }

# Obsidian settings, only when the vault has none yet: renaming a file never rewrites links in
# other files (the wiki is Claude's), and new notes go to my-notes with normal Markdown links.
$settings = Join-Path $vault ".obsidian"
$app = Join-Path $settings "app.json"
if (-not (Test-Path $app)) {
    New-Item -ItemType Directory -Force $settings | Out-Null
    $json = '{"alwaysUpdateLinks": false, "newFileLocation": "folder", "newFileFolderPath": "my-notes", "attachmentFolderPath": "my-notes", "useMarkdownLinks": true, "newLinkFormat": "relative"}'
    [System.IO.File]::WriteAllText($app, $json)   # UTF-8 without BOM
    Write-Output "made     vault\.obsidian\app.json"
} else { Write-Output "ok       vault\.obsidian\app.json (kept as it is)" }

Write-Output "Open in Obsidian: Open folder as vault -> $vault"
