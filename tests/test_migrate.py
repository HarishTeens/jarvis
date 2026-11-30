from jarvis.migrate import migrate


def old_folder(home):
    old = home / ".config" / "voice-relay"
    (old / "boards").mkdir(parents=True)
    (old / ".env").write_text(
        "VOICE_RELAY_STT=whisper\n# VOICE_RELAY_ is the old prefix\n"
        "export VOICE_RELAY_TTS_VOICE='af_heart'\nKEY=VOICE_RELAY_x\n"
    )
    (old / ".env").chmod(0o600)
    (old / "boards" / "main.json").write_text("{}")
    (old / "server.log").write_text("log")
    (old / "prompt.md").write_text("<!-- voice-relay: a copy of the prompt abc -->\nHi")
    return old


def test_the_first_start_copies_the_data_and_renames_the_settings(tmp_path):
    old = old_folder(tmp_path)
    before = {p: p.read_bytes() for p in old.rglob("*") if p.is_file()}
    new = tmp_path / ".config" / "jarvis"
    (new / "calibration").mkdir(parents=True)  # made by the calibration script before
    assert migrate({}, tmp_path)
    env = (new / ".env").read_text()
    assert env.startswith("JARVIS_STT=whisper\n# VOICE_RELAY_ is")
    assert "export JARVIS_TTS_VOICE='af_heart'" in env and "KEY=VOICE_RELAY_x" in env
    assert (new / ".env").stat().st_mode & 0o777 == 0o600
    assert (new / "boards" / "main.json").read_text() == "{}"
    assert (new / "prompt.md").read_text().startswith("<!-- jarvis: a copy")
    assert not (new / "server.log").exists() and (new / "calibration").is_dir()
    assert {p: p.read_bytes() for p in old.rglob("*") if p.is_file()} == before


def test_it_copies_once_and_never_over_what_jarvis_has(tmp_path):
    old = old_folder(tmp_path)
    new = tmp_path / ".config" / "jarvis"
    new.mkdir()
    (new / ".env").write_text("JARVIS_STT=moonshine\n")
    assert migrate({}, tmp_path)
    assert (new / ".env").read_text() == "JARVIS_STT=moonshine\n"
    (old / "later.json").write_text("{}")
    assert not migrate({}, tmp_path) and not (new / "later.json").exists()


def test_nothing_is_copied_to_a_folder_the_operator_chose_or_without_old_data(tmp_path):
    assert not migrate({}, tmp_path)
    old_folder(tmp_path)
    assert not migrate({"JARVIS_HOME": str(tmp_path / "mine")}, tmp_path)
    assert not (tmp_path / ".config" / "jarvis").exists()
