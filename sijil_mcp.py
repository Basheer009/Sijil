"""Sijil's MCP server, run from source: `python sijil_mcp.py --data <folder>`.

A file of its own beside main.py, so `import sijil` works whatever folder
Claude Code starts it in - the session's folder, which is how it knows the
project. The built SijilMCP.exe runs the same `main`.
"""

from sijil.mcpserver import main

raise SystemExit(main())
