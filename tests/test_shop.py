"""The whole shop, through its pages. Uses SQLite, or the database in TEST_DATABASE_URL, which is wiped."""
import csv
import io
import os
import re
import sys
import threading
from datetime import date
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash
from flask.testing import FlaskClient

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ['SQLALCHEMY_DATABASE_URI'] = os.getenv('TEST_DATABASE_URL', 'sqlite://')
os.environ['ADMIN_PASSWORD'] = 'admin-secret'
os.environ['CRON_SECRET'] = 'cron-secret'
os.environ['DEMO'] = ''

from app import app  # noqa: E402
from models import db, set_up_database, Cart, Category, Order, Product, ProductPhoto, Transaction, User  # noqa: E402
from pictures import BY_CATEGORY, BY_NAME, picture_for  # noqa: E402
from routes import rupees  # noqa: E402
from sample import SAMPLE  # noqa: E402

ON_POSTGRES = app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgresql')
PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 100
SAMPLE_PRODUCTS = sum(map(len, SAMPLE.values()))


class Client(FlaskClient):
    """Sends the form token with every POST, as the pages do."""
    def post(self, *args, **kwargs):
        with self.session_transaction() as session:
            token = session.setdefault('csrf', 'test-token')
        kwargs['data'] = {'csrf': token, **kwargs.get('data', {})}
        return super().post(*args, **kwargs)


app.test_client_class = Client


@pytest.fixture
def shop():
    with app.app_context():
        db.drop_all()
        set_up_database()
    yield
    app.config['DEMO'] = False
    with app.app_context():
        db.session.remove()
        db.drop_all()


def login(username, password):
    client = app.test_client()
    page = client.post('/login', data={'username': username, 'password': password}, follow_redirects=True)
    assert 'Logged in successfully' in page.text
    return client


def register(username='asha', password='pw'):
    app.test_client().post('/register', data={'username': username, 'password': password, 'confirm-password': password, 'name': 'Asha'})
    return login(username, password)


def product_form(**changes):
    return {'name': 'Milk', 'price': '45.5', 'category_id': 1, 'quantity': '5', 'man_date': '2026-01-01', 'unit': '', **changes}


def stock(admin, category='Dairy', **changes):
    admin.post('/category/add', data={'name': category})
    page = admin.post('/product/add', data=product_form(**changes), follow_redirects=True)
    assert 'Product added successfully' in page.text


def admin_with_milk(**changes):
    admin = login('admin', 'admin-secret')
    stock(admin, **changes)
    return admin


def get(model, id):
    with app.app_context():
        return db.session.get(model, id)


def count(model):
    with app.app_context():
        return model.query.count()


def test_buying_and_exporting(shop):
    admin = admin_with_milk()
    asha = register()
    assert 'Milk' in asha.get('/').text
    asha.post('/add_to_cart/1', data={'quantity': 3})
    assert '₹136.50' in asha.get('/cart').text
    page = asha.post('/checkout', follow_redirects=True).text
    assert 'Order placed successfully' in page and '₹136.50' in page and 'Bill no. 1' in page
    assert get(Product, 1).quantity == 2
    assert get(Order, 1).price == 136.5
    answer = asha.get('/export_csv')
    assert answer.headers['Content-Disposition'] == 'attachment; filename=orders.csv'
    rows = list(csv.reader(io.StringIO(answer.text)))
    assert rows[0] == ['Transaction ID', 'DateTime', 'Product Name', 'Quantity', 'Price']
    assert rows[1][2:] == ['Milk', '3', '136.5']
    admin.post('/product/1/edit', data=product_form(name='Toned milk', price='99', quantity='2'))
    page = asha.get('/orders').text
    assert '₹136.50' in page and '<td>Milk</td>' in page, 'an old bill keeps the name and price of that day'


def test_deleting_keeps_old_bills(shop):
    admin = admin_with_milk()
    asha = register()
    asha.post('/add_to_cart/1', data={'quantity': 1})
    asha.post('/checkout')
    asha.post('/add_to_cart/1', data={'quantity': 1})
    admin.post('/product/1/delete')
    assert count(Cart) == 0 and count(Order) == 1
    assert 'id="p1"' not in asha.get('/').text and '<td>Milk</td>' in asha.get('/orders').text
    admin.post('/category/1/delete')
    assert '<td>Milk</td>' in asha.get('/orders/1').text
    assert admin.get('/api/categories').json == {'categories': []}
    assert 'Category added' in admin.post('/category/add', data={'name': 'Dairy'}, follow_redirects=True).text


def test_every_search(shop):
    admin_with_milk()
    asha = register()
    card = 'id="p1"'
    for address in ('/?parameter=cname&query=dai', '/?parameter=pname&query=mil', '/?parameter=price&query=50', '/search?query=mil'):
        assert card in asha.get(address).text, address
    for address in ('/?parameter=pname&query=tea', '/?parameter=price&query=10', '/search?query=tea', '/search?query=%25', '/?parameter=cname&query=_'):
        assert card not in asha.get(address).text, address
    for bad in ('cheap', 'nan', 'inf'):
        assert 'must be a number' in asha.get(f'/?parameter=price&query={bad}', follow_redirects=True).text


def test_a_visitor_sees_the_shop_and_keeps_what_they_wanted(shop):
    admin_with_milk()
    register()
    visitor = app.test_client()
    assert 'Milk' in visitor.get('/').text
    answer = visitor.post('/add_to_cart/1', data={'quantity': 2})
    assert answer.headers['Location'] == '/login' and count(Cart) == 0
    page = visitor.post('/login', data={'username': 'asha', 'password': 'pw'}, follow_redirects=True).text
    assert 'Your cart' in page and '₹91' in page


def test_changing_the_cart(shop):
    admin_with_milk()
    asha, ravi = register('asha'), register('ravi')
    asha.post('/add_to_cart/1', data={'quantity': 2})
    asha.post('/cart/1/update', data={'quantity': 2, 'step': 1})
    assert get(Cart, 1).quantity == 3
    asha.post('/cart/1/update', data={'quantity': 5})
    assert get(Cart, 1).quantity == 5
    for bad in ('6', '-1', 'x', '9' * 30):
        asha.post('/cart/1/update', data={'quantity': bad})
        assert get(Cart, 1).quantity == 5, bad
    ravi.post('/cart/1/update', data={'quantity': 1})
    ravi.post('/cart/1/delete')
    assert get(Cart, 1).quantity == 5
    admin = login('admin', 'admin-secret')
    admin.post('/product/1/edit', data=product_form(quantity='2'))
    assert 'Only 2 in stock' in asha.get('/cart').text
    asha.post('/cart/1/update', data={'quantity': 5, 'step': -1})
    assert get(Cart, 1).quantity == 2
    admin.post('/product/1/edit', data=product_form(quantity='5'))
    asha.post('/cart/1/update', data={'quantity': 1, 'step': -1})
    assert count(Cart) == 0
    for bad in ('0', '-3', '1.5', '9' * 30, ''):
        assert asha.post('/add_to_cart/1', data={'quantity': bad}).status_code == 302
    assert asha.post('/add_to_cart/999999999999', data={'quantity': 1}).status_code == 302
    assert count(Cart) == 0


def test_add_returns_to_the_same_place_and_only_on_this_site(shop):
    admin_with_milk()
    asha = register()
    assert asha.post('/add_to_cart/1', data={'quantity': 1, 'next': '/search?query=mil'}).headers['Location'] == '/search?query=mil#p1'
    for bad in ('https://example.com', '//example.com', '/\\example.com', '/\t/example.com'):
        assert asha.post('/add_to_cart/1', data={'quantity': 1, 'next': bad}).headers['Location'] == '/#p1'


def test_checkout_when_someone_else_was_faster(shop):
    admin_with_milk()
    asha, ravi = register('asha'), register('ravi')
    asha.post('/add_to_cart/1', data={'quantity': 4})
    ravi.post('/add_to_cart/1', data={'quantity': 4})
    asha.post('/checkout')
    page = ravi.post('/checkout', follow_redirects=True)
    assert page.status_code == 200 and 'Not enough stock for Milk' in page.text
    assert 'Milk' in ravi.get('/cart').text
    assert get(Product, 1).quantity == 1 and count(Order) == 1 and count(Transaction) == 1


def at_the_same_moment(clients, address):
    start = threading.Barrier(len(clients))

    def go(client):
        start.wait()
        client.post(address)

    threads = [threading.Thread(target=go, args=(client,)) for client in clients]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


@pytest.mark.skipif(not ON_POSTGRES, reason='needs a database with real concurrent writers')
def test_two_people_cannot_both_buy_the_last_one(shop):
    admin = admin_with_milk(quantity='1')
    asha, ravi = register('asha'), register('ravi')
    for attempt in range(1, 9):
        asha.post('/add_to_cart/1', data={'quantity': 1})
        ravi.post('/add_to_cart/1', data={'quantity': 1})
        at_the_same_moment([asha, ravi], '/checkout')
        assert get(Product, 1).quantity == 0
        assert count(Order) == attempt
        with app.app_context():
            db.session.execute(db.delete(Cart))
            db.session.commit()
        admin.post('/product/1/edit', data=product_form(quantity='1'))


@pytest.mark.skipif(not ON_POSTGRES, reason='needs a database with real concurrent writers')
def test_a_double_click_orders_once_and_adds_up(shop):
    admin_with_milk(quantity='100')
    asha = register()
    twin = login('asha', 'pw')
    for attempt in range(1, 9):
        for client in (asha, twin):
            client.post('/add_to_cart/1', data={'quantity': 1})
        at_the_same_moment([asha, twin], '/checkout')
        assert count(Order) == attempt and get(Product, 1).quantity == 100 - 2 * attempt
    start = threading.Barrier(2)

    def add(client):
        start.wait()
        client.post('/add_to_cart/1', data={'quantity': 2})

    threads = [threading.Thread(target=add, args=(client,)) for client in (asha, twin)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    with app.app_context():
        assert [item.quantity for item in Cart.query] == [4]


def test_admin_pages(shop):
    admin = admin_with_milk(category="Men's </script>")
    page = admin.get('/admin').text
    assert re.search(r'"labels": \["Men', page) and "Men's </script>" not in page
    for address in ('/admin', '/category/1', '/category/1/edit', '/category/1/delete', '/category/add', '/product/add/1', '/product/1/edit', '/product/1/delete'):
        assert admin.get(address).status_code == 200, address
    for address in ('/category/9', '/category/9/edit', '/category/9/delete', '/product/add/9', '/product/9/edit', '/product/9/delete', '/category/99999999999'):
        assert admin.get(address).status_code == 302, address
    assert 'must be unique' in admin.post('/category/add', data={'name': "men's </SCRIPT>"}, follow_redirects=True).text
    assert admin.get('/api/categories').json == {'categories': [{'id': 1, 'category': "Men's </script>"}]}
    admin.post('/product/1/delete')
    admin.post('/category/1/delete')
    assert count(Category) == 0 and count(Product) == 0


def test_wrong_input_for_a_product(shop):
    admin = admin_with_milk()
    for changes in ({'price': 'nan'}, {'price': 'inf'}, {'price': '-1'}, {'price': '1e9'}, {'quantity': '9' * 30}, {'quantity': '1.5'},
                    {'man_date': '2999-01-01'}, {'man_date': 'soon'}, {'name': ''}, {'name': 'x' * 61}, {'category_id': 'abc'}, {'category_id': '99999999999'}):
        for address in ('/product/add', '/product/1/edit'):
            page = admin.post(address, data=product_form(**changes), follow_redirects=True)
            assert page.status_code == 200 and 'successfully' not in page.text, (address, changes)
    assert count(Product) == 1
    admin.post('/category/add', data={'name': 'x' * 41})
    assert count(Category) == 1
    admin.post('/product/1/restock', data={'add': 7})
    admin.post('/product/1/restock', data={'add': -7})
    assert get(Product, 1).quantity == 12


def test_photos(shop):
    admin = admin_with_milk()
    assert 'pictures/milk.svg' in admin.get('/category/1').text

    def upload(data, filename):
        return admin.post('/product/1/edit', data=product_form(photo=(io.BytesIO(data), filename)),
                          content_type='multipart/form-data', follow_redirects=True).text

    assert 'must be a JPEG' in upload(b'<svg onload="alert(1)">', 'cow.png')
    assert '1 MB or smaller' in upload(PNG + b'0' * 1024 * 1024, 'big.png')
    assert 'too big' in upload(PNG + b'0' * 3 * 1024 * 1024, 'huge.png')
    assert count(ProductPhoto) == 0
    assert 'edited successfully' in upload(PNG, 'cow.gif')
    address = re.search(r'/photo/1\?v=\w+', admin.get('/category/1').text).group()
    answer = app.test_client().get(address)
    assert answer.data == PNG and answer.mimetype == 'image/png' and 'immutable' in answer.headers['Cache-Control']
    assert app.test_client().get(address, headers={'If-None-Match': answer.headers['ETag']}).status_code == 304
    upload(b'RIFF0000WEBPnew', 'new.webp')
    assert app.test_client().get('/photo/1').mimetype == 'image/webp'
    admin.post('/product/1/edit', data=product_form(remove_photo='1'))
    assert count(ProductPhoto) == 0 and app.test_client().get('/photo/1').status_code == 404


def test_who_may_do_what(shop):
    admin_with_milk()
    visitor = app.test_client()
    for address in ('/cart', '/orders', '/orders/1', '/profile', '/admin', '/export_csv', '/category/add', '/product/1/edit'):
        assert visitor.get(address).headers['Location'] == '/login', address
    assert visitor.post('/profile', data={'password': 'a', 'name': 'a'}).headers['Location'] == '/login'
    for address in ('/product/add', '/product/1/delete', '/category/1/delete', '/product/1/restock', '/checkout'):
        assert visitor.post(address).headers['Location'] == '/login', address
    asha, ravi = register('asha'), register('ravi')
    assert asha.get('/admin').headers['Location'] == '/'
    asha.post('/product/1/delete')
    assert count(Product) == 1
    asha.post('/add_to_cart/1', data={'quantity': 1})
    asha.post('/checkout')
    assert ravi.get('/orders/1').status_code == 404
    with app.app_context():
        db.session.execute(db.delete(Order))
        db.session.execute(db.delete(Transaction))
        db.session.delete(User.query.filter_by(username='asha').one())
        db.session.commit()
    assert asha.get('/cart').headers['Location'] == '/login', 'a login whose user is gone ends quietly'


def test_forms_need_the_token(shop):
    admin_with_milk()
    raw = app.test_client()
    raw.post('/login', data={'username': 'admin', 'password': 'admin-secret'})
    answer = FlaskClient.post(raw, '/product/1/delete')
    assert answer.status_code == 400 and count(Product) == 1
    assert FlaskClient.post(raw, '/product/1/delete', data={'csrf': 'guess'}).status_code == 400
    assert raw.get('/logout').status_code == 405
    assert raw.get('/admin').status_code == 200, 'still logged in'


def test_login_does_not_tell_which_names_exist(shop):
    register()
    pages = [app.test_client().post('/login', data={'username': name, 'password': 'no'}, follow_redirects=True).text
             for name in ('asha', 'nobody')]
    assert all('Wrong username or password.' in page for page in pages)
    for data in ({'username': 'x' * 33, 'password': 'a', 'confirm-password': 'a'}, {'username': 'asha', 'password': 'a', 'confirm-password': 'a'},
                 {'username': 'ravi', 'password': 'a', 'confirm-password': 'b'}):
        assert 'successfully' not in app.test_client().post('/register', data=data, follow_redirects=True).text
    assert count(User) == 2


def test_profile(shop):
    asha = register()
    page = asha.post('/profile', data={'username': 'asha2', 'cpassword': 'pw', 'password': 'new', 'name': 'Asha'}, follow_redirects=True)
    assert 'Profile updated successfully' in page.text
    asha.post('/profile', data={'username': 'asha2', 'cpassword': 'new', 'password': '', 'name': 'Asha V'})
    assert 'Asha V' in login('asha2', 'new').get('/profile').text


def demo_client(role):
    client = app.test_client()
    page = client.post(f'/demo-login/{role}', follow_redirects=True)
    assert 'Logged in successfully' in page.text
    return client


def test_no_demo_unless_asked(shop):
    visitor = app.test_client()
    assert 'Just looking' not in visitor.get('/login').text
    assert visitor.post('/demo-login/admin').status_code == 404
    assert visitor.get('/internal/reset-demo', headers={'Authorization': 'Bearer cron-secret'}).status_code == 404


def test_demo(shop):
    app.config['DEMO'] = True
    bearer = {'Authorization': 'Bearer cron-secret'}
    visitor = app.test_client()
    for headers in ({}, {'Authorization': 'Bearer wrong'}):
        assert visitor.get('/internal/reset-demo', headers=headers).status_code == 401
    assert visitor.get('/internal/reset-demo', headers=bearer).status_code == 200
    assert 'Just looking' in visitor.get('/login').text
    asha, admin = demo_client('customer'), demo_client('admin')
    assert asha.get('/orders').text.count('class="bill"') == 3
    page = asha.post('/profile', data={'username': 'mine', 'cpassword': 'x', 'password': 'y', 'name': 'z'}, follow_redirects=True).text
    assert 'cannot be changed' in page and 'value="demo-customer"' in page
    ravi = register('ravi')
    admin.post('/product/1/delete')
    ravi.post('/add_to_cart/2', data={'quantity': 1})
    ravi.post('/checkout')
    assert 'A customer' in admin.get('/admin').text, 'demo visitors do not see who else registered'
    admin.post('/category/add', data={'name': 'Junk'})
    assert visitor.get('/internal/reset-demo', headers=bearer).status_code == 200
    with app.app_context():
        assert Product.query.count() == SAMPLE_PRODUCTS and Category.query.count() == len(SAMPLE)
        assert Transaction.query.count() == 3 and User.query.count() == 4
        assert max(t.datetime.date() for t in Transaction.query) > date(2026, 1, 1)
    assert login('ravi', 'pw') and login('admin', 'admin-secret')
    app.config['DEMO'] = False
    assert admin.get('/admin').headers['Location'] == '/login', 'demo logins end with demo mode'


def test_starting_twice_keeps_one_admin(shop):
    with app.app_context():
        set_up_database()
        assert User.query.filter_by(is_admin=True).count() == 1


OLD_SCHEMA = '''
CREATE TABLE "user" (id {key}, username VARCHAR(32) UNIQUE, passhash VARCHAR NOT NULL, name VARCHAR, is_admin BOOLEAN NOT NULL);
CREATE TABLE category (id {key}, name VARCHAR NOT NULL UNIQUE);
CREATE TABLE product (id {key}, name VARCHAR NOT NULL, price FLOAT NOT NULL, category_id INTEGER NOT NULL REFERENCES category (id),
    quantity INTEGER NOT NULL, man_date DATE NOT NULL);
CREATE TABLE cart (id {key}, user_id INTEGER NOT NULL REFERENCES "user" (id), product_id INTEGER NOT NULL REFERENCES product (id), quantity INTEGER NOT NULL);
CREATE TABLE "transaction" (id {key}, user_id INTEGER NOT NULL REFERENCES "user" (id), datetime TIMESTAMP NOT NULL);
CREATE TABLE "order" (id {key}, transaction_id INTEGER NOT NULL REFERENCES "transaction" (id), product_id INTEGER NOT NULL REFERENCES product (id),
    quantity INTEGER NOT NULL, price FLOAT NOT NULL);
INSERT INTO "user" (username, passhash, name, is_admin) VALUES ('old', 'x', 'Old', TRUE);
INSERT INTO category (name) VALUES ('Dairy');
INSERT INTO product (name, price, category_id, quantity, man_date) VALUES ('Milk', 66, 1, 5, '2026-01-01');
INSERT INTO "transaction" (user_id, datetime) VALUES (1, '2026-02-01 10:00:00');
INSERT INTO "order" (transaction_id, product_id, quantity, price) VALUES (1, 1, 2, 132)
'''


def test_a_database_from_the_first_release_is_upgraded(shop):
    with app.app_context():
        db.drop_all()
        with db.engine.begin() as connection:
            for statement in OLD_SCHEMA.format(key='SERIAL PRIMARY KEY' if ON_POSTGRES else 'INTEGER PRIMARY KEY').split(';'):
                connection.exec_driver_sql(statement)
        set_up_database()
        set_up_database()
        assert Order.query.one().product_name == 'Milk'
        product = db.session.get(Product, 1)
        assert product.removed is False and product.unit is None
        assert User.query.one().is_demo is False, 'no second admin, and nothing lost'


def test_sample_products(shop):
    run = app.test_cli_runner()
    assert f'Added {len(SAMPLE)} categories and {SAMPLE_PRODUCTS} products' in run.invoke(args=['add-sample-products']).output
    assert run.invoke(args=['add-sample-products']).exit_code != 0


def test_a_drawing_for_every_name():
    for name, expected in {'Banana (dozen)': 'banana', 'Kela': 'banana', 'आलू': 'potato', 'Pyaz 1kg': 'onion', 'Amul Doodh': 'milk',
                           'Banana chips': 'chips', 'Mango juice': 'juice', 'Mustard oil': 'oil', 'Shimla mirch': 'capsicum',
                           'Apple, Shimla (1 kg)': 'apple', 'Lal mirch powder': 'chilli_powder', 'Hari mirch': 'chilli', 'Patta gobi': 'cabbage',
                           'Phool gobi': 'cauliflower', 'Butter cookies': 'biscuit', 'Coconut oil': 'oil', 'Toor dal': 'dal', 'Steel wool': 'bag',
                           'Pineapple': 'pineapple', 'Tea (250 g)': 'tea', 'Steam iron': 'bag'}.items():
        assert picture_for(name) == expected, name
    assert picture_for('Mystery thing', 'Vegetables') == 'cauliflower'
    assert picture_for('Mystery thing', 'Odds') == 'bag'
    drawings = Path(__file__).parent.parent / 'static' / 'pictures'
    for picture, _ in BY_NAME + BY_CATEGORY:
        assert (drawings / f'{picture}.svg').exists(), picture
    for category, items in SAMPLE.items():
        for name, *_ in items:
            assert picture_for(name, category) != 'bag', name


def test_rupees():
    assert [rupees(v) for v in (0, 45.5, 1000, 1234567, 136.499999)] == ['₹0', '₹45.50', '₹1,000', '₹12,34,567', '₹136.50']


def test_demo_admin_cannot_upload(shop, monkeypatch):
    stock(login('admin', 'admin-secret'))
    monkeypatch.setitem(app.config, 'DEMO', True)
    with app.app_context():
        db.session.add(User(username='demo-x', passhash=generate_password_hash('pw'), is_admin=True, is_demo=True))
        db.session.commit()
    page = login('demo-x', 'pw').post('/product/1/edit', data=product_form(photo=(io.BytesIO(b'\x89PNG\r\n\x1a\n'), 'a.png')), follow_redirects=True)
    assert 'switched off' in page.text and count(ProductPhoto) == 0
