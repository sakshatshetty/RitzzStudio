import json

import pytest

from modules.content_workflow.engine import ContentWorkflow
from modules.project.config import ProductionConfig
from modules.qa.engine import load_project_qa
from modules.qa.models import QAStageResult
from modules.research.models import KeyFact, Research, Source
from modules.topic_intelligence.models import (
    OpportunityCandidate,
    OpportunityReport,
    RitzzFitResult,
    TopicDiscoveryRequest,
)


class FakeResearch:
    def __init__(self, events, fail=False):
        self.events = events
        self.fail = fail

    def research(self, topic, directory, force_refresh=False):
        self.events.append("research")
        (directory).mkdir(exist_ok=True)
        (directory / "research.json").write_text("{}")
        if self.fail:
            raise RuntimeError("research failed")


class FakeOutline:
    def __init__(self, events):
        self.events = events

    def create_outline(self, research_file, directory, force_refresh=False):
        self.events.append("outline")
        directory.mkdir(exist_ok=True)
        (directory / "outline.json").write_text("{}")


class FakeScript:
    def __init__(self, events):
        self.events = events

    def create_script(self, research_file, outline_file, directory, force_refresh=False):
        self.events.append("script")
        directory.mkdir(exist_ok=True)
        (directory / "script.json").write_text("{}")


class ValidatingResearch:
    def __init__(self, events, status="PASS"):
        self.events = events
        self.status = status

    def research(self, topic, directory, force_refresh=False):
        self.events.append("research")
        result = Research(
            topic=topic,
            category="Science",
            core_question=topic,
            short_answer="An answer.",
            key_facts=[KeyFact(
                fact="Supported fact.", importance="high", confidence="high", sources=["source_001"]
            )],
            sources=[Source(
                id="source_001", title="Source", url="https://example.com", publisher="Example",
                relevance="Supports the fact.", tier="2", source_type="journalism"
            )] if self.status == "PASS" else [],
        )
        directory.mkdir(exist_ok=True)
        (directory / "research.json").write_text(result.model_dump_json())
        return result


def workflow(tmp_path, events, research=None):
    return ContentWorkflow(
        tmp_path / "projects",
        research_engine=research or FakeResearch(events),
        outline_engine=FakeOutline(events),
        script_engine=FakeScript(events),
    )


def test_manual_topic_runs_existing_stages_in_order_and_records_status(tmp_path):
    events = []
    result = workflow(tmp_path, events).run("Why do cats purr?")
    assert events == ["research", "outline", "script"]
    assert result.project.steps["research"] is True
    assert result.project.steps["outline"] is True
    assert result.project.steps["script"] is True
    assert result.selection.source == "manual"
    assert json.loads((result.project_path / "topic_selection.json").read_text())["topic"] == "Why do cats purr?"


def test_selection_persists_duration_and_constraints(tmp_path):
    events = []
    result = workflow(tmp_path, events).run(
        "Why do owls hunt at night?",
        target_duration_seconds=360,
        minimum_duration_seconds=300,
        constraints=["keep it family friendly", "use historical sources"],
    )
    saved = json.loads((result.project_path / "topic_selection.json").read_text())
    assert saved["target_duration_seconds"] == 360
    assert saved["minimum_duration_seconds"] == 300
    assert saved["constraints"] == ["keep it family friendly", "use historical sources"]
    assert saved["locked_at"]
    config = json.loads((result.project_path / "production_config.json").read_text())
    assert config["target_duration_seconds"] == 360
    assert config["minimum_duration_seconds"] == 300
    assert config["editing_style"] == "hard_cut"


def test_history_editing_style_is_persisted(tmp_path):
    result = workflow(tmp_path, []).run(
        "Why do owls hunt at night?",
        editing_style="history",
    )
    config = json.loads((result.project_path / "production_config.json").read_text())
    assert config["editing_style"] == "history"


def test_fast_pace_editing_style_is_persisted(tmp_path):
    result = workflow(tmp_path, []).run(
        "Why do owls hunt at night?",
        editing_style="fast_pace",
    )
    config = json.loads((result.project_path / "production_config.json").read_text())
    assert config["editing_style"] == "fast_pace"


def test_duplicate_manual_topic_is_rejected(tmp_path):
    events = []
    workflow(tmp_path, events).run("Why do cats purr?")
    with pytest.raises(ValueError, match="overlaps"):
        workflow(tmp_path, events).run("Why Do Cats Purr?")


def test_selected_candidate_is_linked_to_report_and_project(tmp_path):
    events = []
    candidate = OpportunityCandidate(candidate_id="c1", topic="Why do cats purr?", provider="fixture")
    candidate.angle = "Explain the biological purpose of purring."
    candidate.discovery_sources = ["trending"]
    candidate.ritzz_fit = RitzzFitResult(
        fit_status="PASS",
        fit_score=80,
        reason="test fixture",
    )
    report = OpportunityReport(report_id="r1", request=TopicDiscoveryRequest(), provider="fixture", candidates=[candidate])
    result = workflow(tmp_path, events).run(candidate.topic, report=report, candidate_id="c1")
    assert result.selection.source == "discovery"
    assert result.selection.report_id == "r1"
    saved = json.loads((result.project_path / "topic_selection.json").read_text())
    assert saved["candidate_id"] == "c1"
    assert saved["project_id"] == result.project.project_id
    assert saved["angle"] == "Explain the biological purpose of purring."
    assert saved["source_evidence"]["discovery_sources"] == ["trending"]
    assert saved["ritzz_fit"]["fit_status"] == "PASS"


def test_candidate_must_belong_to_report(tmp_path):
    candidate = OpportunityCandidate(candidate_id="c1", topic="Topic", provider="fixture")
    report = OpportunityReport(report_id="r1", request=TopicDiscoveryRequest(), provider="fixture", candidates=[candidate])
    with pytest.raises(ValueError, match="Candidate not found"):
        workflow(tmp_path, []).run("Topic", report=report, candidate_id="missing")


def test_failed_stage_preserves_completed_work_and_marks_failure(tmp_path):
    events = []
    bad_research = FakeResearch(events, fail=True)
    app = workflow(tmp_path, events, research=bad_research)
    with pytest.raises(RuntimeError, match="research failed"):
        app.run("Topic")
    project = app.manager.load_project(next((tmp_path / "projects").iterdir()).name[:12])
    assert project.status == "content_workflow_failed"
    assert project.steps["research"] is False
    assert events == ["research"]


def test_configured_duration_reaches_research_outline_and_script(tmp_path):
    events = []
    configs = {}

    class TrackingResearch:
        def research(self, topic, directory, force_refresh=False, production_config=None):
            configs["research"] = production_config
            events.append("research")
            result = Research(
                topic=topic,
                category="Science",
                core_question=topic,
                short_answer="An answer.",
                key_facts=[KeyFact(
                    fact="Supported fact.", importance="high", confidence="high", sources=["source_001"]
                )],
                sources=[Source(
                    id="source_001", title="Source", url="https://example.com", publisher="Example",
                    relevance="Supports the fact.", tier="2", source_type="journalism"
                )],
            )
            directory.mkdir(exist_ok=True)
            (directory / "research.json").write_text(result.model_dump_json())
            return result

    class TrackingOutline(FakeOutline):
        def create_outline(self, research_file, directory, force_refresh=False, production_config=None):
            configs["outline"] = production_config
            super().create_outline(research_file, directory, force_refresh)

    class TrackingScript(FakeScript):
        def create_script(self, research_file, outline_file, directory, force_refresh=False, production_config=None):
            configs["script"] = production_config
            super().create_script(research_file, outline_file, directory, force_refresh)

    result = ContentWorkflow(
        tmp_path / "projects",
        research_engine=TrackingResearch(),
        outline_engine=TrackingOutline(events),
        script_engine=TrackingScript(events),
    ).run(
        "Why do owls hunt at night?",
        target_duration_seconds=300,
        minimum_duration_seconds=240,
        constraints=["family friendly"],
    )

    assert events == ["research", "outline", "script"]
    assert all(isinstance(configs[name], ProductionConfig) for name in configs)
    assert all(configs[name].target_duration_seconds == 300 for name in configs)
    assert result.project.steps["script"] is True


def test_failed_research_validation_stops_before_outline(tmp_path):
    events = []
    app = workflow(tmp_path, events, research=ValidatingResearch(events, status="FAIL"))
    with pytest.raises(RuntimeError, match="Research validation failed"):
        app.run("A topic")
    assert events == ["research", "research"]
    project_path = next((tmp_path / "projects").iterdir())
    assert (project_path / "research" / "research_validation.json").exists()
    qa_report = json.loads((project_path / "qa" / "qa_report.json").read_text())
    assert qa_report["stages"]["research"][0]["status"] == "FAIL"
    assert qa_report["stages"]["research"][1]["status"] == "FAIL"


def test_content_workflow_persists_only_provisional_metadata_until_render(tmp_path):
    result = workflow(tmp_path, []).run("Why do pirates wear eye patches?")
    assert result.project.steps["packaging"] is False
    assert (result.project_path / "packaging.json").exists()
    payload = json.loads((result.project_path / "packaging.json").read_text())
    assert payload["selected_title"]
    assert payload["metadata"]["description"] == ""
    assert payload["metadata"]["tags"] == []
    qa_report_path = result.project_path / "qa" / "qa_report.json"
    if qa_report_path.is_file():
        qa_report = json.loads(qa_report_path.read_text())
        assert "packaging" not in qa_report["stages"]


def test_ai_qa_failure_gets_one_feedback_guided_retry(tmp_path):
    calls = []

    class Reviewer:
        def __init__(self):
            self.calls = 0

        def review(self, stage, evidence, artifact):
            self.calls += 1
            return QAStageResult(
                stage=f"{stage}_ai",
                status="FAIL" if self.calls == 1 else "PASS",
                findings=["Opening hook does not match its narration."] if self.calls == 1 else [],
                recommendations=["Rewrite the first spoken lines to match the hook."] if self.calls == 1 else [],
            )

    def generate(*, force_refresh=False, qa_feedback=None):
        calls.append((force_refresh, qa_feedback))
        return {"script": "draft" if len(calls) == 1 else "corrected"}

    app = workflow(tmp_path, [])
    reviewer = Reviewer()
    result = app._run_ai_reviewed(
        "script",
        generate,
        (),
        {"force_refresh": False},
        {"research": "evidence"},
        tmp_path,
        reviewer,
    )

    assert result == {"script": "corrected"}
    assert len(calls) == 2
    assert calls[0] == (False, None)
    assert calls[1][0] is True
    assert "Rewrite the first spoken lines" in calls[1][1]
    attempts = load_project_qa(tmp_path).stages["script_ai"]
    assert [item.status for item in attempts] == ["FAIL", "PASS"]


def test_ai_qa_review_gets_retry_and_must_pass(tmp_path):
    review_calls = []
    generated_feedback = []

    class Reviewer:
        def review(self, stage, evidence, artifact):
            review_calls.append(artifact)
            return QAStageResult(
                stage=f"{stage}_ai",
                status="REVIEW" if len(review_calls) == 1 else "PASS",
                findings=["The conclusion is too abrupt."]
                if len(review_calls) == 1
                else [],
                recommendations=["Add a concise final payoff."]
                if len(review_calls) == 1
                else [],
            )

    def generate(*, force_refresh=False, qa_feedback=None):
        generated_feedback.append(qa_feedback)
        return {"draft": len(generated_feedback)}

    result = ContentWorkflow._run_ai_reviewed(
        "script",
        generate,
        (),
        {"force_refresh": False},
        {},
        tmp_path,
        Reviewer(),
    )

    assert result == {"draft": 2}
    assert generated_feedback[0] is None
    assert "Add a concise final payoff." in generated_feedback[1]
    assert [
        attempt.status
        for attempt in load_project_qa(tmp_path).stages["script_ai"]
    ] == ["REVIEW", "PASS"]


def test_deterministic_qa_failure_gets_feedback_guided_retry(tmp_path):
    calls = []

    def generate(*, force_refresh=False, qa_feedback=None):
        calls.append((force_refresh, qa_feedback))
        return {"valid": len(calls) == 2}

    def validate(artifact):
        return QAStageResult(
            stage="outline",
            status="PASS" if artifact["valid"] else "FAIL",
            checks={"duration": "PASS" if artifact["valid"] else "FAIL"},
            findings=[] if artifact["valid"] else ["Outline is below the minimum duration."],
            recommendations=[] if artifact["valid"] else ["Expand section durations."],
        )

    result = ContentWorkflow._run_with_qa_feedback(
        "outline",
        generate,
        (),
        {"force_refresh": False},
        tmp_path,
        validate,
        "Outline QA failed after automatic correction.",
    )

    assert result == {"valid": True}
    assert calls[0] == (False, None)
    assert calls[1][0] is True
    assert "Expand section durations." in calls[1][1]
    assert [
        attempt.status
        for attempt in load_project_qa(tmp_path).stages["outline"]
    ] == ["FAIL", "PASS"]


def test_deterministic_qa_stops_after_bounded_retries(tmp_path):
    calls = []

    def generate(*, force_refresh=False, qa_feedback=None):
        calls.append((force_refresh, qa_feedback))
        return {"valid": False}

    def validate(_artifact):
        return QAStageResult(
            stage="outline",
            status="FAIL",
            checks={"duration": "FAIL"},
            findings=["Outline is below the minimum duration."],
        )

    with pytest.raises(RuntimeError, match="bounded automatic correction"):
        ContentWorkflow._run_with_qa_feedback(
            "outline",
            generate,
            (),
            {"force_refresh": False},
            tmp_path,
            validate,
            "Outline QA failed after bounded automatic correction.",
        )

    assert len(calls) == 2
    assert all(call[0] is True for call in calls[1:])
    assert len(load_project_qa(tmp_path).stages["outline"]) == 2
