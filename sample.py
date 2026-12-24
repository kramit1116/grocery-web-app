import click
from datetime import timedelta
from core import app
from models import db, Category, Product
from routes import now

# name, price in rupees, how many are in stock, days since it was made
SAMPLE = {
    'Fruits': [('Banana (dozen)', 60, 40, 1), ('Apple, Shimla (1 kg)', 180, 25, 3), ('Papaya', 55, 18, 2), ('Guava (1 kg)', 80, 30, 2),
               ('Nimbu (250 g)', 30, 4, 2), ('Pomegranate (1 kg)', 220, 0, 5)],
    'Vegetables': [('Potato (1 kg)', 28, 100, 4), ('Onion (1 kg)', 35, 90, 4), ('Tomato (1 kg)', 40, 60, 1), ('Spinach (bunch)', 20, 35, 0),
                   ('Bhindi (500 g)', 32, 22, 1), ('Phool gobi (1 piece)', 45, 3, 2), ('Hari mirch (100 g)', 12, 50, 1)],
    'Dairy': [('Milk (1 litre)', 66, 50, 0), ('Curd (400 g)', 45, 30, 1), ('Paneer (200 g)', 90, 2, 1), ('Butter (100 g)', 60, 24, 20),
              ('Ghee (500 ml)', 340, 14, 40)],
    'Staples': [('Atta (5 kg)', 245, 40, 18), ('Rice, Sona Masoori (5 kg)', 360, 35, 60), ('Toor dal (1 kg)', 165, 45, 30),
                ('Mustard oil (1 litre)', 175, 28, 45), ('Sugar (1 kg)', 48, 60, 35), ('Tata salt (1 kg)', 28, 70, 90)],
    'Spices': [('Haldi powder (200 g)', 62, 26, 50), ('Lal mirch powder (200 g)', 95, 19, 50), ('Jeera (100 g)', 78, 0, 70)],
    'Snacks & drinks': [('Parle-G biscuits (800 g)', 90, 48, 25), ('Aloo bhujia (400 g)', 110, 21, 30), ('Maggi noodles (pack of 6)', 90, 33, 40),
                        ('Chai patti (500 g)', 270, 17, 55), ('Mango juice (1 litre)', 110, 5, 30)],
    'Household': [('Bathing soap (4 bars)', 140, 36, 80), ('Washing powder (1 kg)', 130, 24, 75)],
}


def add_missing_samples():
    """Add the sample categories and products that are not in the shop yet. Returns how many of each were added."""
    today = now().date()
    categories = products = 0
    for name, items in SAMPLE.items():
        category = Category.query.filter_by(name=name).first()
        if not category:
            category = Category(name=name)
            db.session.add(category)
            categories += 1
        have = {product.name for product in category.on_sale}
        for product_name, price, quantity, age in items:
            if product_name not in have:
                category.products.append(Product(name=product_name, price=price, quantity=quantity, man_date=today - timedelta(days=age)))
                products += 1
    return categories, products


@app.cli.command('add-sample-products')
def add_sample_products():
    """Fill an empty shop with a few categories and products."""
    if Category.query.filter_by(removed=False).first():
        raise click.ClickException('The shop already has categories. Nothing was added.')
    categories, products = add_missing_samples()
    db.session.commit()
    click.echo(f'Added {categories} categories and {products} products.')
