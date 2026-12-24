from flask import Response,render_template,request,redirect,url_for,flash,session,abort
from models import db, User, Product, ProductPhoto, Category, Order, Cart, Transaction
from werkzeug.security import generate_password_hash,check_password_hash
from sqlalchemy.exc import IntegrityError
from functools import wraps
from datetime import datetime
from core import app
from pictures import picture_for
import csv
import hashlib
import io
import math
import pytz
import re

LOW_STOCK = 5
MAX_PRICE = 100000
MAX_QUANTITY = 100000
MAX_PHOTO = 1024 * 1024
app.jinja_env.globals['low_stock'] = LOW_STOCK

def now():
    """The time in India: a server's own clock usually runs on UTC."""
    return datetime.now(pytz.timezone('Asia/Kolkata')).replace(tzinfo=None)

def current_user():
    """The logged-in user, or None. Forgets a login whose user no longer exists."""
    user = db.session.get(User, session['user_id']) if 'user_id' in session else None
    if user and user.is_demo and not app.config['DEMO']:
        user = None
    if not user:
        session.pop('user_id', None)
    return user

# ---- how things are shown ----

@app.template_filter('rupees')
def rupees(value):
    """1234567.5 -> ₹12,34,567.50: Indian grouping, paise only when there are some."""
    whole, paise = f'{abs(value):.2f}'.split('.')
    head, tail = whole[:-3], whole[-3:]
    if head:
        tail = re.sub(r'(?<=\d)(?=(\d\d)+$)', ',', head) + ',' + tail
    return ('-' if value < 0 else '') + '₹' + tail + ('' if paise == '00' else '.' + paise)

@app.template_filter('short_name')
def short_name(product):
    """'Potato (1 kg)' -> 'Potato': the part in brackets is shown as the unit."""
    name = product if isinstance(product, str) else product.name
    return re.sub(r'\s*\([^()]*\)\s*$', '', name) or name

@app.template_filter('unit_of')
def unit_of(product):
    if product.unit:
        return product.unit
    found = re.search(r'\(([^()]*)\)\s*$', product.name)
    return found.group(1) if found else ''

@app.template_filter('picture')
def picture(product):
    """The uploaded photo if there is one, otherwise the drawing that suits the name."""
    if product.photo:
        return url_for('product_photo', id=product.id, v=product.photo.tag)
    return url_for('static', filename=f'pictures/{picture_for(product.name, product.category.name)}.svg')

@app.context_processor
def shop_context():
    user = current_user()
    count = 0
    if user and not user.is_admin:
        count = db.session.query(db.func.coalesce(db.func.sum(Cart.quantity), 0)).filter(Cart.user_id == user.id).scalar()
    return {'user': user, 'cart_count': count, 'demo': app.config['DEMO']}

@app.route('/photo/<int:id>')
def product_photo(id):
    photo = db.session.get(ProductPhoto, id)
    if not photo:
        abort(404)
    response = Response(photo.data, mimetype=photo.mime)
    response.set_etag(photo.tag)
    # The address carries the tag, so a new photo gets a new address and this one can be kept for long.
    if request.args.get('v') == photo.tag:
        response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    else:
        response.headers['Cache-Control'] = 'public, no-cache'
    return response.make_conditional(request)

# ---- accounts ----

def log_in(user):
    """Start a fresh session, and put in the cart what the visitor wanted before logging in."""
    wanted = session.get('wanted')
    session.clear()
    session['user_id'] = user.id
    flash('Logged in successfully.', 'success')
    if user.is_admin:
        return redirect(url_for('admin'))
    if wanted:
        add_item(user.id, *wanted)
        return redirect(url_for('cart'))
    return redirect(url_for('index'))

@app.route('/login')
def login():
    return render_template('login.html')

@app.route('/login', methods=['POST'])
def login_post():
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')

    if not username or not password:
        flash('Please enter both username and password.', 'error')
        return redirect(url_for('login'))
    user = User.query.filter_by(username=username[:32]).first()
    # One message for both mistakes, so nobody can find out which usernames exist.
    if not user or len(password) > 128 or not check_password_hash(user.passhash, password):
        flash('Wrong username or password.', 'error')
        return redirect(url_for('login'))
    return log_in(user)

@app.route('/demo-login/<any(customer, admin):role>', methods=['POST'])
def demo_login(role):
    if not app.config['DEMO']:
        abort(404)
    from demo import demo_user
    user = demo_user(role)
    db.session.commit()
    return log_in(user)

@app.route('/register')
def register():
    return render_template('register.html')

@app.route('/register', methods=['POST'])
def register_post():
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    confirm_password = request.form.get('confirm-password', '')
    name = request.form.get('name', '').strip()
    problem = None
    if not username or not password or not confirm_password:
        problem = 'Please fill out all required fields.'
    elif len(username) > 32:
        problem = 'A username can be at most 32 characters.'
    elif len(password) > 128:
        problem = 'A password can be at most 128 characters.'
    elif len(name) > 60:
        problem = 'A name can be at most 60 characters.'
    elif password != confirm_password:
        problem = 'The two passwords do not match.'
    elif User.query.filter_by(username=username).first():
        problem = 'That username is taken.'
    if not problem:
        db.session.add(User(username=username, passhash=generate_password_hash(password), name=name))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            problem = 'That username is taken.'
    if problem:
        flash(problem, 'error')
        return render_template('register.html', username=username, name=name)
    flash('Account created successfully. You can log in now.', 'success')
    return redirect(url_for('login'))

def auth_required(func):
    @wraps(func)
    def inner(*args, **kwargs):
        if current_user():
            return func(*args, **kwargs)
        else:
            flash('Please log in to continue.', 'error')
            return redirect(url_for('login'))
    return inner

def admin_required(func):
    @wraps(func)
    def inner(*args, **kwargs):
        user = current_user()
        if not user:
            flash('Please log in to continue.', 'error')
            return redirect(url_for('login'))
        if not user.is_admin:
            flash('You are not authorized to access this page.', 'error')
            return redirect(url_for('index'))
        return func(*args, **kwargs)
    return inner

@app.route('/profile')
@auth_required
def profile():
    return render_template('profile.html')

@app.route('/profile', methods=["POST"])
@auth_required
def profile_post():
    user = current_user()
    if user.is_demo:
        flash('The demo accounts cannot be changed.', 'error')
        return redirect(url_for('profile'))
    username = request.form.get('username', '').strip()
    cpassword = request.form.get('cpassword', '')
    password = request.form.get('password', '')
    name = request.form.get('name', '').strip()

    if not username or not cpassword:
        flash('Please fill all the required fields.', 'error')
        return redirect(url_for('profile'))
    if len(username) > 32 or len(password) > 128 or len(name) > 60:
        flash('That is too long: 32 characters for a username, 60 for a name, 128 for a password.', 'error')
        return redirect(url_for('profile'))
    if len(cpassword) > 128 or not check_password_hash(user.passhash, cpassword):
        flash('Your current password is not right.', 'error')
        return redirect(url_for('profile'))
    if user.username != username and User.query.filter_by(username=username).first():
        flash('That username is taken.', 'error')
        return redirect(url_for('profile'))

    user.username = username
    user.name = name
    # An empty new password keeps the old one.
    if password:
        user.passhash = generate_password_hash(password)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash('That username is taken.', 'error')
        return redirect(url_for('profile'))
    flash('Profile updated successfully.', 'success')
    return redirect(url_for('profile'))

@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    flash('Logged out successfully.', 'success')
    return redirect(url_for('index'))

# ---- admin ----

def live_categories():
    return Category.query.filter_by(removed=False).order_by(Category.id).all()

def get_category(category_id):
    category = db.session.get(Category, category_id) if 0 < category_id < 2**31 else None
    return category if category and not category.removed else None

def get_product(id):
    product = db.session.get(Product, id) if 0 < id < 2**31 else None
    return product if product and not product.removed else None

def missing(what, endpoint='admin'):
    flash(f'{what} does not exist.', 'error')
    return redirect(url_for(endpoint))

def customer_name(transaction):
    """Demo visitors share the admin account, so it does not show who else has registered."""
    viewer = current_user()
    buyer = transaction.user
    if viewer.is_demo and not buyer.is_demo and buyer.id != viewer.id:
        return 'A customer'
    return buyer.name or buyer.username

app.jinja_env.globals['customer_name'] = customer_name

@app.route('/admin')
@admin_required
def admin():
    categories = live_categories()
    products = [product for category in categories for product in category.on_sale]
    today = now().date()
    start = datetime.combine(today, datetime.min.time())
    todays = Transaction.query.filter(Transaction.datetime >= start).all()
    return render_template('admin.html', categories=categories, products=products,
                           low=sorted((p for p in products if p.quantity <= LOW_STOCK), key=lambda p: p.quantity),
                           stock_value=sum(p.price * p.quantity for p in products),
                           todays_orders=len(todays), todays_sales=sum(t.total for t in todays),
                           recent=Transaction.query.order_by(Transaction.datetime.desc()).limit(6).all(),
                           category_names=[c.name for c in categories], category_sizes=[len(c.on_sale) for c in categories])

@app.route('/product/<int:id>/restock', methods=['POST'])
@admin_required
def restock_product(id):
    product = get_product(id)
    if not product:
        return missing('Product')
    add = request.form.get('add', type=int)
    if add is None or not 0 < add <= MAX_QUANTITY:
        flash(f'Add between 1 and {MAX_QUANTITY} items.', 'error')
        return redirect(url_for('admin'))
    # One statement, so a sale at the same moment is not undone.
    db.session.execute(db.update(Product).where(Product.id == id).values(quantity=Product.quantity + add))
    db.session.commit()
    flash(f'Stock of {product.name} updated successfully.', 'success')
    return redirect(url_for('admin'))

@app.route('/category/add')
@admin_required
def add_category():
    return render_template('category/add.html')

def category_name_problem(name, category_id=None):
    if not name:
        return 'Category name is required.'
    if len(name) > 40:
        return 'A category name can be at most 40 characters.'
    if Category.query.filter(db.func.lower(Category.name) == name.lower(), Category.id != category_id, Category.removed.is_(False)).first():
        return 'Category name must be unique.'

@app.route('/category/add', methods=['POST'])
@admin_required
def add_category_post():
    name = request.form.get('name', '').strip()
    problem = category_name_problem(name)
    if not problem:
        db.session.add(Category(name=name))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            problem = 'Category name must be unique.'
    if problem:
        flash(problem, 'error')
        return redirect(url_for('add_category'))
    flash('Category added successfully.', 'success')
    return redirect(url_for('admin'))

@app.route('/category/<int:category_id>')
@admin_required
def show_category(category_id):
    category = get_category(category_id)
    if not category:
        return missing('Category')
    return render_template('category/show.html',category=category)

@app.route('/category/<int:category_id>/edit')
@admin_required
def edit_category(category_id):
    category = get_category(category_id)
    if not category:
        return missing('Category')
    return render_template('category/edit.html',category=category)

@app.route('/category/<int:category_id>/edit', methods=['POST'])
@admin_required
def edit_category_post(category_id):
    category = get_category(category_id)
    if not category:
        return missing('Category')
    name = request.form.get('name', '').strip()
    problem = category_name_problem(name, category_id)
    if not problem:
        category.name = name
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            problem = 'Category name must be unique.'
    if problem:
        flash(problem, 'error')
        return redirect(url_for('edit_category', category_id=category_id))
    flash('Category updated successfully.', 'success')
    return redirect(url_for('admin'))

@app.route('/category/<int:category_id>/delete')
@admin_required
def delete_category(category_id):
    category = get_category(category_id)
    if not category:
        return missing('Category')
    return render_template('category/delete.html',category=category)

def remove_product(product):
    """Take a product out of the shop. If it was ever sold, the row stays so that old bills stay whole."""
    db.session.execute(db.delete(Cart).where(Cart.product_id == product.id))
    db.session.execute(db.delete(ProductPhoto).where(ProductPhoto.product_id == product.id))
    db.session.expire(product, ['carts', 'photo'])
    if Order.query.filter_by(product_id=product.id).first():
        product.removed = True
    else:
        db.session.delete(product)

@app.route('/category/<int:category_id>/delete',methods= ['POST'])
@admin_required
def delete_category_post(category_id):
    category = get_category(category_id)
    if not category:
        return missing('Category')
    products = list(category.products)
    for product in products:
        remove_product(product)
    db.session.flush()
    db.session.expire(category, ['products'])
    if category.products:
        category.removed = True
        # Frees the name for a new category.
        category.name = f'{category.name} (removed {category.id})'
    else:
        db.session.delete(category)
    db.session.commit()
    flash('Category deleted successfully.', 'success')
    return redirect(url_for('admin'))

def photo_type(data):
    """Decided by the first bytes of the file, not by its name."""
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'

def read_product_form():
    """(values, photo, problem) from the add and edit forms. photo is (mime, bytes) or None."""
    values = {key: request.form.get(key, '').strip() for key in ('name', 'price', 'category_id', 'quantity', 'man_date', 'unit')}
    if not all(values[key] for key in ('name', 'price', 'quantity', 'man_date')):
        return values, None, 'Please fill all the required fields.'
    if len(values['name']) > 60 or len(values['unit']) > 20:
        return values, None, 'A name can be at most 60 characters and a unit at most 20.'
    try:
        price = float(values['price'])
        quantity = int(values['quantity'])
        man_date = datetime.strptime(values['man_date'], '%Y-%m-%d').date()
    except ValueError:
        return values, None, 'Please enter valid values for price, quantity and date.'
    if not math.isfinite(price) or price < 0 or quantity < 0:
        return values, None, 'Price and quantity must be non-negative.'
    if price > MAX_PRICE or quantity > MAX_QUANTITY:
        return values, None, f'Price and quantity can be at most {MAX_PRICE}.'
    if man_date > now().date():
        return values, None, 'Manufacture date cannot be in the future.'
    values.update(price=round(price, 2), quantity=quantity, man_date=man_date, unit=values['unit'] or None)

    photo = None
    file = request.files.get('photo')
    if file and file.filename and current_user().is_demo:
        return values, None, 'The demo shop keeps its drawings: photo uploads are switched off here.'
    if file and file.filename:
        data = file.read(MAX_PHOTO + 1)
        if len(data) > MAX_PHOTO:
            return values, None, 'The photo must be 1 MB or smaller.'
        mime = photo_type(data)
        if not mime:
            return values, None, 'The photo must be a JPEG, PNG or WebP picture.'
        photo = (mime, data)
    return values, photo, None

def save_photo(product, photo):
    mime, data = photo
    if not product.photo:
        product.photo = ProductPhoto()
    product.photo.mime = mime
    product.photo.data = data
    product.photo.tag = hashlib.sha256(data).hexdigest()[:16]

def chosen_category(value):
    return get_category(int(value)) if value.isascii() and value.isdigit() and len(value) < 10 else None

@app.route('/product/add/<int:category_id>')
@admin_required
def add_product(category_id):
    category = get_category(category_id)
    if not category:
        return missing('Category')
    return render_template('product/add.html',category=category, categories=live_categories(),today=now().date())

@app.route('/product/add', methods=['POST'])
@admin_required
def add_product_post():
    values, photo, problem = read_product_form()
    category = chosen_category(values['category_id'])
    if not category:
        return missing('Category')
    if problem:
        flash(problem, 'error')
        return render_template('product/add.html', category=category, categories=live_categories(), today=now().date(), typed=request.form)
    product = Product(name=values['name'], price=values['price'], category=category, quantity=values['quantity'],
                      man_date=values['man_date'], unit=values['unit'])
    db.session.add(product)
    if photo:
        save_photo(product, photo)
    db.session.commit()
    flash('Product added successfully.', 'success')
    return redirect(url_for('show_category', category_id=category.id))

@app.route('/product/<int:id>/edit')
@admin_required
def edit_product(id):
    product = get_product(id)
    if not product:
        return missing('Product')
    return render_template('product/edit.html',product=product, categories=live_categories(), today=now().date())

@app.route('/product/<int:id>/edit', methods=['POST'])
@admin_required
def edit_product_post(id):
    product = get_product(id)
    if not product:
        return missing('Product')
    values, photo, problem = read_product_form()
    category = chosen_category(values['category_id'])
    if not category:
        return missing('Category')
    if problem:
        flash(problem, 'error')
        return redirect(url_for('edit_product', id=id))
    product.name = values['name']
    product.price = values['price']
    product.category = category
    product.quantity = values['quantity']
    product.man_date = values['man_date']
    product.unit = values['unit']
    if photo:
        save_photo(product, photo)
    elif request.form.get('remove_photo'):
        product.photo = None
    db.session.commit()
    flash('Product edited successfully.', 'success')
    return redirect(url_for('show_category', category_id=category.id))

@app.route('/product/<int:id>/delete')
@admin_required
def delete_product(id):
    product = get_product(id)
    if not product:
        return missing('Product')
    return render_template('product/delete.html',product=product)

@app.route('/product/<int:id>/delete',methods=['POST'])
@admin_required
def delete_product_post(id):
    product = get_product(id)
    if not product:
        return missing('Product')
    category_id = product.category_id
    remove_product(product)
    db.session.commit()
    flash('Product deleted successfully.', 'success')
    return redirect(url_for('show_category', category_id=category_id))

# ---- the shop ----

PARAMETERS = {
    'cname': 'Category',
    'pname': 'Product',
    'price': 'Max price'
}

def contains(column, words):
    """A case-blind "contains" in which % and _ are ordinary characters."""
    escaped = words.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    return column.ilike(f'%{escaped}%', escape='\\')

@app.route('/')
def index():
    user = current_user()
    if user and user.is_admin and not request.args.get('view'):
        return redirect(url_for('admin'))
    categories = live_categories()
    parameter = request.args.get('parameter')
    query = request.args.get('query', '').strip()[:60]
    shelves = [(category, category.on_sale) for category in categories]

    if parameter in PARAMETERS and query:
        if parameter == 'cname':
            found = {c.id for c in Category.query.filter(contains(Category.name, query))}
            shelves = [(c, items) for c, items in shelves if c.id in found]
        elif parameter == 'pname':
            shelves = [(c, [p for p in items if query.lower() in p.name.lower()]) for c, items in shelves]
        else:
            try:
                limit = float(query)
                if not math.isfinite(limit):
                    raise ValueError
            except ValueError:
                flash('Max price must be a number.', 'error')
                return redirect(url_for('index'))
            shelves = [(c, [p for p in items if p.price <= limit]) for c, items in shelves]
    else:
        query = ''
    shelves = [(c, items) for c, items in shelves if items]
    return render_template('index.html', shelves=shelves, parameters=PARAMETERS, param=parameter, query=query)

@app.route('/search')
def search():
    query = request.args.get('query', '').strip()[:60]
    if not query:
        flash('Please enter a search query.', 'error')
        return redirect(url_for('index'))
    products = Product.query.filter(contains(Product.name, query), Product.removed.is_(False)).order_by(Product.name).all()
    return render_template('search_results.html', products=products, query=query)

# ---- cart and orders ----

def lock_user(user_id):
    """One change to a customer's cart at a time, so a double click cannot add twice or order twice.
    PostgreSQL holds the row until the commit; SQLite lets only one writer in anyway."""
    db.session.execute(db.select(User.id).where(User.id == user_id).with_for_update())

def add_item(user_id, product_id, quantity, replace=False):
    """Put quantity more of a product in the cart, or with replace set the cart to exactly that many."""
    lock_user(user_id)
    product = get_product(product_id)
    rows = Cart.query.filter_by(user_id=user_id, product_id=product_id).order_by(Cart.id).all()
    in_cart = 0 if replace else sum(row.quantity for row in rows)
    problem = None
    if not product:
        problem = 'Product does not exist.'
    elif product.quantity < 1:
        problem = f'{product.name} is out of stock.'
    elif not 0 < quantity <= product.quantity:
        problem = f'Quantity must be between 1 and {product.quantity}.'
    elif in_cart + quantity > product.quantity:
        problem = f'Only {product.quantity} of {product.name} in stock, and {in_cart} already in your cart.'
    if problem:
        db.session.rollback()
        flash(problem, 'error')
        return False
    if rows:
        rows[0].quantity = in_cart + quantity
        for extra in rows[1:]:
            db.session.delete(extra)
    else:
        db.session.add(Cart(user_id=user_id, product_id=product_id, quantity=quantity))
    db.session.commit()
    flash('Cart updated successfully.' if replace else f'{short_name(product)} added to cart successfully.', 'success')
    return True

def back_to_shop(product_id):
    """The page the Add button was on, scrolled to the product. Only an address on this site is followed."""
    target = request.form.get('next', '')
    if not re.fullmatch(r'/(?![/\\])[^\\\s]*', target):
        target = url_for('index')
    return redirect(f'{target.split("#")[0]}#p{product_id}')

@app.route('/add_to_cart/<int:product_id>', methods=['POST'])
def add_to_cart(product_id):
    quantity = request.form.get('quantity', type=int)
    if quantity is None or not 0 < quantity <= MAX_QUANTITY:
        flash('Invalid quantity.', 'error')
        return back_to_shop(product_id)
    user = current_user()
    if not user:
        # Remembered, and put in the cart right after logging in.
        session['wanted'] = [product_id, quantity]
        flash('Log in to add it to your cart. We will remember what you picked.', 'info')
        return redirect(url_for('login'))
    if user.is_admin:
        flash('The admin account does not shop. Log in as a customer.', 'error')
        return back_to_shop(product_id)
    add_item(user.id, product_id, quantity)
    return back_to_shop(product_id)

@app.route('/cart')
@auth_required
def cart():
    carts = Cart.query.filter_by(user_id=session['user_id']).order_by(Cart.id).all()
    total = round(sum(item.product.price * item.quantity for item in carts), 2)
    short = any(item.quantity > item.product.quantity for item in carts)
    return render_template('cart.html', carts=carts, total=total, short=short)

def own_cart_item(id):
    item = db.session.get(Cart, id) if 0 < id < 2**31 else None
    if not item:
        flash('Cart item does not exist.', 'error')
    elif item.user_id != session['user_id']:
        flash('You are not authorized to change this item.', 'error')
    else:
        return item

@app.route('/cart/<int:id>/update', methods=['POST'])
@auth_required
def update_cart(id):
    item = own_cart_item(id)
    if item:
        quantity = request.form.get('quantity', type=int)
        step = request.form.get('step', type=int)
        if quantity is not None and step in (-1, 1):
            quantity += step
            # Minus brings a line that is now more than the stock straight down to what is left.
            if step == -1 and item.product.quantity:
                quantity = min(quantity, item.product.quantity)
        if quantity is None or quantity < 0 or quantity > MAX_QUANTITY:
            flash('Invalid quantity.', 'error')
        elif quantity == 0:
            db.session.delete(item)
            db.session.commit()
            flash('Item removed successfully.', 'success')
        else:
            add_item(session['user_id'], item.product_id, quantity, replace=True)
    return redirect(url_for('cart'))

@app.route('/cart/<int:id>/delete', methods=['POST'])
@auth_required
def delete_cart(id):
    item = own_cart_item(id)
    if item:
        db.session.delete(item)
        db.session.commit()
        flash('Item removed successfully.', 'success')
    return redirect(url_for('cart'))

def refuse(message):
    db.session.rollback()
    flash(message, 'error')
    return redirect(url_for('cart'))

@app.route('/checkout', methods=['POST'])
@auth_required
def checkout():
    user_id = session['user_id']
    lock_user(user_id)
    carts = Cart.query.filter_by(user_id=user_id).order_by(Cart.product_id, Cart.id).all()
    if not carts:
        return refuse('Your cart is empty.')
    # Copied out first: the statements below change the rows behind the loaded objects.
    items = [(item.id, item.product_id, item.quantity) for item in carts]

    transaction = Transaction(user_id=user_id, datetime=now())
    db.session.add(transaction)
    for cart_id, product_id, quantity in items:
        # Taking the stock and checking it is one statement: of two buyers of the last item, only one matches.
        taken = db.session.execute(
            db.update(Product)
            .where(Product.id == product_id, Product.quantity >= quantity, Product.removed.is_(False))
            .values(quantity=Product.quantity - quantity)
            .execution_options(synchronize_session=False)).rowcount
        product = db.session.execute(db.select(Product.name, Product.price, Product.quantity).where(Product.id == product_id)).one()
        if not taken:
            return refuse(f'Not enough stock for {product.name}. Available: {product.quantity}, in your cart: {quantity}.')
        gone = db.session.execute(
            db.delete(Cart).where(Cart.id == cart_id, Cart.quantity == quantity)
            .execution_options(synchronize_session=False)).rowcount
        if not gone:
            return refuse('Your cart changed while you were checking out. Please check it and try again.')
        transaction.orders.append(Order(product_id=product_id, product_name=product.name, quantity=quantity,
                                        price=round(product.price * quantity, 2)))
    db.session.commit()

    flash('Order placed successfully.', 'success')
    return redirect(url_for('order', id=transaction.id))

@app.route('/orders')
@auth_required
def orders():
    transactions = Transaction.query.filter_by(user_id=session['user_id']).order_by(Transaction.datetime.desc()).all()
    return render_template('orders.html', transactions=transactions)

@app.route('/orders/<int:id>')
@auth_required
def order(id):
    """One bill, for its owner or the shop."""
    user = current_user()
    bill = db.session.get(Transaction, id) if 0 < id < 2**31 else None
    if not bill or (bill.user_id != user.id and not user.is_admin):
        abort(404)
    return render_template('order.html', bill=bill)

def plain_cell(value):
    """A spreadsheet must not run a product name as a formula."""
    return "'" + value if value.startswith(('=', '+', '-', '@', '\t', '\r')) else value

@app.route('/export_csv')
@auth_required
def export_csv():
    transactions = Transaction.query.filter_by(user_id=session['user_id']).order_by(Transaction.datetime).all()
    # Written in memory: a deployed app cannot save files, and an order list must not sit at a public address.
    file = io.StringIO(newline='')
    writer = csv.writer(file)
    writer.writerow(['Transaction ID', 'DateTime', 'Product Name', 'Quantity', 'Price'])
    for transaction in transactions:
        for order in transaction.orders:
            writer.writerow([transaction.id, transaction.datetime.strftime('%Y-%m-%d %H:%M'), plain_cell(order.title), order.quantity, order.price])
    return Response(file.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': 'attachment; filename=orders.csv'})

# ---- errors ----

PROBLEMS = {
    400: 'That form is too old. Go back, reload the page and try again.',
    404: 'There is no such page in this shop.',
    405: 'That address only works from a button on the site.',
    413: 'That file is too big. A photo must be 1 MB or smaller.',
    500: 'Something broke on our side. Please try again.',
}

def error_page(error):
    code = getattr(error, 'code', 500)
    db.session.rollback()
    return render_template('error.html', code=code, message=PROBLEMS[code]), code

for code in PROBLEMS:
    app.register_error_handler(code, error_page)
