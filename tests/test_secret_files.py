"""What holds secrets by convention, and what of it may be shown."""

from drexcules.secret_files import names_only, secret, touched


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


def test_credential_conventions_are_case_insensitive_and_cover_cli_configs():
    for path in (
        ".ENV.local",
        "private/API.PEM",
        ".npmrc",
        ".yarnrc.yml",
        ".DOCKER/config.json",
        ".kube/config",
        "etc/credentials.yaml",
        "cloud/application_default_credentials.json",
        r"C:\Users\me\.aws\credentials",
        ".config/gh/hosts.yml",
        "credentials.yml",
        "client.keystore",
        "store.kdbx",
        "account.p8",
    ):
        assert secret(path) and touched(f'cat "{path}"'), path
    for path in ("credential.py", "config.json", "credentials.ts", "credentials.md", ".ENV.EXAMPLE"):
        assert not secret(path), path


async def test_a_key_without_spaces_must_not_be_rendered_as_an_assignment(tmp_path):
    from drexcules.abilities.look import engine

    # A conventional private key's last base64 line can look exactly like 'NAME='.
    (tmp_path / "CLIENT.PEM").write_text("-----BEGIN PRIVATE KEY-----\nHiddenTestSentinel==\n")
    (tmp_path / "alias.txt").symlink_to(tmp_path / "CLIENT.PEM")
    for query in ("CLIENT.PEM", "client.pem:2", "alias.txt", "alias.txt:2", "refs: HiddenTestSentinel"):
        view = await engine.look(tmp_path, query, None, engine.Seen())
        assert all("HiddenTestSentinel" not in p.text for p in view.parts)
    assert "HiddenTestSentinel" not in engine.orient(tmp_path).text()


async def test_private_filenames_filter_indexes_searches_and_lookups(tmp_path):
    from drexcules.abilities.look import engine, matches
    from drexcules.abilities.search.locate.index import walk
    from drexcules.workspace.index import walk as workspace_walk

    private = [".env", ".ENV.PRODUCTION", ".npmrc", "CREDENTIALS.json", "account.p8", "Store.KDBX"]
    for name in private:
        (tmp_path / name).write_text("KEY=HiddenTestValue\n")
    assert not (set(private) & dict(walk(tmp_path)).keys())
    assert not (set(private) & dict(workspace_walk(tmp_path)).keys())
    for name in private:
        for what in (name, f"{name}:1", f"{name}:1-1"):
            view = await engine.look(tmp_path, what, None, engine.Seen())
            assert "HiddenTestValue" not in view.text()
    assert "KEY=<hidden>" in (await engine.look(tmp_path, ".ENV.PRODUCTION", None, engine.Seen())).text()
    assert not (await matches.find(tmp_path, ["HiddenTestValue"])).hits
    assert ".env" in engine.named(tmp_path, "Check .env for a key.")
