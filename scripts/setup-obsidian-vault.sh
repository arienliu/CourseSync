#!/bin/bash
# macOS twin of setup-obsidian-vault.ps1 (M12, D80; NOT YET TESTED ON A MAC): make data/vault, a clean Obsidian vault
# that shows the library, the reports, the wiki and my-work (D50, D51).
# The four folders are symbolic links (the Mac's "shortcut folders"): no copies, always up to date.
# Safe to run again: it never deletes or overwrites anything; it stops if something unexpected is in the way.
#
#   bash scripts/setup-obsidian-vault.sh
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="$ROOT/data"
VAULT="$DATA/vault"
WIKI="$DATA/wiki"
[ -d "$WIKI" ] || { echo "Missing $WIKI - run CourseSync once first."; exit 1; }
mkdir -p "$VAULT"
# The user's assignment work (D51): one folder per course, with the wiki's short course names.
for course in "$WIKI"/*/; do
    [ -d "$course" ] || continue   # no course folder yet: the pattern stays as it is
    name="$(basename "$course")"
    case "$name" in .*) continue ;; esac
    if [ ! -e "$DATA/my-work/$name" ]; then mkdir -p "$DATA/my-work/$name"; echo "made     data/my-work/$name"; fi
done
# Same names as in data/, so the reports' links (../wiki/..., ../library/...) keep working.
for name in library reports wiki my-work; do
    target="$DATA/$name"
    link="$VAULT/$name"
    [ -d "$target" ] || { echo "Missing $target - run CourseSync once first."; exit 1; }
    if [ ! -e "$link" ] && [ ! -L "$link" ]; then
        ln -s "../$name" "$link"
        echo "made     vault/$name -> data/$name"
    elif [ -L "$link" ] && [ "$(cd "$link" && pwd -P)" = "$(cd "$target" && pwd -P)" ]; then
        echo "ok       vault/$name -> data/$name"
    else
        echo "vault/$name exists but is not a link to data/$name - left as it is; please check it."; exit 1
    fi
done
# The user's own notes: the only folder in the vault that CourseSync never writes.
if [ ! -e "$VAULT/my-notes" ]; then mkdir "$VAULT/my-notes"; echo "made     vault/my-notes"; else echo "ok       vault/my-notes"; fi

# Obsidian settings, only when the vault has none yet: renaming a file never rewrites links in
# other files (the wiki is Claude's), and new notes go to my-notes with normal Markdown links.
APP="$VAULT/.obsidian/app.json"
if [ ! -e "$APP" ]; then
    mkdir -p "$VAULT/.obsidian"
    printf '%s' '{"alwaysUpdateLinks": false, "newFileLocation": "folder", "newFileFolderPath": "my-notes", "attachmentFolderPath": "my-notes", "useMarkdownLinks": true, "newLinkFormat": "relative"}' > "$APP"
    echo "made     vault/.obsidian/app.json"
else
    echo "ok       vault/.obsidian/app.json (kept as it is)"
fi

echo "Open in Obsidian: Open folder as vault -> $VAULT"
