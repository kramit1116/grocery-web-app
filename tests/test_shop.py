"""The whole shop, through its pages. Uses SQLite, or the database in TEST_DATABASE_URL, which must be empty."""
import csv
import io
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ['SQLALCHEMY_DATABASE_URI'] = os.getenv('TEST_DATABASE_URL', 'sqlite://')
os.environ['ADMIN_PASSWORD'] = 'admin-secret'

from app import app  # noqa: E402
from models import db, set_up_database, Category, Order, Product, User  # noqa: E402


@pytest.fixture
def shop():
    with app.app_context():
        db.drop_all()
        set_up_database()
    yield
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


def stock(admin, name='Milk', price='45.5', quantity='5', category='Dairy'):
    admin.post('/category/add', data={'name': category})
    page = admin.post('/product/add', data={'name': name, 'price': price, 'category_id': 1, 'quantity': quantity, 'man_date': '2026-01-01'}, follow_redirects=True)
    assert 'Product added successfully' in page.text


def test_buying_and_exporting(shop):
    admin = login('admin', 'admin-secret')
    stock(admin)
    asha = register()
    assert 'Milk' in asha.get('/').text
    asha.post('/add_to_cart/1', data={'quantity': 3})
    assert '136.5' in asha.get('/cart').text
    page = asha.post('/checkout', follow_redirects=True).text
    assert 'Order placed successfully' in page and '136.5' in page
    with app.app_context():
        assert db.session.get(Product, 1).quantity == 2
        assert Order.query.one().price == 136.5
    answer = asha.get('/export_csv')
    assert answer.headers['Content-Disposition'] == 'attachment; filename=orders.csv'
    rows = list(csv.reader(io.StringIO(answer.text)))
    assert rows[0] == ['Transaction ID', 'DateTime', 'Product Name', 'Quantity', 'Price']
    assert rows[1][2:] == ['Milk', '3', '136.5']
    admin.post('/product/1/edit', data={'name': 'Milk', 'price': '99', 'category_id': 1, 'quantity': 2, 'man_date': '2026-01-01'})
    assert '136.5' in asha.get('/orders').text, 'an old order keeps the price that was paid'


def test_every_search(shop):
    admin = login('admin', 'admin-secret')
    stock(admin)
    asha = register()
    for address in ('/?parameter=cname&query=dai', '/?parameter=pname&query=mil', '/?parameter=price&query=50', '/search?query=mil'):
        assert 'Milk' in asha.get(address).text, address
    for address in ('/?parameter=pname&query=tea', '/?parameter=price&query=10', '/search?query=tea'):
        assert 'Milk' not in asha.get(address).text, address
    assert 'must be a number' in asha.get('/?parameter=price&query=cheap', follow_redirects=True).text


def test_checkout_when_someone_else_was_faster(shop):
    stock(login('admin', 'admin-secret'), quantity='5')
    asha, ravi = register('asha'), register('ravi')
    asha.post('/add_to_cart/1', data={'quantity': 4})
    ravi.post('/add_to_cart/1', data={'quantity': 4})
    asha.post('/checkout')
    page = ravi.post('/checkout', follow_redirects=True)
    assert page.status_code == 200 and 'Not enough stock for Milk' in page.text
    assert 'Milk' in ravi.get('/cart').text
    with app.app_context():
        assert db.session.get(Product, 1).quantity == 1 and Order.query.count() == 1


def test_admin_pages(shop):
    admin = login('admin', 'admin-secret')
    stock(admin, category="Men's </script>")
    page = admin.get('/admin').text
    assert re.search(r'labels: \["Men', page) and "Men's </script>" not in page
    for address in ('/category/1', '/category/1/edit', '/category/1/delete', '/category/add', '/product/add/1', '/product/1/edit', '/product/1/delete'):
        assert admin.get(address).status_code == 200, address
    for address in ('/category/9', '/category/9/edit', '/category/9/delete', '/product/add/9', '/product/9/edit', '/product/9/delete'):
        assert admin.get(address).status_code == 302, address
    assert 'must be unique' in admin.post('/category/add', data={'name': "Men's </script>"}, follow_redirects=True).text
    assert admin.get('/api/categories').json == {'categories': [{'id': 1, 'category': "Men's </script>"}]}
    admin.post('/product/1/delete')
    admin.post('/category/1/delete')
    with app.app_context():
        assert Category.query.count() == 0 and Product.query.count() == 0


def test_who_may_do_what(shop):
    visitor = app.test_client()
    for address in ('/', '/cart', '/orders', '/profile', '/admin', '/export_csv', '/search?query=a'):
        assert visitor.get(address).headers['Location'] == '/login', address
    assert visitor.post('/profile', data={'password': 'a', 'name': 'a'}).headers['Location'] == '/login'
    assert visitor.get('/logout').status_code == 302
    asha = register()
    assert asha.get('/admin').headers['Location'] == '/'
    with app.app_context():
        db.session.delete(User.query.filter_by(username='asha').one())
        db.session.commit()
    assert asha.get('/').headers['Location'] == '/login', 'a login whose user is gone ends quietly'


def test_profile(shop):
    asha = register()
    page = asha.post('/profile', data={'username': 'asha2', 'cpassword': 'pw', 'password': 'new', 'name': 'Asha'}, follow_redirects=True)
    assert 'Profile updated successfully' in page.text
    login('asha2', 'new')


def test_starting_twice_keeps_one_admin(shop):
    with app.app_context():
        set_up_database()
        assert User.query.filter_by(is_admin=True).count() == 1


def test_sample_products(shop):
    run = app.test_cli_runner()
    assert 'Added 4 categories and 16 products' in run.invoke(args=['add-sample-products']).output
    assert run.invoke(args=['add-sample-products']).exit_code != 0
