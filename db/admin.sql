-- Create admin user
-- Run this after starting your application

-- First, register yourself through POST /users endpoint
-- Then run this to upgrade your account to admin:

UPDATE customers 
SET role = 'admin' 
WHERE email = 'your-email@example.com';

-- Or create admin directly (replace password hash):
-- INSERT INTO customers (first_name, last_name, email, password, role)
-- VALUES ('Admin', 'User', 'admin@example.com', '$2b$12$...hash...', 'admin');