import os
from core import app
from config import DEPLOYED
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text
from werkzeug.security import generate_password_hash
db = SQLAlchemy(app)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(32), unique=True)
    passhash = db.Column(db.String(), nullable=False)
    name = db.Column(db.String(), nullable=True)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    # A shared one-click account of demo mode.
    is_demo = db.Column(db.Boolean, default=False, server_default=db.false(), nullable=False)

class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(), nullable=False,unique=True)
    # Deleted by the admin, but kept because old bills still point at its products.
    removed = db.Column(db.Boolean, default=False, server_default=db.false(), nullable=False)

    products = db.relationship('Product', backref='category', lazy=True,cascade="all, delete-orphan", order_by='Product.id')

    @property
    def on_sale(self):
        return [product for product in self.products if not product.removed]

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(), nullable=False)
    price = db.Column(db.Float, nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    man_date = db.Column(db.Date, nullable=False)
    unit = db.Column(db.String(20), nullable=True)
    removed = db.Column(db.Boolean, default=False, server_default=db.false(), nullable=False)

    carts = db.relationship('Cart', backref='product', lazy=True, cascade="all, delete-orphan")
    orders = db.relationship('Order', backref='product', lazy=True, cascade="all, delete-orphan")
    photo = db.relationship('ProductPhoto', uselist=False, lazy=True, cascade="all, delete-orphan")

class ProductPhoto(db.Model):
    """A real photo the admin uploaded. Kept in the database: a deployed app cannot save files."""
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), primary_key=True)
    mime = db.Column(db.String(20), nullable=False)
    tag = db.Column(db.String(16), nullable=False)
    # Deferred: a page listing products needs the tag, not the picture itself.
    data = db.deferred(db.Column(db.LargeBinary, nullable=False))

class Cart(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)

class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    datetime = db.Column(db.DateTime, nullable=False)

    user = db.relationship('User')
    orders = db.relationship('Order', backref='transaction', lazy=True, cascade="all, delete-orphan", order_by='Order.id')

    @property
    def total(self):
        return round(sum(order.price for order in self.orders), 2)

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.Integer, db.ForeignKey('transaction.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Float, nullable=False)  # for the whole line
    # What the product was called when it was bought.
    product_name = db.Column(db.String(), nullable=True)

    @property
    def title(self):
        return self.product_name or self.product.name

# Columns added after the first release. A database made before them gets them at start-up.
ADDED_COLUMNS = [User.is_demo, Category.removed, Product.unit, Product.removed, Order.product_name]

def add_missing_columns(connection):
    quote = connection.dialect.identifier_preparer.quote
    for attribute in ADDED_COLUMNS:
        column = attribute.property.columns[0]
        table = column.table.name
        if column.name in {c['name'] for c in inspect(connection).get_columns(table)}:
            continue
        definition = column.type.compile(connection.dialect)
        if not column.nullable:
            definition += ' NOT NULL DEFAULT false'
        connection.execute(text(f'ALTER TABLE {quote(table)} ADD COLUMN {quote(column.name)} {definition}'))
        if attribute is Order.product_name:
            connection.execute(text('UPDATE "order" SET product_name = (SELECT name FROM product WHERE product.id = "order".product_id)'))

def set_up_database():
    """Create the tables and the first admin. Safe when several copies of the app start at the same moment."""
    with db.engine.begin() as connection:
        if connection.dialect.name == 'postgresql':
            connection.execute(text('SELECT pg_advisory_xact_lock(20260204)'))
        db.metadata.create_all(connection)
        add_missing_columns(connection)

        if connection.execute(db.select(User.id).where(User.is_admin, ~User.is_demo)).first():
            return
        password = os.getenv('ADMIN_PASSWORD') or (None if DEPLOYED else '123')
        if not password:
            app.logger.warning('No admin was created: set ADMIN_PASSWORD and restart.')
            return
        connection.execute(db.insert(User).values(
            username='admin', passhash=generate_password_hash(password), is_admin=True, name='Admin'))


with app.app_context():
    set_up_database()
