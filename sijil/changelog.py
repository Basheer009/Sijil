"""What changed in each version, for the "What's new" sheet.

Kept in Python rather than in a markdown file so the frontend gets it as data
in the bootstrap, and so the version it describes can never drift from
`__version__`. Newest first. A release shows once, on the first launch that
runs it, and stays readable from Settings and the search box afterwards.
"""

from __future__ import annotations

from typing import Any

from . import __version__

RELEASES: list[dict[str, Any]] = [
    {
        "version": "4.0.1",
        "date": "2027-01-02",
        "title": "Give to Claude: any todo, pictures too",
        "sections": [
            {"heading": "Give to Claude", "items": [
                "A todo in General can be given too: you choose the project Claude works in, and the todo stays where it is.",
                "A picture linked to the todo goes with it. Claude may read that picture and nothing else in Sijil's folder; "
                "take its line out of the words, and it is not sent.",
            ]},
            {"heading": "Fixed", "items": [
                "An answer that ended with a question to you stood at Claude needs you without its words, and kept one of the "
                "three places. It is shown now, and Go on… answers it.",
                "A notification with a long project name, or for a long command, was never shown.",
                "With Claude Code from npm, a terminal Sijil opened could end in a red error, \"running scripts is disabled\": "
                "Open Claude, Resume and Open in Claude work there now.",
            ]},
        ],
    },
    {
        "version": "4.0.0",
        "date": "2027-01-01",
        "title": "Give a todo to Claude",
        "sections": [
            {"heading": "Give to Claude", "items": [
                "A project's todo has a new button, and a line in its right-click menu: Give to Claude. Claude works on it in "
                "the background, in the project's folder, and its answer comes back under the todo. You see the words before "
                "they are sent, with the linked notes and answers, and can change them.",
                "Look only: Claude reads the project and changes nothing. Or Change files in a copy: in a git project it "
                "works in a copy of your last commit (a worktree), and the todo lists the files it changed. Your files stay as they "
                "are; Sijil never merges, commits or pushes.",
                "When it asks leave for a command, the todo says for which one; Answer in Claude opens the session where you "
                "say yes or no. Then tick the todo, write one more message, open the session in a terminal, keep the answer "
                "as a note, or throw it away.",
                "It goes on working while Sijil is closed, up to three at once, on your own Claude Code and your subscription.",
            ]},
            {"heading": "The day before, on Home", "items": [
                "Switched on here or in Settings › Thinking with you, Home opens with what you worked on the last day there "
                "was any. With Ask AI on, a few sentences over it, written once a day when you first open Home.",
            ]},
            {"heading": "Also", "items": [
                "A session in a worktree Claude Code made is filed, counted and shown under its project.",
                "Link an existing note to a todo from its right-click menu; its place on the row went to Give to Claude.",
                "Settings › Claude Code knows the effort Opus 5.6 and Sonnet 5.6 start at.",
            ]},
        ],
    },
    {
        "version": "3.21.0",
        "date": "2027-01-01",
        "title": "Sijil updates itself",
        "sections": [
            {"heading": "Update now", "items": [
                "When a newer Sijil is out, Tools › New version of Sijil has one button: Update now. Sijil downloads it, "
                "checks it against GitHub's own checksum and tries whether it starts on this computer. Then it copies your "
                "notebook, closes, and opens again as the new version with the same windows.",
                "If the new version does not start, the old one comes back by itself, with your notebook as it was "
                "before, and says what happened.",
                "Nothing is put in by itself: Sijil only looks for a newer version if you said yes to it, and only the "
                "button replaces anything. Installed with winget, Sijil still leaves it to winget.",
            ]},
            {"heading": "Lighter while Claude works", "items": [
                "The green dot of a working session pulses three times and then stays green. It pulsed without end, and "
                "had the whole window drawn 60 times a second for as long as Claude worked: a quarter of a processor core.",
            ]},
        ],
    },
    {
        "version": "3.20.1",
        "date": "2026-12-31",
        "title": "Far less reading from your disk, and the desktop app's sessions in their place",
        "sections": [
            {"heading": "Lighter while Claude works", "items": [
                "Keeping up with a running session reads only what was added to its log, and writes only what changed. "
                "With three long sessions at work it read about 100 MB every half minute; now it reads one or two.",
                "Home no longer counts every chart again behind its first page. While Claude works, the charts on "
                "Activity follow every few minutes instead of twice a minute.",
            ]},
            {"heading": "Sessions of Claude's desktop app", "items": [
                "A session you started without a folder, and gave one later, is filed under that folder - with what "
                "was said before. It made a project called scratch and a date; one it left behind is put right by itself.",
                "Sessions that never get a folder share one project: Claude desktop, no folder.",
                "They show the name they have in the desktop app, and so does a session you renamed with /rename.",
            ]},
            {"heading": "Also fixed", "items": [
                "An answer that kept growing shows when it ended, not when its first sentence came.",
                "A session's log that is in use at the moment of a sync is read by the next one, instead of losing the "
                "session's title.",
                "Moving a project also moves the note in a log that says a session was brought to that folder.",
            ]},
        ],
    },
    {
        "version": "3.20.0",
        "date": "2026-12-29",
        "title": "Token use: what your sessions cost, and what makes them heavy",
        "sections": [
            {"heading": "Token use", "items": [
                "Home has a third view, Tokens, and so has each project's first tab: how many tokens Claude used, by "
                "day, model, project and session, what the same work would cost on Anthropic's API, and how much Claude "
                "had in front of it at each step.",
                "What every session loads before you say a word, part by part: each CLAUDE.md, the memory, the skills, "
                "the agents, the MCP servers, the hooks, and Claude Code itself.",
                "What would make it lighter, in plain words, with roughly how much it could save and a button to the "
                "setting or the file it is about.",
                "Each answer is counted once, also when a conversation was copied or forked, and with the agents it "
                "started. The first time, older sessions are counted in the background while you work.",
                "A session's heading in Sessions says how many tokens it used.",
            ]},
            {"heading": "Also", "items": [
                "Claude Code's settings follow the files while they are open: a server you switch off with /mcp in a "
                "session shows here within seconds.",
                "claude-mem's notes about a project that was moved or renamed show in the project again, and Clean up "
                "leaves them alone.",
                "A file opened from the search box shows at once, before the list of every project's docs is read.",
                "The token sizes beside skills, agents and a long CLAUDE.md are measured on real sessions now. They "
                "were about a third too low.",
            ]},
        ],
    },
    {
        "version": "3.19.0",
        "date": "2026-12-25",
        "title": "Move a project, and take Claude's memory of it along",
        "sections": [
            {"heading": "Claude projects", "items": [
                "One page in Tools for what concerns your projects' folders: which ones Sijil reads, Move or copy, "
                "Clean up, and the projects left without a folder.",
                "Move a project to another folder, and its conversations, Claude's memory, its settings and prompts, "
                "and its project in Sijil go with it - so do the recent projects of Android Studio and the JetBrains "
                "editors. You see all of it first, and the files that mention the old path, to tick.",
                "Moved a folder yourself? Say where it is now, and everything points at the new place. If Sijil had "
                "started a second project for it, the two become one.",
                "Copy what Claude knows to another folder, to go on working from there. It can be taken back.",
            ]},
            {"heading": "Health check", "items": [
                "A tool that lists what is wrong in Claude Code's setup, and only that: settings it cannot read, MCP "
                "servers that cannot start, a memory it does not read to the end, a CLAUDE.md that is too long.",
            ]},
            {"heading": "Also", "items": [
                "The projects where Claude is open stay in sight in the sidebar; only the rest of the list scrolls.",
                "A Claude session can edit the notes it wrote, where it could only add to them. Your own notes are "
                "still never changed, and once you edit one of Claude's it can no longer replace the whole of it.",
            ]},
        ],
    },
    {
        "version": "3.18.0",
        "date": "2026-12-21",
        "title": "Home: what needs you, and where you stopped",
        "sections": [
            {"heading": "Home", "items": [
                "Home takes the Dashboard's place at the top of the sidebar. It answers one question across "
                "every project: what needs you now? A Claude session waiting for you, the sessions running, "
                "where you left off in each project you worked in lately, and your open todos.",
                "Pick up where you left off shows each project's last question, its open todos and the files "
                "git has not seen committed - and Resume opens Claude Code in that session again.",
                "The charts are Home's second view, Activity. Each project has its own numbers in its first "
                "tab, the one with no name; D opens it, and opens Home anywhere else.",
            ]},
            {"heading": "Claude, live", "items": [
                "Sessions keep up on their own: Sijil reads new turns every 30 seconds, quietly. Scrolled down, "
                "a button offers the new turns instead of moving what you read. Settings › Sessions turns it off.",
                "A session waiting on a permission question now says it needs you - in the sidebar, the "
                "header and on Home. It used to look idle.",
                "Notifications: when a session waits for you, and when a turn of a minute or more finishes. "
                "Not while that session's terminal is the window in front. One switch, on Home or in "
                "Settings › General.",
            ]},
            {"heading": "Reminders", "items": [
                "A todo can have a time to remind you: in an hour, this evening, tomorrow, or any day. "
                "A notification tells you when it comes, and it waits on Home under Needs you until it is done.",
            ]},
            {"heading": "Tidier", "items": [
                "Sijil makes no projects of its own any more: a project is a folder Claude Code worked in. "
                "The + buttons are gone.",
                "Sync, Tools and Settings are one row of icons at the foot of the sidebar again.",
                "Tools › Claude sessions & folders folds away the folders claude-mem and other tools make "
                "for themselves. Docs of every project left Tools: the search box finds them, and each "
                "project has its Docs tab.",
                "Settings › Sijil in Claude is called Sijil MCP.",
                "A note you edit moves to the top of its folder at once.",
            ]},
        ],
    },
    {
        "version": "3.17.0",
        "date": "2026-12-19",
        "title": "Tidier: less to look at, easier to find",
        "sections": [
            {"heading": "The sidebar", "items": [
                "Projects sort themselves: the ones with Claude open first, then this week's, then the rest "
                "behind one row. With a dozen projects or fewer it is one short list. Groups of your own "
                "(Settings › General) still come instead, if you use them.",
                "A project says whether Claude is working there or waiting for you.",
            ]},
            {"heading": "One search box", "items": [
                "Ctrl+K finds everything: projects and commands first, then your sessions, notes, todos, "
                "pictures and docs. Ctrl+Shift+F opens the same box for what is written only.",
            ]},
            {"heading": "Tools", "items": [
                "A page for the jobs you need now and then: which Claude folders Sijil reads, the docs of "
                "every project, Clean up, what changed in Claude Code's settings, backups, and whether there "
                "is a newer Sijil.",
            ]},
            {"heading": "A newer version", "items": [
                "Sijil can look once a day whether a newer version is out, and say so quietly in the sidebar. "
                "It asks you first, and does nothing until you say yes.",
            ]},
            {"heading": "Shorter menus, calmer pages", "items": [
                "Menus keep the few things used most, and each action is in one place. Text or Markdown, word "
                "wrap and line numbers are in the strip under a note.",
                "The page is lighter than the sidebar, with fewer lines, and small text is easier to read in "
                "both themes.",
                "The box that offers new screenshots is off until you switch it on, in Settings › Media.",
            ]},
            {"heading": "Gone, with nothing lost", "items": [
                "The Library: each of its files is a note now, in a folder called Library in General.",
                "Tabs inside Commands: each is a group now.",
                "A picture's title went to the start of its caption. Pictures are no longer pinned.",
                "Also gone: three AI extras (related by AI, linking todos, the summary of the day), the note "
                "bar you could rearrange, two todo filters, and some settings that now keep their usual value.",
                "A copy of your notebook from before this is in Tools › Backup & restore, marked pre-3.17.",
            ]},
        ],
    },
    {
        "version": "3.16.1",
        "date": "2026-12-13",
        "title": "Starts where Windows guards its ports",
        "sections": [
            {"heading": "Fixed", "items": [
                "On some computers Sijil stopped at launch with WinError 10013: Windows refused it a port "
                "for the small server its window talks to, on this computer only. Sijil now tries other "
                "ports before giving up.",
                "When no port can be had, or the server does not start, Sijil says so in plain words and "
                "what to try - usually allowing Sijil.exe in a firewall, antivirus or VPN - instead of "
                "an error report, or closing without a word.",
            ]},
        ],
    },
    {
        "version": "3.16.0",
        "date": "2026-12-11",
        "title": "Fewer buttons, and a careful clean-up",
        "sections": [
            {"heading": "Clean up", "items": [
                "One folder at a time. Look inside shows what Claude Code, claude-mem and Sijil still "
                "keep about a folder that is gone, each with a Preview: conversations, memory, the prompts "
                "typed there, claude-mem's notes, and what is in Sijil.",
                "Tick what should go, and only that is deleted. Nothing is ticked for you.",
            ]},
            {"heading": "Settings", "items": [
                "Claude Code's settings sit with the others now, under Claude Code. Open Settings from the "
                "sidebar for every project, or from a project's settings button for that one.",
                "Docs, Todos and claude-mem are no longer sections: there was nothing to set. The claude-mem "
                "tab is shown or hidden in Tabs, like any other.",
            ]},
            {"heading": "Simpler", "items": [
                "History is called Sessions.",
                "Remember, Important, Later and a response's Pin are gone, with their filters. What you had "
                "marked has a tag of the same name now: find it with the button beside the dates in Sessions, or "
                "by typing #important in the Notes search. Notes can still be pinned.",
                "A note is always kept in Sijil; it no longer opens or saves to a file on disk. Export still "
                "writes a copy. A note that was a file has taken that file's text, and the file is untouched.",
            ]},
            {"heading": "Fixed", "items": [
                "A project open in its own window shows new sessions as soon as any window syncs.",
                "Ctrl+A no longer selects everything behind a dialog.",
            ]},
        ],
    },
    {
        "version": "3.15.1",
        "date": "2026-12-09",
        "title": "Claude settings, explained",
        "sections": [
            {"heading": "Claude settings", "items": [
                "Each setting is one short line now. The \u24d8 beside it says the rest in plain words: "
                "what it does, what every choice means, and what is good and bad about it.",
                "Claude Code's default is shown in the list, and beside everything you changed, with Reset.",
                "Answer style has all of Claude Code's styles: Concise and Proactive were missing.",
                "Hooks are shown as sentences: when each runs, and what.",
            ]},
            {"heading": "Fixed", "items": [
                "Effort under Everywhere did nothing on the newest models: Claude Code keeps it for each "
                "model. It is a line per model now, the same setting as /effort.",
            ]},
        ],
    },
    {
        "version": "3.15.0",
        "date": "2026-12-09",
        "title": "Claude Code's settings, in one place",
        "sections": [
            {"heading": "Claude settings", "items": [
                "A project's \u22ef menu has Claude settings here: what Claude Code is set to in "
                "that project, each setting with what it does and where its value comes from. "
                "Pick Everywhere at the top for all of them at once.",
                "Context size: how long a conversation may grow before it is compacted, up to "
                "the whole 1M, for one project or for all.",
                "MCP servers: every one a project starts with - yours, the project's, those "
                "from plugins and from claude.ai - with a switch, so it takes no context where "
                "you do not need it. Everywhere shows which projects each is off in, and can "
                "switch it on or off in all of them.",
                "Plugins, skills and agents, on or off for one project, with about how many "
                "tokens each takes at the start of a session.",
                "A project's changes go into its own settings file, the one git leaves alone. "
                "Sijil changes only the settings it knows, one at a time, and keeps a copy "
                "of the file first; everything else in it is shown and left as it is.",
            ]},
            {"heading": "What changed", "items": [
                "While it is open, Sijil keeps every change to Claude Code's settings - yours, "
                "its own and the ones Claude Code makes by itself - with what it was before, "
                "and can put one back. Keys and passwords are never kept.",
            ]},
            {"heading": "Clean up", "items": [
                "Folders that were moved or deleted and that Claude Code or Sijil still "
                "remember, with what is kept about each. Pick the ones to let go: Claude Code "
                "forgets them, Sijil unlinks them, and your History stays.",
            ]},
        ],
    },
    {
        "version": "3.14.1",
        "date": "2026-12-09",
        "title": "Fixes: slow starts, windows coming back, Claude's colors",
        "sections": [
            {"heading": "Fixes", "items": [
                "Sijil no longer hangs while the internet is connecting - after the computer "
                "wakes up, or when a VPN starts. Windows looks for a proxy then, and Sijil's "
                "pages waited for it although they never leave this computer. Something that "
                "could not be read is asked for again quietly, instead of \"Failed to fetch\".",
                "Your project windows come back quietly: one that was on another desktop "
                "opens there, minimized, and you stay where you are.",
                "Where each window is - its desktop too - is remembered while it is open, not "
                "only when it closes, so a crash or a power cut no longer loses it.",
                "A terminal opened from Sijil - Run, or Open Claude - starts the way Windows "
                "itself would start it, with nothing inherited from whatever started Sijil. "
                "Claude could come up with no colors.",
            ]},
        ],
    },
    {
        "version": "3.14.0",
        "date": "2026-12-06",
        "title": "Open sessions in sight, and the new scratchpads",
        "sections": [
            {"heading": "Claude sessions", "items": [
                "A project with a Claude Code session open now stands out in the project "
                "list: its name in full strength and a dot after it, pulsing while Claude "
                "works. The collapsed list marks its badge the same way.",
                "The project's header says so too - Claude is open, or how many are, and "
                "whether one is working. Click it for the session's turns in History, or the "
                "Dashboard's list when there are several.",
            ]},
            {"heading": "Dashboard", "items": [
                "Opening or refreshing the Dashboard shows that it is reading, instead of "
                "the numbers from last time. If Claude's sessions are being read just then, "
                "it waits for them, so what it shows includes them.",
                "A sync that brings something new while the Dashboard is open updates it.",
            ]},
            {"heading": "Scratchpad", "items": [
                "Claude Code keeps new sessions' scratchpads in a new place "
                "(%TEMP%\\claude\\s\\<number>). Sijil finds them again, each filed under its "
                "own session and project - the ones from the last few days included.",
                "The Scratchpad tab opens much faster with many sessions.",
            ]},
            {"heading": "Fixes", "items": [
                "A terminal opened from Sijil - Run, or Open Claude - no longer inherits the "
                "marks of a Claude Code session that once started Sijil. Claude there could "
                "take itself for a sub-session and save no transcript (\"Transcript saving "
                "is off\").",
            ]},
        ],
    },
    {
        "version": "3.13.0",
        "date": "2026-11-29",
        "title": "Numbers, faster search, and Claude reading other projects",
        "sections": [
            {"heading": "Notes and todos", "items": [
                "Every note and todo shows its number (#12) - the one a Claude Code session "
                "uses when it says note:12. Click it on an open note to copy note:12.",
                "Type note 12, todo 7 or turn 3345 in Search Everywhere to open that one first.",
            ]},
            {"heading": "Searching", "items": [
                "Search Everywhere answers quickly while you type: the docs and memory on disk "
                "are no longer read again for every word, which kept Sijil busy and made what "
                "you opened from the search take its time to show.",
                "Folders named like a tool's output (report-out, test_out) are no longer read "
                "as a project's docs.",
                "The Todos, Commands and Scratchpad boxes follow the same rules as every other: "
                "each word anywhere, \"a phrase\" in quotes, -word to leave out.",
                "Settings › About explains what a search box understands, with examples.",
            ]},
            {"heading": "Claude using Sijil", "items": [
                "A Claude Code session can list, search and read any project's docs and its "
                "Claude memory (CLAUDE.md, the memory folder, rules, agents, commands and "
                "skills) - so you can say \"look at how we did this in the other project\".",
                "MCP has a section of its own in Settings, with a switch for each thing a "
                "session may do. A tool switched off is refused at once and is not offered to "
                "new sessions.",
            ]},
        ],
    },
    {
        "version": "3.12.1",
        "date": "2026-11-28",
        "title": "Each window on its own desktop",
        "sections": [
            {"heading": "Windows", "items": [
                "A project window left on another Windows virtual desktop opens on that "
                "desktop again next time, instead of on the one you started Sijil from. "
                "The main window still opens where you are.",
                "If that desktop has been closed since, the window opens beside the main one.",
            ]},
        ],
    },
    {
        "version": "3.12.0",
        "date": "2026-11-28",
        "title": "Your windows come back",
        "sections": [
            {"heading": "Windows", "items": [
                "Close Sijil with projects open in windows of their own, and the next launch "
                "opens them again, each where it was and the size it was. The main window "
                "comes back where it was too, maximized if it was.",
                "A window you close while the main window is still open stays closed next "
                "time. Closing the main window first, Quit Sijil, or Windows shutting down "
                "keeps them all.",
                "A window left on a screen that is no longer plugged in opens in the middle "
                "of the one you have.",
                "Closing several windows at the same moment, as Windows does when it shuts "
                "down, could make Sijil crash on its way out. It closes cleanly now.",
            ]},
            {"heading": "Claude using Sijil", "items": [
                "The MCP log (Settings › Claude sessions, or the palette) lists every call a "
                "Claude Code session made: which tool, what it asked, its folder and project, "
                "how long it took, and what it was told - or the error. The newest 300 are kept.",
            ]},
        ],
    },
    {
        "version": "3.11.1",
        "date": "2026-11-26",
        "title": "A small fix for Claude using Sijil",
        "sections": [
            {"heading": "Claude using Sijil", "items": [
                "SijilMCP answers the first message piped into it from Windows PowerShell, "
                "which starts with a byte-order mark - it used to say Parse error. Claude Code "
                "was never affected.",
                "The 2.6 page Sijil still served for comparison is gone.",
            ]},
        ],
    },
    {
        "version": "3.11.0",
        "date": "2026-11-26",
        "title": "Claude can use Sijil",
        "sections": [
            {"heading": "Claude using Sijil", "items": [
                "Connect in Settings › Claude sessions, and every Claude Code session can use "
                "Sijil through MCP: search and read your notes, todos and History in its project, "
                "see its latest sessions, write notes and add or finish todos. The project is "
                "the folder the session runs in.",
                "What Claude writes is marked as Claude's: its notes go in a From Claude folder, "
                "its todos say Claude. It can add to a note it wrote, never to one of yours.",
                "When a session writes something, Sijil says so, with Open - and the list on "
                "screen follows. Sijil has to be open, or in the tray, for a session to reach it.",
            ]},
            {"heading": "History", "items": [
                "History is in Claude sessions only: grouping by day is gone, with its settings "
                "(Open with every day folded, Keep pinned responses on top). A pinned turn stays "
                "in its session; the Pinned chip lists them. Every command is in sessions too.",
            ]},
            {"heading": "Dates", "items": [
                "Anything less than a day old says how old - 5h ago - instead of a time of day "
                "like 03:02. The Scratchpad shows the full date on hover, and lists its sessions "
                "by their newest file.",
            ]},
        ],
    },
    {
        "version": "3.10.0",
        "date": "2026-11-21",
        "title": "Sijil in the tray, syncing on its own",
        "sections": [
            {"heading": "Window", "items": [
                "Open Sijil while it is already open and the window you have comes back to the "
                "front - out of the taskbar or the tray - instead of a second Sijil.",
                "Keep Sijil running when its window closes (Settings › General): closing the "
                "window leaves Sijil in the tray, by the clock. Click its icon to open it "
                "again; right-click it to quit. The first close tells you where it went.",
            ]},
            {"heading": "Claude sessions", "items": [
                "Sync on its own (Settings › Claude sessions): every 5, 15 or 30 minutes, every "
                "hour or every 3 hours, counted from the last sync - also while Sijil is in "
                "the tray. Off unless you choose.",
            ]},
            {"heading": "Sidebar", "items": [
                "Only the list of projects scrolls: the Projects heading and the filter box stay "
                "in sight. The Library, when shown, scrolls in its own space above them.",
                "Groups of projects are a setting now (Settings › General), off unless you switch "
                "them on. Off, the sidebar is one list; groups you made come back as they were.",
            ]},
        ],
    },
    {
        "version": "3.9.0",
        "date": "2026-11-20",
        "title": "History keeps your place, a whole project exported, words suggested",
        "sections": [
            {"heading": "History", "items": [
                "Leave History for another tab and come back: it is where you were reading, "
                "not back at the top. New turns from Claude no longer move it either.",
                "What Claude did - its commands, agents and messages - is a folded line under "
                "every card that did something. Click it to open it.",
                "One button fewer on the toolbar: the clock button groups by day or session, and "
                "also lists only the turns that launched agents or sent messages. For the "
                "commands, Commands beside Turns lists them.",
            ]},
            {"heading": "Export", "items": [
                "Export this project… in the project's ⋯ asks what to take: notes (each its own "
                "file, in a folder per note folder, with their pictures), History (a file per "
                "Claude session), todos, commands and pictures - each with how many there are.",
            ]},
            {"heading": "Notes", "items": [
                "As you type, the note suggests the longer words it already has that start with "
                "the same three letters - a name, a term. Tab takes one; Enter is still a new "
                "line. Settings › Notes can switch it off.",
            ]},
            {"heading": "Fixed", "items": [
                "An app started from a terminal Sijil opened (Run, Open Claude) could fail with "
                "\"Failed to load Python DLL\" - Sijil's own settings leaked into it. Nothing "
                "Sijil starts carries them now.",
            ]},
        ],
    },
    {
        "version": "3.8.0",
        "date": "2026-11-16",
        "title": "Groups of projects, and Claude opened from a project",
        "sections": [
            {"heading": "Groups of projects", "items": [
                "Put projects in groups in the sidebar: the layers button beside Projects makes "
                "one, and you name it right there. Drag a project onto a group to put it in, or "
                "onto Projects to take it out. A project's right-click menu and Edit project do "
                "the same.",
                "A group folds. A folded group still shows the project you are in. Its menu "
                "renames it (or double-click it), moves it up or down, makes a new project in "
                "it, and removes it - the projects stay.",
                "Collapsed, the sidebar keeps the groups apart with a thin line.",
            ]},
            {"heading": "Open Claude", "items": [
                "A project's ⋯ opens Claude Code in the project's folder, in a terminal of its "
                "own. It names the model Claude will use there, read from Claude Code's own "
                "settings.",
                "Continue the last session (claude --continue), and Open Claude with each other "
                "model this project used in the last 60 days - Sonnet 5, say.",
                "Your own ways too: Settings › Claude sessions › More ways to open Claude takes "
                "a line such as --model sonnet --permission-mode plan. A project can keep its own.",
                "Resume in Claude, on a session in History and in a response's menu: that "
                "session again (claude --resume), in the folder it ran in.",
            ]},
            {"heading": "Library", "items": [
                "The Library is a setting now: Settings › General › Show the Library. It is off "
                "for a new notebook. A notebook with files in it keeps it on.",
            ]},
            {"heading": "Docs and Claude sessions", "items": [
                "Docs › Memory also lists the rules, agents, slash commands and skills in a "
                "project's .claude folder, each under its own heading - and General lists "
                "yours.",
                "Settings › Claude sessions says how long Claude Code keeps a session's log and "
                "scratchpad (30 days unless you changed it). After that, only what Sijil kept "
                "remains.",
            ]},
        ],
    },
    {
        "version": "3.7.0",
        "date": "2026-11-10",
        "title": "Commands worth running again, and Arabic that reads right in the editor",
        "sections": [
            {"heading": "History › Commands", "items": [
                "Commands now lists only what you could run again: builds, tests, starting the "
                "app, your project's own tools. Each command shows once, however often Claude ran "
                "it, with how many times and when last. It is shown as you would type it, without "
                "the cd, the | tail or the git commit around it. The folder it ran in is shown "
                "beside it.",
                "Left out: looking around (cat, grep, ls), git, moving files, processes, poking "
                "a phone, and the scripts Claude writes for the moment. A line above the list says "
                "how many. Every command, beside it, still shows them all.",
                "Most run or Latest. A long list shows the commands run twice or more, and the ones "
                "run only once are one click away.",
                "Explain on every command: AI says what it does, and you can ask more. Ask AI "
                "about it, Copy with its folder, and Save to Commands are there too.",
                "Never show, from a command's menu or a right-click: that command, or every "
                "command that starts the same way. Undo is in the toast.",
                "The Dashboard's most run commands are the same list.",
            ]},
            {"heading": "Settings › Commands", "items": [
                "What is left out is grouped by kind and explained in plain words. Your own "
                "additions are kept, under Added by you.",
            ]},
            {"heading": "Notes", "items": [
                "Arabic: each line now reads in its own direction. An Arabic line sits at the "
                "right, and the cursor and selection follow its letters. An English line next to "
                "it stays left to right, and a new line under Arabic starts at the right.",
                "Word wrap: pressing → at the end of a row moves the cursor to the start of the "
                "next row, before its first letter.",
            ]},
        ],
    },
    {
        "version": "3.6.1",
        "date": "2026-11-07",
        "title": "New scratchpads show again, and hidden commands read the whole line",
        "sections": [
            {"heading": "Scratchpad", "items": [
                "New scratchpads were missing: Claude Code now names their folders with a hash "
                "instead of the project's folder, and Sijil was looking for the name. It now finds "
                "the project through the session, so they are all listed again.",
            ]},
            {"heading": "Hidden commands", "items": [
                "A line is hidden only when every command in it is. Reading a file from the "
                "scratchpad, a loop of greps, and ls; echo; cat are now hidden. "
                "ls && rm x and grep y; sed -i z are no longer hidden, because only their first "
                "command was being checked.",
                "Writing a file is not looking around, so cat > file and scripts stay in sight. "
                "To hide cat > file as well, add cat > in Settings › Commands.",
            ]},
            {"heading": "History", "items": [
                "Back to top, once you have scrolled down.",
                "The expand and collapse button is remembered: it now sets Open long responses "
                "expanded, so long responses open the way you last chose.",
            ]},
        ],
    },
    {
        "version": "3.6.0",
        "date": "2026-11-03",
        "title": "Tabs for commands, the sessions open now, and the reading commands out of the way",
        "sections": [
            {"heading": "Commands", "items": [
                "Tabs: New tab names one - Deploy, Database, the phone app - and a command or a "
                "whole group moves there from its menu (Move to tab) or by dragging it onto the "
                "tab. Each tab shows how many commands it holds; Main has the rest. Double-click "
                "a tab to rename it; right-click to move or delete it - what was in it goes back "
                "to Main.",
                "The commands Claude runs only to look around - cat, cd, ls, grep, head, sed -n "
                "and the like - stay out of History's commands, a turn's steps and the "
                "Dashboard's most run. One click shows them again. Settings › Commands says "
                "which: add your own, remove any, or go back to the usual list.",
            ]},
            {"heading": "Dashboard", "items": [
                "Open now: the Claude sessions running on this machine, by name, with what each "
                "is about, its project, its model, and whether it is working or waiting for you. "
                "Click one for its turns; copy its name for messages between sessions.",
                "Models: which models answered, by turns - all time and the last 30 days.",
            ]},
            {"heading": "Faster", "items": [
                "Claude sessions & links opens in a fraction of a second (it took 9 s): it no "
                "longer reads the thousands of logs claude-mem's observer keeps, which are never "
                "filed.",
                "A project's Refresh reads only that project's folders (it read every log on "
                "the machine to keep one folder's: 8 s, now 0.1 s).",
            ]},
            {"heading": "Also", "items": [
                "Searching shows a small spinner in the search box, and in Search everywhere "
                "from the first key.",
                "Selecting text with Markdown in it - a list, bold, a heading - offers Copy text "
                "beside Copy: the words as they read, without the marks. Plain sentences keep "
                "one Copy.",
            ]},
        ],
    },
    {
        "version": "3.5.0",
        "date": "2026-10-29",
        "title": "Commands in groups, sessions together, and a lighter notebook",
        "sections": [
            {"heading": "Commands", "items": [
                "Groups: Build, Tests, the server - New group, drag a command onto a heading or "
                "another command, or Move to in its menu. A group folds, renames, moves up and "
                "down, and goes with or without its commands.",
                "History's Save to Commands (it was Keep it in Commands) files a command Claude "
                "ran straight into a group called From sessions - once; a second time says it "
                "is already there.",
                "Ask AI to pick… beside Suggested: say what you want - only the build commands, "
                "into Build; the ones that talk to the server - and AI ticks those, says why, "
                "and names the group. Nothing is added until you press Add.",
            ]},
            {"heading": "History", "items": [
                "Group by session (the button by the time range, or Settings): each Claude "
                "session's turns together under its title, when it started and how long it "
                "ran. Days fold as before; sessions fold on their own.",
                "Turns or Commands: Commands lists only the commands Claude ran - nothing "
                "else - with their output, in days or sessions, searchable, each leading back "
                "to its turn.",
                "Messages between sessions: what Claude sent another session (or an agent), "
                "where it went, and what came back - under What Claude did, and a filter for "
                "the turns that sent some. A message that opens a turn now says who sent it "
                "and what it said, instead of only that one came.",
            ]},
            {"heading": "Dashboard", "items": [
                "Most run commands: the ten Claude ran most, without the cd in front or the "
                "pipe after - copy one, or save it to the project's Commands.",
                "Latest notes shows more on request.",
            ]},
            {"heading": "A lighter notebook", "items": [
                "What Claude did - commands, their output, agents, messages - moved out of the "
                "notebook into a file of its own beside it (sijil-steps.db): the notebook went "
                "to about a third of its size, and so does every launch backup. Settings › Backups shows "
                "that file and can remove the output, or all of it; Settings › History can "
                "stop keeping output.",
            ]},
            {"heading": "Also", "items": [
                "A note in the list shows one line of its text, not two.",
                "History no longer asks for the same turn's steps over and over when many "
                "cards show them at once.",
            ]},
        ],
    },
    {
        "version": "3.4.0",
        "date": "2026-10-23",
        "title": "What Claude did in each turn, a session at a time",
        "sections": [
            {"heading": "History", "items": [
                "What Claude did: the commands it ran and the agents it launched, with each "
                "agent's report and the model that answered. Hidden until you ask - from a card's "
                "menu (What Claude did), the terminal button by the time range (show them under "
                "every card, or only the turns that ran commands or launched agents), or Open.",
                "A command from those steps goes into the Commands tab in one click; an agent's "
                "report copies out or becomes a note.",
                "Show this session (a card's menu, or the new button on its corner): one Claude "
                "session's turns, oldest first, under its title, dates, models and branch.",
                "The first launch reads every session log once more for these (about ten "
                "seconds). Claude Code deletes logs after 30 days, so older turns have none.",
            ]},
            {"heading": "Faster", "items": [
                "Reading Claude's sessions: a launch went from about four seconds to a fraction "
                "of one, and Claude sessions & links opens in seconds rather than most of a "
                "minute. A session log is reopened only when it changed, and claude-mem's own "
                "thousands of logs are no longer read and thrown away every time.",
            ]},
            {"heading": "Also", "items": [
                "Copying from Sijil shows in Windows' clipboard history (Win+V) again.",
                "This project's settings has its own button in the header, beside More.",
                "Commands: Ask AI about a command from its row, and Suggest - in the form, or "
                "Title and description by AI… in the menu - fills in a title and a description.",
            ]},
        ],
    },
    {
        "version": "3.3.0",
        "date": "2026-10-14",
        "title": "Ask about anything, a local model, and the whole scratchpad kept",
        "sections": [
            {"heading": "Ask AI", "items": [
                "Ask about this… on a response, a note, a Docs file, a command or a todo: a short "
                "summary, the summary in Arabic, what was delayed, what a command does - or any "
                "question you type. Ask more and it remembers the thread; keep an answer as a note.",
                "Create todos from this… (it was Find the todos in this) now also puts the list "
                "into a new note, so you can decide later which become todos.",
                "Link to related todos… reads a note or a response against the open todos here "
                "and offers the ones it is about, with why.",
                "Related, read by AI… - from the related list under a note, or the menus - looks "
                "at more of what the index finds and keeps what is really about the same thing, "
                "with a line on why.",
            ]},
            {"heading": "A local model", "items": [
                "Settings › Thinking with you › Who answers: your Claude Code, or a model in the "
                "Ollama app on this machine - pick it from the models Ollama has. Nothing leaves "
                "the computer.",
                "The AI log: every request - what was asked, the text sent, what came back, how "
                "long it took. From Settings or the palette.",
            ]},
            {"heading": "Scratchpad", "items": [
                "Keep keeps folders too: everything in them, every level. Keep everything on a "
                "session keeps all of its files and folders, not only the files at the top. A big "
                "folder asks first, saying how much it is.",
                "Keeping a kept folder again copies over only what changed (Update copy), and once "
                "Windows clears the original you can still open Sijil's copy, folder by folder.",
            ]},
            {"heading": "Todos", "items": [
                "The Todos tab follows the reading width, like the other tabs (the ↔ button).",
            ]},
        ],
    },
    {
        "version": "3.2.0",
        "date": "2026-10-14",
        "title": "Projects in colour, a calmer dark, and notes out as files",
        "sections": [
            {"heading": "Projects", "items": [
                "Eighteen colours instead of eight, and every project has its own: the ones that "
                "were all tan now take the palette in turn, and a new project starts with the "
                "colour used least. The ones you picked stay.",
                "The colour shows where you are, not only as a dot: a band along the top of the "
                "project, a wash under its name, the open tab and the selected row in a list.",
                "Commands, Media, Scratchpad and claude-mem start hidden - turn each on in "
                "Settings › Tabs, everywhere or for one project. Nothing in them is lost, and "
                "anything opened from a search or a toast still opens there. Switching claude-mem "
                "on shows its tab.",
            ]},
            {"heading": "Dark", "items": [
                "The dark theme is a warm graphite instead of espresso brown: lighter, with "
                "neutral greys, so the tan accent is the one warm thing on screen.",
            ]},
            {"heading": "Notes", "items": [
                "Export a copy… writes a note to a file you choose and leaves it here - Markdown "
                "as .md with its pictures copied beside it, text as .txt. From the note's ⋯ menu "
                "(or its bar), a right-click on a note, a folder (Export the folder…), or several "
                "notes selected with Ctrl+click.",
                "A Markdown list keeps its numbers, and an indented item reads indented.",
                "No margins at all: Settings › Notes › Margins › None puts the text right after "
                "the line numbers and runs it up to the scrollbar.",
            ]},
        ],
    },
    {
        "version": "3.1.0",
        "date": "2026-10-13",
        "title": "A Commands tab, and the whole scratchpad",
        "sections": [
            {"heading": "Commands", "items": [
                "A new tab, after Todos: the commands and scripts you run for a place. Save a "
                "command line (PowerShell, cmd or bash) or a file to run (.bat, .ps1, .sh, .exe…), "
                "each with the folder it runs in - empty is the project's own folder.",
                "Copy it, copy it with the folder, or Run it: a terminal window of its own opens and "
                "stays open. Sijil does not read what it prints.",
                "Suggestions from the project's own files - package.json scripts, Makefile targets, "
                "scripts at the top of a folder, commands in README, CLAUDE.md and docs. Add one to "
                "edit it, or Ignore it for good. Drag to reorder.",
            ]},
            {"heading": "Scratchpad", "items": [
                "A folder opens as a tree, to any depth: every file in Claude's scratchpads reads, "
                "opens, copies, shows in Explorer and keeps like one at the top.",
                "Selecting a folder says what it holds - everything under it, counted - and each "
                "session says how much is in it altogether.",
                "Right-click any row. The arrow keys walk into an open folder; K keeps a file.",
            ]},
            {"heading": "Notes", "items": [
                "Margins in Settings › Notes: Comfortable, Compact, or None - the text starting "
                "right after the line numbers.",
                "Related is stricter: something has to share a real part of the note's words, and "
                "each item says which words it shares.",
            ]},
            {"heading": "Projects", "items": [
                "Hide the tabs you do not use: Settings › Tabs, everywhere or for one project. "
                "Nothing in a hidden tab is deleted.",
                "A project follows its folder when you move or rename it. If you had given the "
                "project a name of your own, it keeps it, and its header offers the new one.",
                "The header says where a project's sessions come from, read from its folders each "
                "time - no stale \"Claude Code sessions from …\" left behind after a move.",
                "When the tabs do not fit, the bar scrolls and fades at its edge instead of "
                "pushing the search box out of the window.",
            ]},
            {"heading": "History", "items": [
                "Copying from a rendered answer copies Markdown: a list keeps its bullets, a "
                "heading its #, code its fences.",
            ]},
        ],
    },
    {
        "version": "3.0.0",
        "date": "2026-10-10",
        "title": "A new Sijil underneath, and notes the way you asked",
        "sections": [
            {"heading": "Notes", "items": [
                "A note is text - always open for writing, shown exactly as typed - unless you make "
                "it Markdown. Only a Markdown note has Read and Edit, and a double-click in Read edits "
                "it (switch that off in Settings and a double-click selects a word). Notes you wrote "
                "before stay Markdown only if they use it: headings, code, tables, links or pictures.",
                "Every note is in a folder. Unfiled is gone: a place's notes go to Scratch unless you "
                "put them elsewhere, and deleting a folder moves its notes there.",
                "Editing fills the pane - no margins - unless you turn that off in Settings.",
                "The note's bar is yours: Customize the bar… (in its ⋯ menu) chooses what sits on it; "
                "the rest stays in ⋯.",
                "Right-click a note in the list: flags, pin, copy, make or link a todo, Text or "
                "Markdown, move to a folder or a project, archive, delete. Right-click a folder too.",
                "Ctrl+click several notes, then Merge: they join into one, the others archived.",
                "Filters for where a note came from: from a response, a file on disk, or written here.",
                "Link to a todo… beside Make a todo from this - in a note and on a History card.",
                "A picture pasted into a text note makes it Markdown, so the picture shows.",
            ]},
            {"heading": "Todos", "items": [
                "A new todo has a details box from the start, under its title.",
                "Select several todos (Ctrl+click, Shift+click, or the square beside each) to copy "
                "them into a new note, convert them into one, mark them done or delete them - with Undo.",
                "Filters: from a response, has notes. Right-click any todo.",
            ]},
            {"heading": "History", "items": [
                "Responses is called History now: each card is a turn - what you asked and what "
                "Claude answered.",
                "Right-click any card for its actions, and select several to flag, move or delete.",
            ]},
            {"heading": "Settings", "items": [
                "Settings are in sections - General, Claude sessions, History, Docs, Notes, Todos, "
                "Media, Scratchpad, claude-mem, Thinking with you, Backups.",
                "Settings for one project: the switch at the top of Settings (or This project's "
                "settings… in a project's menu) changes the tab it opens on, its time range, reading "
                "width, paste target, the note editor and a few more for that project alone - each "
                "Same as everywhere until you change it.",
            ]},
            {"heading": "Thinking with you", "items": [
                "Under a note, related: what else in the notebook is about the same thing - notes, "
                "answers and open todos, from every project. Found in Sijil's own index.",
                "Ask Claude (off until you switch it on in Settings): Suggest a title for an untitled "
                "note, Find the todos in a note or a response, and What did I do? - a digest of the "
                "day or the week, kept as a note if you like. Each asks your own Claude Code "
                "(claude -p), with no tools, only when you choose it.",
            ]},
            {"heading": "Underneath", "items": [
                "The whole window is rebuilt - Svelte and TypeScript in place of one long script - so "
                "it can keep growing without breaking. Everything you had works as it did; anything "
                "that does not is a bug.",
                "The note editor is new too (CodeMirror 6): find and replace, go to line, line tools, "
                "zoom, word wrap and line numbers all carried over.",
                "Every menu stays inside the window.",
            ]},
        ],
    },
    {
        "version": "2.6.2",
        "date": "2026-10-10",
        "title": "Notes, a little quicker",
        "sections": [
            {"heading": "Notes", "items": [
                "N puts the cursor in the note's text. A title is optional.",
                "A note without a title is Untitled in the list, with its text underneath - "
                "not its first line passed off as a title.",
                "Archive and Delete are on the note's bar, beside Copy, instead of in the ⋯ menu. "
                "Open a file… left that menu too: it is the folder button above the list (Ctrl+O).",
                "A click on the empty part of the Notes or Scratchpad list puts the open note or "
                "file away.",
            ]},
            {"heading": "Fixed", "items": [
                "A long menu - the note's ⋯ - ran past the bottom of the window. Every menu now "
                "stays inside it, opening upwards when there is no room below, and scrolls when "
                "it is taller than the window.",
                "The claude-mem tab's name no longer breaks over two lines.",
            ]},
        ],
    },
    {
        "version": "2.6.1",
        "date": "2026-10-09",
        "title": "Fixes to 2.6",
        "sections": [
            {"heading": "Fixed", "items": [
                "Claude sessions & links: every folder can be switched on and off again - 2.6.0 "
                "locked all of them.",
                "Spelling suggestions show their words. WebView2 hands them over blank, so "
                "Sijil asks the Windows spell checker - the one it uses itself - for them.",
                "The claude-mem tab has the reading width, like Responses and Notes, and so "
                "does the Scratchpad.",
            ]},
            {"heading": "Scratchpad", "items": [
                "Every file at the top of a scratchpad is listed now - a spreadsheet, a PDF, an "
                "archive - with Open (in its own app), Keep and Show in Explorer. More code reads "
                "in place: .mjs, .css, .html, .tsx and others.",
                "Folders Claude made there are listed too, by name: Open the folder or Show in "
                "Explorer. Sijil still never reads below the top, and never copies a folder.",
            ]},
            {"heading": "claude-mem", "items": [
                "Two projects with the same folder name - webapp in two places, say - share "
                "one name in claude-mem. When they are two projects in Sijil, each now leaves "
                "out the other's sessions: the ones the other filed, or whose files are all in "
                "the other's folder. The tab says how many it set aside.",
            ]},
        ],
    },
    {
        "version": "2.6.0",
        "date": "2026-10-09",
        "title": "Sijil's own right-click menu, arrow keys, claude-mem",
        "sections": [
            {"heading": "Right-click", "items": [
                "Every right-click menu is Sijil's now, the same look as the picture menu: "
                "spelling suggestions, Cut, Copy, Paste and Select all, without More tools, "
                "Share or Print. In the note editor its Undo and Redo are the editor's own.",
            ]},
            {"heading": "Keys", "items": [
                "The arrow keys walk Notes, Docs and the Scratchpad: Up and Down step and open, "
                "Left goes to the folder and then folds it, Right unfolds and steps in, Enter "
                "folds a folder. The ring a click left behind no longer stays put.",
                "D opens the dashboard of the project you are in (in its own window too), "
                "Ctrl+D the one for every project.",
                "Tab in a note's title goes to its text, like Enter. Ctrl+A outside a box no "
                "longer selects the whole window.",
            ]},
            {"heading": "Notes", "items": [
                "A long line no longer jumps to a new wrap when the note grows past the window: "
                "the editor keeps room for its scrollbar.",
                "A space typed at the end of a new note's title is no longer eaten by the "
                "autosave, and a quick double click on New makes one note, not two.",
                "Line numbers sit beside the text of a markdown note instead of over it; Word "
                "wrap and Line numbers are in the note's ⋯ menu as well.",
                "Folders and Unfiled are ordered newest first, like the notes in them.",
                "A note or a todo moves to another project, or to General, from its ⋯ menu "
                "or the todo's Move button.",
            ]},
            {"heading": "Responses", "items": [
                "Open any response whole (the expand button on its card, or Open in ⋯): its "
                "prompt folded at the top, the answer rendered below, one scroll for both.",
            ]},
            {"heading": "Scratchpad", "items": [
                "Code is coloured by its language - Python, JavaScript, PowerShell, SQL and "
                "more - and a markdown file reads rendered, with Source beside it.",
            ]},
            {"heading": "Claude", "items": [
                "A claude-mem tab, if you use claude-mem: switch it on in Settings and each "
                "project shows the session summaries and observations claude-mem kept, newest "
                "first, searchable, read-only. Copy any of it into a note.",
                "Claude sessions & links lists every folder Claude Code was opened in, "
                "including those whose session logs it has already deleted, and names the "
                "project a folder will go into instead of saying \"A new project\".",
            ]},
        ],
    },
    {
        "version": "2.5.1",
        "date": "2026-10-07",
        "title": "One kind of note, and a Scratchpad tab",
        "sections": [
            {"heading": "Notes are one thing", "items": [
                "A pasted log is a note like any other now: same list, same toolbar, opens to "
                "read, E to edit. The Scratch folder is an ordinary folder - rename it, empty "
                "it, delete it.",
                "\"Clear older than N days\" is gone, and so is Keep: nothing clears your notes.",
                "Read as plain text, in a note's ⋯ menu, shows it exactly as typed instead of "
                "as markdown - for a log full of # and |. Your old scratch has it on.",
                "Paste with Ctrl+V and it becomes a note or a todo.",
            ]},
            {"heading": "The Scratchpad tab", "items": [
                "Claude's scratchpad files have a tab of their own in each project: the files at "
                "the top of its session scratchpads, by session, read in place - code with line "
                "numbers, pictures full size.",
                "Keep (or K) copies a file, as it is, into Sijil, so it is still there after "
                "Windows clears %TEMP%. Skip stops offering it. From the ⋯ menu a file can also "
                "go into a note or Media.",
            ]},
            {"heading": "Right-click a picture", "items": [
                "Sijil's own menu: Copy image, Copy path, Look at it, Open, Show in Explorer - "
                "on pictures in Media, notes, responses and the Scratchpad.",
            ]},
        ],
    },
    {
        "version": "2.5.0",
        "date": "2026-10-07",
        "title": "Scratch joins Notes, a Dashboard, and Claude's scratchpad",
        "sections": [
            {"heading": "Notes and Scratch are one tab", "items": [
                "Your scratch is in Notes now, as plain text pages in a Scratch folder of each "
                "project - nothing was lost, and a backup was taken before the move.",
                "Every note is written in the scratch editor: find and replace (Ctrl+F, Ctrl+H), "
                "go to line, sort and trim lines, move lines with Alt+arrows, wrap, text size. A "
                "markdown note still reads rendered; E edits it, Esc goes back to reading.",
                "A page can be plain text - never rendered as markdown - from its ⋯ menu. "
                "Any note can live in a file on disk (Save to a file…, or open one with Ctrl+O), "
                "and scratch pages get flags, pins, tags, folders and todo links like any note.",
                "Paste with Ctrl+V and choose Scratch: the page lands in Scratch. \"Keep\" moves a "
                "page out, and \"clear older than N days\" only ever touches that folder - "
                "skipping anything pinned, flagged or linked to a todo.",
            ]},
            {"heading": "A Dashboard", "items": [
                "D, or Dashboard at the top of the sidebar: this week against last, open todos "
                "by project, responses a day for a month, the hours you work, the projects "
                "that moved, the latest notes and pictures, and what you marked Important or "
                "Later. Show every project, General, or one.",
            ]},
            {"heading": "Claude's scratchpad", "items": [
                "Files Claude writes in a session's scratchpad sit in %TEMP%, which Windows "
                "clears. Each project's Notes tab now lists the ones at the top of its "
                "scratchpads: look at one, keep it (text as a note, a picture in Media), or skip "
                "it. Settings can keep them all automatically.",
            ]},
            {"heading": "Smaller things", "items": [
                "Right-click a picture: Copy path sits under Copy image, for handing the file to "
                "Claude Code.",
                "Search Everywhere finds pictures - by title, caption, file name or the prompt "
                "they were shown in.",
                "Settings can point the screenshot inbox at a folder of your choosing.",
                "Media remembers its tile size.",
            ]},
        ],
    },
    {
        "version": "2.4.1",
        "date": "2026-10-05",
        "title": "Look before you file, and whole prompts",
        "sections": [
            {"heading": "The screenshot inbox", "items": [
                "Click a new screenshot to see it large. Add it (Enter) or skip it (Del), and "
                "the arrows step to the next - a morning of captures sorted in one sitting. "
                "Skipping never touches the file; it just stops being offered.",
                "A screenshot already filed in another project is left out, and \"+ N filed "
                "elsewhere\" shows those too, each saying where it is. One filed here is never "
                "offered here.",
            ]},
            {"heading": "Whole prompts", "items": [
                "Click the two-line \"what you asked\" on a response to read all of it, line "
                "breaks and all; click again to fold it.",
                "Prompts were cut at 2,000 characters. They are kept whole now, and the next "
                "launch reads your sessions once more to bring back the rest of the long ones.",
            ]},
        ],
    },
    {
        "version": "2.4.0",
        "date": "2026-10-05",
        "title": "Media, a launch screen, and docs that fold",
        "sections": [
            {"heading": "Media: a tab for screenshots", "items": [
                "Every project (and General) has a Media tab. Press Ctrl+V with a screenshot on "
                "the clipboard - from any tab - and it lands there. Drop image files on it, or "
                "use Add images.",
                "The images you pasted into Claude Code prompts are filed too, each linked to the "
                "answer it got: the response card shows the picture under your question, and the "
                "picture opens the answer. The first launch reads your past sessions once for them.",
                "New screenshots from your Screenshots folder wait at the top of the tab - one "
                "click files them into the project.",
                "Open a picture for the viewer: arrows step, Z zooms, Ctrl+C copies the image "
                "itself, ready to paste into Claude. Give it a title and a caption, make a todo "
                "about it, start a note that shows it, or move it to another project.",
                "Paste a screenshot into a note and it shows there; a todo made from a picture "
                "carries a thumbnail of it.",
            ]},
            {"heading": "A launch screen", "items": [
                "Sijil opens on a launch screen while it reads the new Claude sessions, with how "
                "far it has got - and what it filed. \"Open now\" lets it finish in the "
                "background; Settings can turn the screen off.",
            ]},
            {"heading": "Docs fold by folder", "items": [
                "The Docs list is a tree: click a folder to fold it, and the button above the "
                "list folds or opens them all. Sijil remembers what you folded.",
            ]},
            {"heading": "Fixes", "items": [
                "A response whose prompt had a pasted image showed \"[Image: source: …]\" as "
                "what you asked. It shows your question now.",
                "The project menu's Claude folders opens on that project's folders; \"All "
                "folders\" is one click away. \"Responses from every project\" left the menu - "
                "Search Everywhere (Ctrl+Shift+F) does that job.",
            ]},
        ],
    },
    {
        "version": "2.3.0",
        "date": "2026-10-01",
        "title": "Wider reading, one Docs tab, one notes sidebar",
        "sections": [
            {"heading": "Reading width is yours", "items": [
                "Responses, notes, docs, memory and Library files read wider - and the arrows "
                "beside the search box set how wide: Narrow, Comfortable, Wide, the full window, "
                "or anything in between on the slider. Settings has it too.",
            ]},
            {"heading": "Docs and Memory are one tab", "items": [
                "A project's Docs tab holds both lists, with a Docs / Memory switch at the top of "
                "the file list. A project with no docs of its own opens on its memory.",
                "Searching it finds both, and shows the side that has matches.",
            ]},
            {"heading": "Notes: one sidebar", "items": [
                "Folders are headings in the note list now, not a second pane. Click one to fold "
                "it, double-click to rename, drop a note on it to move it, + makes a note inside it.",
                "All, Pinned, the three flags and Archived sit in a strip above the list.",
            ]},
            {"heading": "Windows", "items": [
                "A project open in its own window is left to that window: clicking it in the main "
                "window brings its window forward, and the sidebar marks it. \"Bring it back here\" "
                "closes that window.",
                "The title bar follows Sijil's theme - no black bar over the light theme.",
                "Right-click a misspelled word for suggestions again - in todos, notes and titles "
                "(the scratch editor and the search boxes have no spellcheck).",
                "The icon is the book alone, without the dark tile behind it.",
            ]},
        ],
    },
    {
        "version": "2.2.0",
        "date": "2026-09-29",
        "title": "Projects in their own windows, and one search for everything",
        "sections": [
            {"heading": "A window per project", "items": [
                "Open any project — or General — in a window of its own: the button on its row in "
                "the sidebar, Ctrl+click or middle-click the row, its ⋯ menu, or Ctrl+Shift+N.",
                "A project window is that project only: no sidebar, its own tabs, the same notebook "
                "behind it. Work in two projects side by side.",
                "Something from another project opens in that project's window.",
            ]},
            {"heading": "Search everywhere", "items": [
                "Ctrl+Shift+F from any tab: responses, notes, todos, scratch, the Library, and every "
                "project's docs and Claude memory, in one list with the best matches first.",
                "Enter goes straight to the item with its matches marked; Shift+Enter only peeks at a "
                "response. Tab narrows to one kind.",
                "Searches you open something from are kept, and shown when the box is empty.",
            ]},
            {"heading": "Responses", "items": [
                "Click a day to fold it; one button folds or unfolds every day. Each day says how "
                "many responses it holds.",
                "Pinned responses stay in their own day — the Pinned chip lists them. Settings can "
                "put them back on top.",
                "The Newest / Oldest / Longest menu is gone: newest first, best match while searching.",
            ]},
            {"heading": "Smaller things", "items": [
                "Ctrl+Tab and Ctrl+Shift+Tab walk the tabs, saving whatever you were typing.",
                "A paste saved from the paste sheet opens straight away, even when that tab already "
                "had something open.",
                "\"Synced just now\" ages by itself instead of saying \"just now\" forever.",
                "A new app icon.",
            ]},
        ],
    },
    {
        "version": "2.1.0",
        "date": "2026-09-27",
        "title": "A real scratch editor, a Library, and every project's files in tabs",
        "sections": [
            {"heading": "Scratch is an editor now", "items": [
                "Line numbers, word wrap (Alt+Z), a status bar with line, column and selection.",
                "Ctrl+F finds inside the scratch you are in — every match highlighted, counted, "
                "and Enter / F3 to step through. Ctrl+H replaces. Ctrl+Shift+F searches every scratch.",
                "Select a word (or double-click it) and every other place it appears lights up.",
                "Open any text file into scratch, or save a scratch to a file. A file-backed scratch "
                "is only a pointer: the text stays in the file, and deleting the file removes it here.",
                "Go to line (Ctrl+G), duplicate line (Ctrl+D), move lines (Alt+↑/↓), "
                "text size (Ctrl+= / Ctrl+-), and a few line tools — sort, trim, remove duplicates.",
            ]},
            {"heading": "Library", "items": [
                "Imported files and folders live in their own place under General, not as a project.",
                "The old notes folder is there already, as the folders and files it came from.",
                "Each file splits into sections on a separator you choose, such as ***.",
            ]},
            {"heading": "Projects", "items": [
                "Docs and Claude memory are tabs of their own, right after Responses.",
                "Each project reopens on the tab you left it on (Settings can change that).",
                "Open a project's folder from its ⋯ menu.",
                "The rail folds to an icon strip (Ctrl+B), and the inner lists fold away too.",
                "Everywhere is now called General — the place for things that belong to no project.",
            ]},
        ],
    },
    {
        "version": "2.0.0",
        "date": "2026-09-26",
        "title": "Sijil, rebuilt around who wrote what",
        "sections": [
            {"heading": "Split by author", "items": [
                "Responses are what Claude wrote: read-only, filed by session sync. Flag, pin, tag, move.",
                "Notes, todos and scratch are yours to edit.",
                "Remember, Important and Later are marks on a response, not lists.",
                "Select any text in a response to make it a note, a todo or scratch.",
                "Paste anywhere with Ctrl+V. Jump anywhere with Ctrl+K.",
            ]},
        ],
    },
]


def _key(version: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in version.split("."))
    except ValueError:
        return (0,)


def unseen(last_seen: str) -> list[dict[str, Any]]:
    """The releases newer than `last_seen` - all of them for a first launch."""
    floor = _key(last_seen) if last_seen else (0,)
    return [r for r in RELEASES if _key(r["version"]) > floor]


def current() -> str:
    return __version__
