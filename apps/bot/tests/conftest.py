import pytest
import respx

TOKEN = "123456:TEST-TOKEN"
OWNER = "4242"
SECRET = "test_secret_0123456789abcdef"
API = f"https://api.telegram.org/bot{TOKEN}"


@pytest.fixture
def tg_settings(settings):
    settings.TELEGRAM_BOT_TOKEN = TOKEN
    settings.TELEGRAM_OWNER_CHAT_ID = OWNER
    settings.TELEGRAM_WEBHOOK_SECRET = SECRET
    settings.PUBLIC_BASE_URL = "https://jarvis.example.com"
    return settings


@pytest.fixture
def tg_api(tg_settings):
    """Bot API mockeada: cualquier llamada no mockeada falla (assert_all_mocked)."""
    with respx.mock(base_url=API, assert_all_called=False) as mock:
        mock.post("/sendMessage").respond(
            json={"ok": True, "result": {"message_id": 77, "date": 0, "chat": {"id": int(OWNER)}}}
        )
        mock.post("/editMessageText").respond(json={"ok": True, "result": True})
        mock.post("/answerCallbackQuery").respond(json={"ok": True, "result": True})
        mock.post("/sendMediaGroup").respond(json={"ok": True, "result": [{"message_id": 78}]})
        mock.post("/sendPhoto").respond(json={"ok": True, "result": {"message_id": 79}})
        mock.post("/sendVideo").respond(json={"ok": True, "result": {"message_id": 80}})
        mock.post("/sendDocument").respond(json={"ok": True, "result": {"message_id": 81}})
        mock.post("/setWebhook").respond(json={"ok": True, "result": True})
        yield mock
