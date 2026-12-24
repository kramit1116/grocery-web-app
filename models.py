import os
from core import app
from config import DEPLOYED
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from werkzeug.security import generate_password_hash
db = SQLAlchemy(app)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(32), unique=True)
    passhash = db.Column(db.String(), nullable=False)
    name = db.Column(db.String(), nullable=True)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)

class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(), nullable=False,unique=True)

    products = db.relationship('Product', backref='category', lazy=True,cascade="all, delete-orphan")

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(), nullable=False)
    price = db.Column(db.Float, nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    man_date = db.Column(db.Date, nullable=False)

    carts = db.relationship('Cart', backref='product', lazy=True, cascade="all, delete-orphan")
    orders = db.relationship('Order', backref='product', lazy=True, cascade="all, delete-orphan")

class Cart(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)

class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    datetime = db.Column(db.DateTime, nullable=False)

    orders = db.relationship('Order', backref='transaction', lazy=True, cascade="all, delete-orphan")

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.Integer, db.ForeignKey('transaction.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Float, nullable=False)

def set_up_database():
    """Create the tables and the first admin. Safe when several copies of the app start at the same moment."""
    with db.engine.begin() as connection:
        if connection.dialect.name == 'postgresql':
            connection.execute(text('SELECT pg_advisory_xact_lock(20260204)'))
        db.metadata.create_all(connection)

        if connection.execute(db.select(User.id).where(User.is_admin)).first():
            return
        password = os.getenv('ADMIN_PASSWORD') or (None if DEPLOYED else '123')
        if not password:
            app.logger.warning('No admin was created: set ADMIN_PASSWORD and restart.')
            return
        connection.execute(db.insert(User).values(
            username='admin', passhash=generate_password_hash(password), is_admin=True, name='Admin'))


with app.app_context():
    set_up_database()
