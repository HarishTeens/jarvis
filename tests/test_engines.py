from jarvis import engines


def test_variant_takes_the_voice_of_its_own_provider_only():
    other = {"JARVIS_TTS": "elevenlabs", "JARVIS_TTS_VOICE": "21m00Tcm4TlvDq8ikWAM"}
    own = {"JARVIS_TTS": "piper", "JARVIS_TTS_VOICE": "de_DE-thorsten-medium"}

    assert engines.variant("piper", other) == engines.DEFAULTS["piper"]
    assert engines.variant("piper", own) == "de_DE-thorsten-medium"
    assert engines.variant("moonshine", {"JARVIS_STT_LANGUAGE": "de-DE"}) == "de"


def test_remove_keeps_the_extras_of_the_engines_left(monkeypatch):
    installed = {"whisper", "piper", "kokoro"}
    synced: list[tuple[str, ...]] = []
    monkeypatch.setattr(engines, "_packages", lambda provider: provider in installed)
    monkeypatch.setattr(engines, "_models", lambda provider: None)
    monkeypatch.setattr(engines, "_sync", lambda *flags: synced.append(flags))

    engines.remove("piper")

    assert synced == [("--extra", "whisper", "--extra", "kokoro")]
