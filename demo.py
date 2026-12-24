"""Demo mode (DEMO=1): one-click logins, sample data, and a reset every night."""
import secrets
from datetime import timedelta
from flask import abort, request
from sqlalchemy import text
from werkzeug.security import generate_password_hash
from core import app
from models import db, User, Category, Product, ProductPhoto, Cart, Order, Transaction
from routes import now
from sample import add_missing_samples

ROLES = {
    'customer': ('demo-customer', 'Asha Verma', False),
    'admin': ('demo-admin', 'Shopkeeper', True),
}

# days ago, hour, minute, then what was bought
PAST_ORDERS = [
    (19, 10, 12, [('Atta (5 kg)', 1), ('Toor dal (1 kg)', 1), ('Mustard oil (1 litre)', 1), ('Chai patti (500 g)', 1)]),
    (6, 18, 40, [('Milk (1 litre)', 2), ('Banana (dozen)', 1), ('Potato (1 kg)', 2), ('Onion (1 kg)', 1), ('Tomato (1 kg)', 1)]),
    (1, 9, 5, [('Curd (400 g)', 1), ('Paneer (200 g)', 2), ('Spinach (bunch)', 2), ('Parle-G biscuits (800 g)', 1)]),
]


def demo_user(role):
    username, name, is_admin = ROLES[role]
    user = User.query.filter_by(is_demo=True, is_admin=is_admin).first()
    if not user:
        while User.query.filter_by(username=username).first():
            username = f'demo-{secrets.token_hex(3)}'
        # A password nobody knows: the only way in is the demo button, which is gone when demo mode is off.
        user = User(username=username, name=name, is_admin=is_admin, is_demo=True,
                    passhash=generate_password_hash(secrets.token_urlsafe(32)))
        db.session.add(user)
    return user


def add_past_orders(customer):
    by_name = {product.name: product for product in Product.query.filter_by(removed=False)}
    today = now()
    for days, hour, minute, items in PAST_ORDERS:
        when = (today - timedelta(days=days)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        bill = Transaction(user=customer, datetime=when)
        for name, quantity in items:
            product = by_name[name]
            bill.orders.append(Order(product=product, product_name=name, quantity=quantity, price=product.price * quantity))
        db.session.add(bill)


def lock_demo():
    """Only one copy of the app builds the demo at a time. The lock is released by the commit."""
    if db.engine.dialect.name == 'postgresql':
        db.session.execute(text('SELECT pg_advisory_xact_lock(20260205)'))


def set_up_demo():
    """Fill the demo the first time. Nothing that is already in the shop is changed or removed."""
    lock_demo()
    if not User.query.filter_by(is_demo=True).first():
        add_missing_samples()
        demo_user('admin')
        add_past_orders(demo_user('customer'))
    db.session.commit()


def reset_demo():
    """Put the shop back to the sample data. Admins and registered accounts stay; their carts and orders do not."""
    lock_demo()
    for model in (Cart, Order, Transaction, ProductPhoto, Product, Category):
        db.session.execute(db.delete(model))
    db.session.expire_all()
    add_missing_samples()
    demo_user('admin')
    add_past_orders(demo_user('customer'))
    db.session.commit()


@app.route('/internal/reset-demo')
def reset_demo_route():
    secret = app.config['CRON_SECRET']
    given = request.headers.get('Authorization', '')
    if not app.config['DEMO']:
        abort(404)
    if not secret or not secrets.compare_digest(given.encode(), f'Bearer {secret}'.encode()):
        abort(401)
    reset_demo()
    return {'reset': True}


if app.config['DEMO']:
    with app.app_context():
        set_up_demo()
