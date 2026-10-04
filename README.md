# Kritika

A small Flask storefront for handicrafts made by women in rural areas. Built as a team project for the Internet Technologies Lab at Manipal Institute of Technology in 2022, and given a Tailwind redesign in 2025.

## What it does

- Registration, login, profile editing and password change, with sessions in Flask.
- Product catalogue, search and product pages.
- Cart, and a checkout page. Checkout is a mock: no payment is taken.
- An admin view for adding and removing products.

Storage is SQLite (`database.db`, schema in `database.py`). Templates are server-rendered Jinja.

## Known limits

This is a lab project, and it shows in a few places I would not ship today:

- Passwords are hashed with unsalted MD5. A real version would use bcrypt or argon2.
- Admin access is decided by two hard-coded email addresses, not a role column.
- Login loads every user row and compares in Python instead of querying by email.
- Queries are parameterised, but there is no CSRF protection on forms.

## Running it

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 database.py   # only if database.db is missing
python3 main.py
```

Then open http://127.0.0.1:5000. The `Procfile` runs it under gunicorn (`main:app`) on hosts like Render.
