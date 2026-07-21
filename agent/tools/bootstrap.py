from __future__ import annotations

from agent.memory.longterm import WriteMemoryTool
from agent.skills.expander import LoadSkillTool
from agent.skills.index import SkillIndex
from agent.tools.datetime_tool import DatetimeTool
from agent.tools.dir_list import DirListTool
from agent.tools.file_read import FileReadTool
from agent.tools.file_write import FileWriteTool
from agent.tools.registry import ToolRegistry
from agent.tools.reminder import ReminderTool
from agent.tools.shell_exec import ShellExecTool
from agent.tools.todo import TodoTool


def build_tool_registry(skill_index: SkillIndex) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(FileReadTool())
    registry.register(FileWriteTool())
    registry.register(DirListTool())
    registry.register(TodoTool())
    registry.register(DatetimeTool())
    registry.register(ReminderTool())
    registry.register(ShellExecTool())
    registry.register(WriteMemoryTool())
    registry.register(LoadSkillTool(skill_index))
    return registry
