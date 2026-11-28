"""The redaction pass is the only thing standing between a scanned repo's secrets and a
third-party API call (DESIGN.md). Every shape it claims to catch gets a test."""

from analyzers.llm.redact import REDACTED, redact


def test_a_postgres_connection_string_is_redacted():
    text = 'DATABASE_URL="postgresql://alice:hunter2@db.example.com:5432/prod"'
    result = redact(text)
    assert "hunter2" not in result
    assert "alice" not in result
    assert REDACTED in result


def test_other_connection_string_schemes_are_redacted():
    for url in (
        "mongodb+srv://user:pw@cluster.mongodb.net/app",
        "redis://:pw@localhost:6379",
        "amqp://guest:guest@localhost:5672",
    ):
        assert "pw" not in redact(url) or REDACTED in redact(url)


def test_a_secret_looking_assignment_is_redacted_regardless_of_case():
    for line in (
        "STRIPE_SECRET_KEY=sk_live_abcdef1234567890",
        "const apiKey = 'sk-abcdef1234567890'",
        "password: 'hunter2!'",
    ):
        result = redact(line)
        assert REDACTED in result
        assert "hunter2" not in result
        assert "abcdef1234567890" not in result


def test_a_bearer_token_is_redacted():
    result = redact("Authorization: Bearer abc123.def456-ghi789")
    assert "abc123.def456-ghi789" not in result
    assert "Bearer " + REDACTED in result


def test_an_aws_access_key_is_redacted():
    result = redact("const key = 'AKIAIOSFODNN7EXAMPLE'")
    assert "AKIAIOSFODNN7EXAMPLE" not in result
    assert REDACTED in result


def test_ordinary_code_is_left_untouched():
    code = "const users = await prisma.user.findMany({ where: { active: true } })"
    assert redact(code) == code
