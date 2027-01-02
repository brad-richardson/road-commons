#!/bin/bash
# one translator each; same flags as licpanel/run.sh
P=$(cd "$(dirname "$0")" && pwd)
ASK="Read BRIEF.md in this folder and do what it asks. Read and write only in this folder: write translation.json and notes.md here, and nothing anywhere else. Finish only when both files are complete."
case $1 in
astra) cd $P/astra && codex exec -m gpt-6.3-astra -c model_reasoning_effort=high -c sandbox_workspace_write.network_access=false -s workspace-write --skip-git-repo-check -C $P/astra "$ASK" > log.txt 2>&1 < /dev/null ;;
neon) cd $P/neon && agy --model gemini-4-neon-high --mode accept-edits --add-dir $P/neon --print-timeout 25m -p "$ASK Use only your tools for viewing and writing files. Do not run shell commands: they are not available here, and the run would stop." > log.txt 2>&1 < /dev/null ;;
esac
echo "exit $?"; date; ls -la $P/$1/translation.json $P/$1/notes.md
