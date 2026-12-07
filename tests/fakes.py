"""
Stand-ins for the real database and Telegram, used by the tests.

Tests shouldn't depend on the internet: they'd be slow, could fail for reasons
unrelated to our code, and might send you real messages. So instead we use
these simple fakes that behave the same way but just keep things in memory.
"""


class FakeRedis:
    """Behaves like the parts of Upstash Redis that storage.py uses."""

    def __init__(self):
        self.data = {}

    def set(self, key, value, ex=None):
        self.data[key] = value

    def get(self, key):
        return self.data.get(key)

    def delete(self, *keys):
        for key in keys:
            self.data.pop(key, None)

    def lpush(self, key, *values):
        for value in values:
            self.data.setdefault(key, []).insert(0, value)

    def ltrim(self, key, start, stop):
        self.data[key] = self.data.get(key, [])[start:stop + 1]

    def lrange(self, key, start, stop):
        return self.data.get(key, [])[start:stop + 1]


class FakeTelegram:
    """Records the messages the bot would send, instead of sending them."""

    def __init__(self):
        self.sent = []          # (chat_id, text, buttons) for each message
        self.button_answers = []  # popup texts for answered button taps

    def send_message(self, bot_token, chat_id, text, buttons=None):
        self.sent.append((chat_id, text, buttons))

    def answer_button(self, bot_token, callback_query_id, text=None):
        self.button_answers.append(text)

    @property
    def last_text(self):
        return self.sent[-1][1]

    @property
    def last_buttons(self):
        return self.sent[-1][2]
