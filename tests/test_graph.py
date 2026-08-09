from pathlib import Path

from ascend.application.services import AscendServices
from ascend.config import Settings
from ascend.infrastructure.vault import extract_tags, extract_wikilinks


def test_wikilink_and_tag_extraction() -> None:
    text = "Review [[Architecture Directives]] and [[Daily Log|Log]]. Tag #docs and #log/today."
    links = extract_wikilinks(text)
    tags = extract_tags(text)

    assert "Architecture Directives" in links
    assert "Daily Log" in links
    assert "docs" in tags
    assert "log/today" in tags


def test_vault_graph_services_indexing(tmp_path: Path) -> None:
    settings = Settings(home=tmp_path, vault_path=tmp_path / "vault")
    services = AscendServices(settings)

    n1 = services.add_note(
        title="Architecture Directives",
        content="Core directives. See [[Daily Log]].",
    )
    n2 = services.add_note(
        title="Daily Log",
        content="Log notes.",
    )

    graph = services.get_vault_graph()
    assert len(graph.nodes) >= 2
    assert any(e.source == n1.id for e in graph.edges)

    backlinks = services.get_note_backlinks(n2.id)
    assert len(backlinks) >= 1
    assert backlinks[0].source_note_id == n1.id
