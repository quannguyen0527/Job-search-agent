from jsa import ats_score, writing
from jsa.render import one_date_style


def test_keyword_whole_term():
    assert ats_score.keyword_in_text("C++", "Built it in C++ and Go")
    assert not ats_score.keyword_in_text("java", "JavaScript only")
    assert not ats_score.keyword_in_text("C", "C++ only")


def test_date_style_normalized_and_consistent():
    assert one_date_style("April 2026 -- Present") == "Apr. 2026 -- Present"
    md = "## Projects\n**A** (Apr. 2026 -- Present)\n**B** (Aug. 2025 -- Dec. 2025)\n**C** (Fall 2024)\n"
    assert ats_score.date_consistency(md) == 100.0


def test_writing_rules():
    cv = {"projects": [{"id": "p", "bullets": [
        {"text": "Responsible for the backend"},
        {"text": "Leveraged Redis to cache results"},
        {"text": "Built a scalable API"}]}]}
    rules = {(f["path"], f["rule"]) for f in writing.check(cv, ["scalable"])}
    assert ("projects/p/1", "weak_opener") in rules
    assert ("projects/p/2", "ai_phrase") in rules
    assert not any(r == "ai_phrase" for p, r in rules if p == "projects/p/3")  # posting keyword allowed


def test_added_terms_catches_new_tools_only():
    src = "Built a Node.js and Express backend with MySQL"
    assert writing.added_terms("Built a **Node.js/Express** backend on MySQL", src, []) == []
    assert writing.added_terms("Built a Node.js backend on AWS with Kafka", src, []) == ["aws", "kafka"]
    assert writing.added_terms("Built a Node.js backend on AWS", src, ["aws"]) == []
