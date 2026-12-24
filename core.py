from flask import Flask

# The app lives in its own module so that config, models, api and routes can import it without importing app.py.
app = Flask(__name__)
