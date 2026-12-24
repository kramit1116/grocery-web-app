import click
from datetime import timedelta
from core import app
from models import db, Category, Product
from routes import now

SAMPLE = {
    'Fruits': [('Banana (dozen)', 60, 40), ('Apple, Shimla (1 kg)', 180, 25), ('Papaya', 55, 18), ('Guava (1 kg)', 80, 30)],
    'Vegetables': [('Potato (1 kg)', 28, 100), ('Onion (1 kg)', 35, 90), ('Tomato (1 kg)', 40, 60), ('Spinach (bunch)', 20, 35)],
    'Dairy': [('Milk (1 litre)', 66, 50), ('Curd (400 g)', 45, 30), ('Paneer (200 g)', 90, 20), ('Butter (100 g)', 60, 24)],
    'Staples': [('Atta (5 kg)', 245, 40), ('Rice, Sona Masoori (5 kg)', 360, 35), ('Toor dal (1 kg)', 165, 45), ('Mustard oil (1 litre)', 175, 28)],
}


@app.cli.command('add-sample-products')
def add_sample_products():
    """Fill an empty shop with a few categories and products."""
    if Category.query.first():
        raise click.ClickException('The shop already has categories. Nothing was added.')
    made = now().date() - timedelta(days=2)
    for name, products in SAMPLE.items():
        category = Category(name=name)
        category.products = [Product(name=n, price=p, quantity=q, man_date=made) for n, p, q in products]
        db.session.add(category)
    db.session.commit()
    click.echo(f'Added {len(SAMPLE)} categories and {sum(map(len, SAMPLE.values()))} products.')
