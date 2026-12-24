from dotenv import load_dotenv
import os
from core import app

load_dotenv()

DEPLOYED = bool(os.getenv('VERCEL'))


def database_uri():
    uri = os.getenv('SQLALCHEMY_DATABASE_URI') or os.getenv('DATABASE_URL')
    if not uri:
        if DEPLOYED:
            raise RuntimeError('Set DATABASE_URL: a deployed copy cannot keep its data in a SQLite file.')
        uri = 'sqlite:///db.sqlite3'
    # Hosts hand out postgres:// addresses, which SQLAlchemy does not accept.
    if uri.startswith('postgres://'):
        uri = uri.replace('postgres://', 'postgresql://', 1)
    return uri


def secret_key():
    key = os.getenv('SECRET_KEY')
    if not key and DEPLOYED:
        raise RuntimeError('Set SECRET_KEY: without it nobody stays logged in.')
    return key or 'only-for-development'


app.config['SECRET_KEY'] = secret_key()
app.config['SQLALCHEMY_DATABASE_URI'] = database_uri()
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = DEPLOYED
if app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgresql'):
    # A hosted database closes idle connections, so test each one before using it.
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'pool_pre_ping': True, 'pool_recycle': 280, 'pool_size': 2, 'max_overflow': 3}
