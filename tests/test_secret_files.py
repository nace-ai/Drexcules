"""What holds secrets by convention, and what of it may be shown."""

from callosum.secret_files import names_only, secret, touched


def test_secret_files_by_name():
    for path in (".env", "./.env", "/Users/me/app/.env.local", "certs/server.pem", "/Users/me/.aws/credentials"):
        assert secret(path), path
    for path in (".env.example", "env.py", "venv", "id_ed25519.pub", "keys.py", "README.md"):
        assert not secret(path), path


def test_a_secret_file_shows_only_the_names_it_sets():
    text = "# the old one: sk-old-123\nOPENROUTER_API_KEY=sk-or-456\nexport HF_TOKEN = 'hf_789'\n\nnot an assignment"
    assert names_only(text) == ["OPENROUTER_API_KEY=<hidden>", "HF_TOKEN=<hidden>"]


def test_commands_that_touch_secrets():
    assert touched("cat .env") and touched("set -a; . ./.env; set +a") and touched("echo $HF_TOKEN")
    assert not touched("cat README.md") and not touched("ls venv") and not touched("echo $HOME")
