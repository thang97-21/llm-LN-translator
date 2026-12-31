"""Bible Writer MCP tools — 1 tool, direct binding to src.utility.bible.agent.run_write_bible.

Merges one volume's populated context.xml into the cumulative series bible under
bibles/<series_id>/. The bible-builder skill calls it, then writes the parts no
context.xml can supply (lore, sample lines).
"""

from __future__ import annotations

from typing import Optional

from src.utility.bible.agent import BibleError, run_write_bible
from src.Deepseek.mcp.mcp_config import MCPConfig
from src.Deepseek.mcp.runtime import MCPRuntimeError, resolve_volume_dir


def register_bible_tools(mcp: object, cfg: MCPConfig) -> None:
    """Register the Bible Writer tool."""

    @mcp.tool()  # type: ignore[attr-defined]
    def write_bible(
        volume_id: str,
        series_id: Optional[str] = None,
        volume_number: Optional[int] = None,
        dry_run: bool = False,
    ) -> dict:
        """Merge a finished volume's context.xml into its series bible. No API cost.

        Adds what is new and never changes what the bible already has. Read the
        receipt: names, terms, anchors, and titles "that differ" were left as the
        bible has them and need a decision; "left_to_write" lists the lore and
        sample lines this tool cannot write (use the bible-builder skill).

        series_id: found from the Japanese title, or made for a new series.
        volume_number: needed only when the tool says it cannot tell.
        dry_run: return the receipt without writing.
        """
        resolve_volume_dir(volume_id, cfg)  # validates the volume exists under work/
        try:
            receipt = run_write_bible(
                volume_id, series_id=series_id, volume_number=volume_number, dry_run=dry_run)
        except BibleError as exc:
            raise MCPRuntimeError(str(exc)) from exc
        receipt["ok"] = True
        return receipt
