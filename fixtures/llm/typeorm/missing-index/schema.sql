CREATE TABLE orders (
  id SERIAL PRIMARY KEY,
  status TEXT NOT NULL,
  user_id INTEGER NOT NULL REFERENCES users(id)
);
-- Indexed: user_id. Not indexed: status, which positive.ts filters on.
CREATE INDEX idx_orders_user_id ON orders(user_id);
