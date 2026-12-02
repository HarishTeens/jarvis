import base64

import pytest

from jarvis.workspace import driver as drivers
from jarvis.workspace import history, images
from jarvis.workspace.hub import HubError
from jarvis.workspace.orchestrator import transcript
from test_workspace import make

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 20).decode()
ONE = {"media_type": "image/png", "data": PNG}


def test_only_images_claude_reads_are_taken():
    assert images.parse(None) == [] and images.parse([ONE | {"name": "x"}]) == [ONE]
    big = base64.b64encode(b"\x89PNG\r\n\x1a\n" + bytes(images.BYTES)).decode()
    for bad, why in (
        ([ONE] * 6, "at most 5"),
        ("x", "at most 5"),
        ([{"media_type": "image/png"}], "not understood"),
        ([ONE | {"data": "!!!"}], "not understood"),
        ([ONE | {"media_type": "image/jpeg"}], "only PNG"),
        ([ONE | {"media_type": "image/svg+xml"}], "only PNG"),
        ([ONE | {"data": big}], "too large"),
    ):
        with pytest.raises(HubError, match=why):
            images.parse(bad)


@pytest.mark.parametrize("text", ["what is wrong here?", "   "])
async def test_images_go_with_the_message_and_show_in_the_tab(tmp_path, text):
    hub, driver = make(tmp_path)
    tab = await hub.new(str(tmp_path))
    await hub.send(tab.id, text, [ONE])
    connection = driver.connections[0]
    assert connection.images == [ONE] and connection.sent == [text.strip()]
    kinds = [b["type"] for b in tab.messages[0]["blocks"]]
    assert kinds == (["image", "text"] if text.strip() else ["image"])
    assert tab.messages[0]["blocks"][0] == {"type": "image"} | ONE
    assert "[images: 1]" in transcript(tab.messages)


async def test_claude_code_gets_them_as_image_blocks():
    sent = []

    class Client:
        async def query(self, messages):
            sent.extend([m async for m in messages])

    connection = drivers.SdkConnection.__new__(drivers.SdkConnection)
    connection._client = Client()
    await connection.send("look", "id-1", [ONE])
    await connection.send("plain", "id-2")
    assert sent[0]["message"]["content"] == [
        {"type": "image", "source": {"type": "base64"} | ONE},
        {"type": "text", "text": "look"},
    ]
    assert sent[1]["message"]["content"] == "plain" and sent[0]["uuid"] == "id-1"


def test_images_of_a_saved_session_show_again():
    content = [{"type": "image", "source": {"type": "base64"} | ONE}, {"type": "text", "text": "t"}]
    assert history.blocks(content) == [{"type": "image"} | ONE, {"type": "text", "text": "t"}]
