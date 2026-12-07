from scripts.import_flowready_narration import parse_flow_ready


def test_title_ignores_first_60s_payoff_line():
    text = (
        "#Project ID\nDemo_Video1\n\n"
        "#Title\nWhy Is The Strip So Narrow?\n\n"
        "First 60s payoff: A very long teaser sentence that must not become part of the title.\n\n"
        "#Word\n4\n\n#expected minutes\n1\n\n#script\nOne two three four.\n"
    )

    sections = parse_flow_ready(text)

    assert sections["title"] == "Why Is The Strip So Narrow?"


def test_title_alone_is_unchanged():
    text = (
        "#Project ID\nDemo_Video1\n#Title\nPlain Title\n"
        "#Word\n2\n#expected minutes\n1\n#script\nHello there.\n"
    )

    assert parse_flow_ready(text)["title"] == "Plain Title"
