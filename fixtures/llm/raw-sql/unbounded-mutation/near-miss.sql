-- Restricted by WHERE: does not fire.
UPDATE orders SET status = 'archived' WHERE status = 'delivered';
