"""
Stand-ins for the real database and Telegram, used by the tests.

Tests shouldn't depend on the internet: they'd be slow, could fail for reasons
unrelated to our code, and might send you real messages. So instead we use
these simple fakes that behave the same way but just keep things in memory.
"""


class FakeRedis:
    """Behaves like the parts of Upstash Redis that tldr/services/storage.py uses."""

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

    def sadd(self, key, *members):
        self.data.setdefault(key, set()).update(members)

    def srem(self, key, *members):
        found = self.data.get(key, set()) & set(members)
        self.data.get(key, set()).difference_update(members)
        return len(found)

    def sismember(self, key, member):
        return 1 if member in self.data.get(key, set()) else 0

    def smembers(self, key):
        return list(self.data.get(key, set()))

    def scard(self, key):
        return len(self.data.get(key, set()))

    def incr(self, key):
        self.data[key] = int(self.data.get(key, 0)) + 1
        return self.data[key]

    def expire(self, key, seconds):
        pass  # the fake database never deletes anything on its own


class FakeTelegram:
    """Records the messages the bot would send, instead of sending them."""

    def __init__(self):
        self.sent = []          # (chat_id, text, buttons) for each message
        self.button_answers = []  # popup texts for answered button taps
        self.typing = []          # chats that were shown "typing.."

    def send_message(self, bot_token, chat_id, text, buttons=None):
        self.sent.append((chat_id, text, buttons))

    def answer_button(self, bot_token, callback_query_id, text=None):
        self.button_answers.append(text)

    def send_typing(self, bot_token, chat_id):
        self.typing.append(chat_id)

    @property
    def last_text(self):
        return self.sent[-1][1]

    @property
    def last_buttons(self):
        return self.sent[-1][2]
