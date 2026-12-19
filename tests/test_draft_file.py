"""On WhatsApp and Telegram a draft also arrives as a Word file the worker can open and edit."""
import io
import zipfile

import pytest

from app.channels import docx


def test_docx_is_a_valid_word_file_with_highlighted_blanks():
    data = docx.build("Labour complaint", "Name: Martin\nEmployer: [company or employer name]\n**Thank you.**")
    z = zipfile.ZipFile(io.BytesIO(data))
    assert {"[Content_Types].xml", "_rels/.rels", "word/document.xml"} <= set(z.namelist())
    xml = z.read("word/document.xml").decode()
    assert "Labour complaint" in xml and "Name: Martin" in xml
    assert '<w:highlight w:val="yellow"/>' in xml and "[company or employer name]" in xml
    assert "**" not in xml
    assert docx.filename("Labour complaint – hours") == "Rafiq-Labour-complaint-hours.docx"


def test_xml_special_characters_are_escaped():
    xml = zipfile.ZipFile(io.BytesIO(docx.build("A & B", "1 < 2 > 0"))).read("word/document.xml").decode()
    assert "A &amp; B" in xml and "1 &lt; 2 &gt; 0" in xml


@pytest.mark.parametrize("channel", ["whatsapp", "telegram"])
async def test_chat_channels_get_the_word_file_after_the_draft(kv, channel):
    from tests.conftest import Chat, onboard

    c = Chat(kv, phone="254700000777", channel=channel)
    await onboard(c)
    await c.say("My employer was supposed to pay me AED 1,800, but I only received AED 1,000. What can I do?")
    await c.tap("pay:wc_ded:no")
    await c.tap("pay:emp")
    files = [o for o in c.sent if getattr(o, "file", None)]
    assert files and files[-1].filename.endswith(".docx") and files[-1].file_mime == docx.MIME


async def test_web_demo_gets_no_file_it_has_its_own_buttons(kv):
    from tests.conftest import Chat, onboard

    c = Chat(kv, phone="web-user-1", channel="web")
    await onboard(c)
    await c.say("My employer was supposed to pay me AED 1,800, but I only received AED 1,000. What can I do?")
    await c.tap("pay:wc_ded:no")
    await c.tap("pay:emp")
    assert not [o for o in c.sent if getattr(o, "file", None)]
