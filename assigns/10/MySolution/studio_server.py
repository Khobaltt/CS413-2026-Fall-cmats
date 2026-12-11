from pathlib import Path

from flask import Blueprint, send_from_directory

STUDIO = Path(__file__).resolve().parent / "studio"


def studio_routes():
    studio = Blueprint("studio", __name__)

    @studio.get("/")
    def index():
        return send_from_directory(STUDIO, "index.html")

    @studio.get("/signin")
    @studio.get("/register")
    def account_form():
        return send_from_directory(STUDIO, "account.html")

    @studio.get("/studio/<path:filename>")
    def static_asset(filename):
        return send_from_directory(STUDIO, filename)

    return studio
