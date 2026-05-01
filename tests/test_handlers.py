from bridge.handlers import parse_command


def test_parse_plain_is_ask():
    assert parse_command("hello") == ("ask", "hello")


def test_parse_slash_commands():
    assert parse_command("/help") == ("help", "")
    assert parse_command("/ask fix bug") == ("ask", "fix bug")
    assert parse_command("/plan do x") == ("plan", "do x")
    assert parse_command("/agent run") == ("agent", "run")
    assert parse_command("/jobs") == ("jobs", "")
    assert parse_command("/job 12") == ("job", "12")
    assert parse_command("/cancel 3") == ("cancel", "3")


def test_parse_bot_suffix():
    assert parse_command("/start@MyBot") == ("help", "")
    assert parse_command("/ask@MyBot hi") == ("ask", "hi")


def test_unknown():
    assert parse_command("/nope") == ("unknown", "")
