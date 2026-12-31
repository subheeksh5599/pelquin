CREATE TABLE customers (id text PRIMARY KEY, discount numeric NOT NULL);
CREATE TABLE products (id text PRIMARY KEY, price numeric NOT NULL);
CREATE TABLE orders (
  id serial PRIMARY KEY,
  customer text NOT NULL REFERENCES customers,
  product text NOT NULL REFERENCES products,
  total numeric NOT NULL CHECK (total >= 0)
);
-- The bug: discounts are fractions, but mira's was entered as a percentage.
INSERT INTO customers VALUES ('ada', 0), ('ben', 0.10), ('mira', 15);
INSERT INTO products VALUES ('lamp', 40), ('desk', 220);
