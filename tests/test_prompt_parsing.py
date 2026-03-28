import pytest

from server import build_system_prompt, classify_prompt, extract_prompt, normalize_output


def test_extract_prompt_user_view() -> None:
    output = "\r\nInfo: Welcome to Router\r\n<R1>"
    assert extract_prompt(output) == "<R1>"


def test_extract_prompt_system_view() -> None:
    output = "system-view\r\nEnter system view, return user view with Ctrl+Z.\r\n[R1]"
    assert extract_prompt(output) == "[R1]"


def test_extract_prompt_interface_view() -> None:
    output = "interface GigabitEthernet0/0/0\r\n[R1-GigabitEthernet0/0/0]"
    assert extract_prompt(output) == "[R1-GigabitEthernet0/0/0]"


def test_classify_prompt_views() -> None:
    assert classify_prompt("<R1>") == "user-view"
    assert classify_prompt("[R1]") == "system-view"
    assert classify_prompt("[R1-GigabitEthernet0/0/0]") == "interface-view"
    assert classify_prompt("[R1-ospf-1]") == "routing-view"
    assert classify_prompt("[R1-ui-vty0-4]") == "vty-view"


def test_normalize_output_removes_control_sequences() -> None:
    raw = "\x1b[31mdisplay version\x1b[0m\r\nline\x08\x08ok\r\n<R1>"
    normalized = normalize_output(raw)
    assert "\x1b" not in normalized
    assert "\x08" not in normalized
    assert "<R1>" in normalized


def test_system_prompt_contains_ensp_guidance() -> None:
    prompt = build_system_prompt()
    assert "Cloud device" in prompt
    assert "display commands" in prompt
    assert "system-view" in prompt
    assert "undo" in prompt
