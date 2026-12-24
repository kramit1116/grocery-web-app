"""A token in every form, and headers that tell the browser to be strict."""
import secrets
from flask import abort, request, session
from core import app
from config import DEPLOYED


def csrf_token():
    if 'csrf' not in session:
        session['csrf'] = secrets.token_urlsafe(24)
    return session['csrf']


app.jinja_env.globals['csrf_token'] = csrf_token


@app.before_request
def check_token():
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        sent = request.form.get('csrf', '')
        if not sent or not secrets.compare_digest(sent.encode(), session.get('csrf', '').encode()):
            abort(400, 'This form is too old. Go back, reload the page and try again.')


@app.after_request
def strict_headers(response):
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'same-origin'
    if DEPLOYED:
        response.headers['Strict-Transport-Security'] = 'max-age=31536000'
    if 'user_id' in session and response.mimetype == 'text/html':
        response.headers['Cache-Control'] = 'no-store'
    return response
