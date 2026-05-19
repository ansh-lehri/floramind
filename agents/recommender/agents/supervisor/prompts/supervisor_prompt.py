"""
supervisor_prompt.py — Prompt name constant for supervisor_node.

The supervisor uses one prompt fetched from MCP:
  - system prompt: all static rules, tool descriptions, pushback format,
    response guidelines

Unlike classification_node, supervisor_node does NOT use a user_prompt
template from MCP. It builds the message list directly in Python, with
the dynamic workspace context injected as a second system message.
"""

# MCP prompt name — must match the name registered on the MCP server exactly
SUPERVISOR_SYSTEM_PROMPT_NAME = "supervisor_sys_prompt"
