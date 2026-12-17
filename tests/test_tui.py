import pytest
from textual.widgets import ListView

from ascend.tui.app import AscendApp


@pytest.mark.asyncio
async def test_tui_app_pilot_navigation() -> None:
    app = AscendApp()
    async with app.run_test() as pilot:
        assert app.current_section == "TODAY"

        await pilot.press("2")
        assert app.current_section == "TASKS"

        await pilot.press("3")
        assert app.current_section == "NOTES"

        await pilot.press("4")
        assert app.current_section == "STUDY"

        await pilot.press("6")
        assert app.current_section == "CALENDAR"

        await pilot.press("7")
        assert app.current_section == "FILES"

        await pilot.press("8")
        assert app.current_section == "SYNC"

        await pilot.press("5")
        assert app.current_section == "SYSTEM"

        await pilot.press("9")
        assert app.current_section == "TOOLS"
        nav = app.query_one("#nav", ListView)
        assert nav.index == 8

        # Navigation history works and programmatic routes keep sidebar selection synchronized.
        await pilot.press("[")
        assert app.current_section == "SYSTEM"
        assert nav.index == 4
        await pilot.press("]")
        assert app.current_section == "TOOLS"
        assert nav.index == 8

        # Test Right Arrow Focus Transfer in TASKS tab (needs at least one task card)
        app.services.add_task("TUI focus test task")
        app.action_nav_tasks()
        app.query_one("#nav", ListView).focus()
        await pilot.press("right")
        assert app.focused is not None
        assert "card-task" in (app.focused.id or "") or app.focused.__class__.__name__ == "TaskCard"

        # Test Enter key on TaskCard opens Preview Inspector Modal
        await pilot.press("enter")
        assert len(app.screen_stack) > 1
        await pilot.press("escape")
        await pilot.pause()

        # Test Right Arrow Focus Transfer in NOTES tab
        app.action_nav_notes()
        app.query_one("#nav", ListView).focus()
        await pilot.press("right")
        assert app.focused is not None
        assert "card-note" in (app.focused.id or "") or app.focused.__class__.__name__ == "NoteCard"

        # Test Enter key on NoteCard opens Preview Inspector Modal
        await pilot.press("enter")
        assert len(app.screen_stack) > 1
        await pilot.press("escape")
        await pilot.pause()

        # Test Quick Capture Modal
        await pilot.press("c")
        assert len(app.screen_stack) > 1
        await pilot.press("escape")

        # Test Guided Tips Modal
        await pilot.press("?")
        assert len(app.screen_stack) > 1

        await pilot.press("q")
