"""利用者向けドキュメント (docs/*.md と Agent Skill) が実物とずれていないかのテスト。"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = sorted((ROOT / "docs").glob("*.md")) + [ROOT / "skills" / "nwdsl" / "SKILL.md"]


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.name)
def test_relative_links_exist(path):
    links = re.findall(r"\]\(([^)\s]+)\)", path.read_text(encoding="utf-8"))
    local = [link.split("#")[0] for link in links if not re.match(r"[a-z]+:|#", link)]
    assert [link for link in local if not (path.parent / link).exists()] == []


def test_reference_lists_every_validation_code():
    source = (ROOT / "src" / "nwdsl" / "validate.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'"(?:error|warning)",\s*"([a-z0-9-]+\.[a-z0-9-]+)"', source))
    text = (ROOT / "docs" / "reference.md").read_text(encoding="utf-8")
    section = text[text.index("## バリデーション規則"):text.index("## CLI")]
    assert set(re.findall(r"`([a-z0-9-]+\.[a-z0-9-]+)`", section)) == codes
