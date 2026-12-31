#!/bin/sh
# Double-click to open StrikeLab. The first time, it also sets everything up.
cd "$(dirname "$0")" || exit 1
PATH="$PATH:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin"
page=http://127.0.0.1:8771/

stop() {
    printf '\n%s\n' "$1"
    printf 'Press Return to close. '
    read -r _
    exit 1
}

if curl -s -o /dev/null -m 2 "$page"; then
    open "$page"
    exit
fi
command -v uv >/dev/null || stop "StrikeLab needs a free tool called uv. Follow the steps at https://docs.astral.sh/uv/getting-started/installation/ and open StrikeLab again."

echo "Getting StrikeLab ready. The first time takes a few minutes."
uv sync --quiet --locked --inexact &&
    uv sync --quiet --locked --project experiments/rtm &&
    .venv/bin/python -m strikelab.models ||
    stop "Setup did not finish. Check your internet connection and open StrikeLab again."
echo "Leave this window open while you use StrikeLab. Close it to stop."
.venv/bin/python -m strikelab.web || stop "StrikeLab stopped."
