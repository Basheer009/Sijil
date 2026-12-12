"""What Claude Code's settings mean, in plain words (3.15.1): what the ⓘ beside
each one opens. Pure data, no code.

A setting's own line stays one short sentence (`hint`, in
`claudeconf.CATALOGUE`); this is the rest: what it does, what Claude Code does
when nobody sets it (`default` - a switch's is in the catalogue), and for each
choice what it means, what is good about it and what is not. Short sentences and
everyday words: the reader may know neither Claude Code nor much English. The
facts are code.claude.com/docs/en/settings-reference.md's and model-config.md's
(2.1.340).
"""

from __future__ import annotations

from typing import Any


def _choice(label: str, what: str = "", good: str = "", bad: str = "") -> dict[str, str]:
    return {"label": label, "what": what, "good": good, "bad": bad}


_EFFORT = [
    _choice("Low", "Quick answers. For small, easy jobs.", "The fastest, and uses the least of your limit.",
            "Misses things on harder work."),
    _choice("Medium", "Everyday work. The newest models start here.", "A good balance.", "Checks its work less than High."),
    _choice("High", "For fixing bugs, and work that must be right.", "Tests more cases and checks itself more.",
            "Slower, and uses more of your limit."),
    _choice("Extra high", "For the hardest problems.", "Thinks the deepest.",
            "The slowest, and uses the most. Often no better on easy work."),
]

GUIDE: dict[str, dict[str, Any]] = {
    # ── context ─────────────────────────────────────────────────────────────
    "autoCompactWindow": {
        "default": "400K on most models",
        "about": "When a chat reaches this size, Claude replaces the older part with a short summary and carries on "
                 "(this is called compacting). Everything in the chat is sent again with every message, so a "
                 "longer chat uses up your limit faster. It can never be more than the model itself allows.",
        "choices": [
            _choice("100K - 200K", "Short memory.", "Uses the least of your limit.",
                    "Forgets details sooner, and stops to summarise more often."),
            _choice("300K - 500K", "The middle. Claude Code's own choice, 400K, is here.", "Right for most work.", ""),
            _choice("750K - 1M", "Long memory.", "Remembers almost the whole chat, word for word.",
                    "Long chats use a lot more of your limit."),
        ]},
    "autoCompactEnabled": {
        "about": "Compacting means replacing the older part of a long chat with a short summary.",
        "choices": [
            _choice("On", "It happens by itself at the context size.", "You never have to think about it.",
                    "Small details from early in the chat can be lost."),
            _choice("Off", "Only when you type /compact.", "Nothing is summarised unless you say so.",
                    "A chat that gets full stops until you do."),
        ]},
    "autoMemoryEnabled": {
        "about": "Claude writes short notes about a project, such as what you prefer, and reads them when a new session "
                 "starts. CLAUDE.md is read either way. You can read the notes in Sijil: Docs › Memory.",
        "choices": [
            _choice("On", "", "You do not have to explain the same things again.",
                    "Takes a little room in every chat, and an old note can mislead it."),
            _choice("Off", "Notes are not read or written.", "Every session starts clean.", "You repeat yourself."),
        ]},
    "includeGitInstructions": {
        "about": "At the start of a session Claude is told how to write commits and pull requests, which branch you are "
                 "on and which files have changed.",
        "choices": [
            _choice("On", "", "It knows your git state and writes proper commits.", "Takes a little room in every chat."),
            _choice("Off", "", "Saves that room. Good if you have commit rules of your own.",
                    "It has to look things up, or may not write commits the usual way."),
        ]},
    "disableBundledSkills": {
        "about": "Skills are ready-made instructions for a kind of job. Some come with Claude Code, such as /code-review. "
                 "Your own and your plugins' are not touched.",
        "choices": [
            _choice("On", "The built-in ones are gone.", "Saves some room in every chat.",
                    "You cannot use them, and Claude cannot either."),
            _choice("Off", "The built-in ones are there.", "", ""),
        ]},

    # ── model ───────────────────────────────────────────────────────────────
    "model": {
        "default": "the one for your plan",
        "about": "For new sessions. One that is open keeps its model; change that with /model.",
        "choices": [
            _choice("Opus", "For hard work.", "Strong on difficult problems.", "Uses your limit faster than Sonnet."),
            _choice("Sonnet", "For everyday coding.", "Good, and lighter on your limit.", "Weaker than Opus on hard problems."),
            _choice("Haiku", "For simple jobs.", "The fastest and cheapest.", "The weakest on hard problems."),
            _choice("Fable", "For the biggest, longest jobs.", "The most capable.",
                    "Uses the most. Some plans pay extra for it."),
            _choice("Opus to plan, Sonnet to work", "Opus in plan mode, then Sonnet does the work.",
                    "A strong plan at a lower cost.", "Only different if you use plan mode."),
        ]},
    "effortLevel": {
        "default": "each model's own",
        "about": "How hard Claude thinks before it answers. Set here, it is for every model in this project.",
        "choices": _EFFORT},
    "effort:": {
        "default": "the model's own",
        "about": "How hard this model thinks before it answers, in every project. It is the same setting as /effort in "
                 "Claude Code, which saves it for one model at a time.",
        "choices": _EFFORT},
    "window:": {
        "default": "same as Context size",
        "about": "Someone chose a size for this one model with /autocompact, so the Context size above does not change "
                 "it. Pick the default here to remove it."},
    "language": {
        "default": "not set",
        "about": "Not set, Claude usually answers in the language you write in. Type a language's name, such as arabic, "
                 "and it always answers in that one. It is also the language for speaking to Claude, and for session titles."},
    "outputStyle": {
        "default": "Normal",
        "about": "Only how it talks to you and works with you. It does not change which model answers.",
        "choices": [
            _choice("Normal", "Claude Code's standard way. No special style."),
            _choice("Concise", "Short answers, the result first.", "Less to read.", "Explains less, unless you ask."),
            _choice("Explanatory", "Does the work, and adds small “Insight” boxes saying why.",
                    "You learn about your code as it goes.", "Longer answers."),
            _choice("Learning", "Like Explanatory, but leaves small pieces of code for you to write, then waits.",
                    "You practise.", "Slower: it stops until you have written them."),
            _choice("Proactive", "Starts right away and decides small things itself.", "Fewer questions.",
                    "It may guess wrong. Permissions stay as they are."),
        ]},

    # ── permissions ─────────────────────────────────────────────────────────
    "permissions.defaultMode": {
        "default": "Auto, in a terminal",
        "about": "How a new session starts. In a session, Shift+Tab changes it.",
        "choices": [
            _choice("Auto", "Works without asking; a safety check looks at risky actions first. Only for Everywhere.",
                    "The fewest interruptions.", "You see fewer of its steps before they happen."),
            _choice("Ask before changes", "Reads freely, asks before it edits or runs things.", "The most control.",
                    "Many questions."),
            _choice("Edit files without asking", "Edits files freely, asks before most commands.",
                    "Good when you look at the changes yourself.", "Files change without a question."),
            _choice("Plan first", "Reads and writes a plan; edits nothing until you agree.", "No surprises.",
                    "One more step every time."),
            _choice("Refuse instead of asking", "Anything it would ask about is simply refused.",
                    "For scripts with nobody there.", "Not for everyday work: much will not run."),
        ]},

    # ── while it works ──────────────────────────────────────────────────────
    "fileCheckpointingEnabled": {
        "about": "Before Claude edits a file, Claude Code keeps a copy. /rewind brings it back.",
        "choices": [
            _choice("On", "", "You can undo Claude's edits.", "Only its edits: what a command did is not undone."),
            _choice("Off", "", "Uses a little less disk.", "/rewind cannot bring files back."),
        ]},
    "enableArtifact": {
        "about": "An artifact is a web page Claude makes and puts on claude.ai. It is private until you share it.",
        "choices": [
            _choice("On", "", "Reports, charts and small tools you can open in a browser.", "What is in the page leaves your computer."),
            _choice("Off", "", "Nothing is published.", "Claude cannot make these pages."),
        ]},
    "verbose": {
        "about": "Off, each command is one short line, and Ctrl+O shows the rest.",
        "choices": [
            _choice("On", "", "You see everything, useful when something goes wrong.", "A very long, busy screen."),
            _choice("Off", "", "Tidy.", ""),
        ]},
    "showThinkingSummaries": {
        "about": "When you press Ctrl+O, also show a summary of what Claude was thinking. It changes only what you see: "
                 "not the answers, and not the cost."},
    "promptSuggestionEnabled": {
        "about": "Grey text in the box you type in, guessing your next message. It only helps you type."},
    "awaySummaryEnabled": {
        "about": "Come back after a few minutes and one line tells you where the session was."},

    # ── how it looks ────────────────────────────────────────────────────────
    "theme": {
        "default": "Dark",
        "about": "“Colour-blind friendly” changes red and green to colours easier to tell apart. “The terminal's "
                 "colours” uses only the ones your terminal is set to."},
    "tui": {
        "default": "Claude Code decides",
        "about": "",
        "choices": [
            _choice("Full screen", "Takes over the whole window, like an app.", "No flicker.",
                    "The chat is not left in the terminal's own scroll."),
            _choice("Classic", "Prints into the terminal, like any command.", "You can scroll back with the terminal.", "May flicker."),
        ]},
    "editorMode": {
        "default": "Normal",
        "about": "Vim is an old editor's way of typing, with special keys. If you do not know it, keep Normal."},
    "preferredNotifChannel": {
        "default": "Automatic",
        "about": "How it tells you that it finished, or needs you.",
        "choices": [
            _choice("Automatic", "A desktop message in a few terminals (iTerm2, Ghostty, Kitty). In the usual Windows ones, nothing."),
            _choice("Ring the terminal's bell", "The terminal beeps or flashes.", "Works in any terminal.", ""),
            _choice("None", "Never."),
        ]},
    "showTurnDuration": {"about": "The small line after an answer, such as “Cooked for 1m 6s”."},
    "spinnerTipsEnabled": {"about": "Short tips about Claude Code while it works."},
    "prefersReducedMotion": {"about": "Calmer: fewer moving and flashing things in the terminal."},

    # ── housekeeping ────────────────────────────────────────────────────────
    "cleanupPeriodDays": {
        "default": "30 days",
        "about": "Claude Code deletes old chats by itself, without a message. Longer means you can /resume older ones, and "
                 "uses more disk. What Sijil has already filed stays."},
    "autoUpdatesChannel": {
        "default": "The latest",
        "about": "",
        "choices": [
            _choice("The latest", "New versions at once.", "New features first.", "Sometimes a new bug too."),
            _choice("Stable", "About a week behind.", "Skips versions with big problems.", "New features and models come later."),
        ]},
    "remoteControlAtStartup": {
        "about": "Lets you see and steer the sessions on this computer from claude.ai or your phone.",
        "choices": [
            _choice("On", "Every session connects when it starts.", "Nothing to remember.",
                    "Every session can be reached from your account."),
            _choice("Off", "Only when you type /remote-control.", "", ""),
        ]},
}

# The settings Sijil only shows: what each is, and how things are without it.
ABOUT: dict[str, tuple[str, str]] = {
    "hooks": ("Commands Claude Code runs by itself at set moments.", "none"),
    "permissions": ("What Claude may do without asking, must ask for, or may not do.", "Claude Code's own rules"),
    "env": ("Variables every session starts with.", "none"),
    "attribution": ("What it adds to commits and pull requests.", "commits and pull requests name Claude"),
    "includeCoAuthoredBy": ("Old: whether commits name Claude. `attribution` replaced it.", "on"),
    "modelSettings": ("What is saved for one model.", "none"),
    "effortLevel": ("Effort for older models. The newest ones do not read it from here.", "each model's own"),
    "statusLine": ("The command that draws the status line.", "none"),
    "extraKnownMarketplaces": ("Where plugins can come from.", "Anthropic's own"),
    "autoMode": ("What the safety check in Auto is told about your work.", "its own rules"),
    "sandbox": ("What commands may reach.", "off"),
    "voice": ("Speaking to Claude instead of typing.", "off"),
    "voiceEnabled": ("Speaking to Claude: the old name. `voice` replaced it.", "off"),
    "switchModelsOnFlag": ("Whether it changes model by itself when a safety check stops a message.",
                           "changes, and may ask first"),
    "enabledMcpjsonServers": ("The project's MCP servers you approved.", "it asks"),
    "enableAllProjectMcpServers": ("Approve every MCP server a project brings.", "it asks"),
    "fallbackModel": ("The model to use when yours is busy.", "none"),
    "apiKeyHelper": ("A command that fetches the API key.", "none"),
    "companyAnnouncements": ("Messages shown at the start of a session.", "none"),
    "agent": ("The agent every session starts as.", "none"),
    "skillListingBudgetFraction": ("How much of the chat the list of skills may take.", "Claude Code's own"),
}

# When a hook runs.
EVENTS = {
    "SessionStart": "When a session starts", "SessionEnd": "When a session ends",
    "UserPromptSubmit": "When you send a message", "PreToolUse": "Before Claude uses a tool",
    "PostToolUse": "After Claude uses a tool", "PostToolUseFailure": "When a tool fails",
    "PermissionRequest": "When Claude asks for permission", "Notification": "When Claude Code notifies you",
    "Stop": "Each time Claude finishes answering", "StopFailure": "When an answer ends in an error",
    "SubagentStart": "When a helper agent starts", "SubagentStop": "When a helper agent finishes",
    "PreCompact": "Before a chat is shortened", "PostCompact": "After a chat is shortened",
}
