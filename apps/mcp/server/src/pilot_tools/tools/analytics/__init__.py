"""The tools on what the projects' work cost and how it went, each a call to the
dashboard, which Projects has."""

from mcp.server.fastmcp import FastMCP

from pilot_tools.calls import Apps
from pilot_tools.tools.analytics.found_work import register_found_work
from pilot_tools.tools.analytics.master_data import register_master_data
from pilot_tools.tools.analytics.views import register_views
from pilot_tools.tools.analytics.work_digest import register_work_digest
from pilot_tools.tools.analytics.workflow_views import register_workflow_views


def register_analytics(server: FastMCP, apps: Apps) -> None:
    for register in (
        register_found_work,
        register_work_digest,
        register_views,
        register_master_data,
        register_workflow_views,
    ):
        register(server, apps)
