from secrets import token_urlsafe

from flask.testing import FlaskClient

ORIGIN = "http://127.0.0.1:9000"
AUTH = "/api/v1/auth"
PROGRAMS = "/api/v1/programs"
COLLECTIONS = "/api/v1/collections"
SESSION = "lambda_session"


class Client(FlaskClient):
    token = None

    def open(self, *args, **kwargs):
        kwargs.setdefault("base_url", ORIGIN)
        headers = {"Origin": ORIGIN}
        if self.token:
            headers["X-CSRF-Token"] = self.token
        headers.update(kwargs.pop("headers", {}))
        return super().open(*args, headers=headers, **kwargs)

    def bootstrap(self):
        response = self.get(AUTH + "/csrf", headers={"X-CSRF-Bootstrap": "1"})
        assert response.status_code == 200, response.json
        self.token = response.json["csrf_token"]
        return response

    def login(self, credentials):
        self.bootstrap()
        response = self.post(AUTH + "/login", json=credentials)
        if response.status_code == 200:
            self.token = response.json["csrf_token"]
        return response

    def session_id(self):
        return self.get_cookie(SESSION, domain="127.0.0.1").value

    def set_session(self, raw):
        self.set_cookie(SESSION, raw, domain="127.0.0.1")


def account(app, username="student", *, password=None):
    client = app.test_client()
    credentials = {"username": username, "password": password or token_urlsafe(24)}
    client.bootstrap()
    result = client.post(AUTH + "/register", json=credentials)
    assert result.status_code == 202, result.json
    result = client.login(credentials)
    assert result.status_code == 200, result.json
    return client, credentials


class Clock:
    now = 0.0

    def __call__(self):
        return self.now
