# Grocery

A grocery shop made with Flask. Customers register, search by category, product or price, fill a cart, check out, and see, print or
download their orders. An admin adds, edits and deletes categories and products, and sees a chart of the stock.

## Run it

```
python -m venv venv
source venv/bin/activate          # Windows: venv\\Scripts\\activate
pip install -r requirements.txt
flask --app app run --debug
```

It opens on http://localhost:5000 with a SQLite file. The first admin is `admin` with the password `123`, on your own computer only.
`flask --app app add-sample-products` fills an empty shop.

Tests: `pip install pytest`, then `pytest`.

## Put it online

Set these three variables where it runs. On Vercel the app refuses to start without the first two.

| Variable | What it is |
|---|---|
| `DATABASE_URL` | a PostgreSQL address. A SQLite file does not survive on a server |
| `SECRET_KEY` | a long random text that signs logins |
| `ADMIN_PASSWORD` | the password of the first `admin`, used once, when the database has no admin |
