# Grocery

A small neighbourhood grocery shop made with Flask.

![The shop's home page: categories and product cards with drawings](docs/screenshot.png)

Anyone can look around. Customers fill a cart, change quantities, place an order and keep their bills, which they can print
or download as CSV. The admin adds, edits and deletes categories and products, sees what is running low, tops up stock,
reads the latest orders and has a chart of products per category.

Every product has a picture. It is one of about 60 drawings, chosen from the words in the name (English or common Hindi:
"Aloo", "Doodh", "Kela"), then from the category, and a shopping bag if nothing matches. The admin can upload a real photo (not in the public demo)
(JPEG, PNG or WebP, up to 1 MB) and that is shown instead.

## Run it

```
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
flask --app app run --debug
```

It opens on http://localhost:5000 with a SQLite file. The first admin is `admin` with the password `123`, on your own computer only.
`flask --app app add-sample-products` fills an empty shop.

Tests: `pip install pytest`, then `pytest`. To run them on PostgreSQL too, set `TEST_DATABASE_URL` to a database that may be wiped.

## Put it online

| Variable | What it is |
|---|---|
| `DATABASE_URL` | a PostgreSQL address. A SQLite file does not survive on a server |
| `SECRET_KEY` | a long random text that signs logins |
| `ADMIN_PASSWORD` | the password of the first `admin`, used once, when the database has no admin |
| `DEMO` | optional. `1` turns on demo mode |
| `CRON_SECRET` | needed with `DEMO=1`: protects the nightly reset |

On Vercel the app refuses to start without the first two. A database from an earlier version is upgraded by itself at start-up.

## Demo mode

With `DEMO=1` the login page has two buttons, "Shop as a customer" and "Run the shop as the admin". Sample products and a few
past orders are added the first time.

Every night at 21:30 UTC `vercel.json` calls `/internal/reset-demo`, which **deletes all categories, products, photos, carts
and orders** and puts the sample data back. Admin and customer accounts stay. Do not turn demo mode on for a real shop.

## Limits

- No payment and no delivery: placing an order only records it and lowers the stock.
- No password reset.
- No limit on login attempts.
- In demo mode anyone can be the admin, so anyone can change the shop or upload a picture until the next reset.

## Credits

[Anek Latin](https://github.com/EkType/Anek) by Ek Type (SIL Open Font License) and [Chart.js](https://www.chartjs.org) (MIT), both served
from this app. The drawings and icons were made for this shop.
